"""Standalone Steam Library entry point. No VPN ownership and no Decky dependency."""

from __future__ import annotations

import asyncio
import ctypes as c
import struct
import sys
import threading
import time
from collections import deque
from concurrent.futures import Future
from contextlib import ExitStack
from typing import Any

from .ipc import CoreClient
from .library_model import Data, Library, Request, poll_interval
from .library_view import HEIGHT, WIDTH, Canvas, bind

# SDL2's fixed event ABI, native byte order. SDL2-compat also exposes this API.
QUIT, WINDOW, KEY, TEXT, CLICK, WHEEL = 0x100, 0x200, 0x300, 0x303, 0x401, 0x403
AXIS, BUTTON, ADDED, REMOVED = 0x650, 0x651, 0x653, 0x654
# A / B / X / Y, shoulders, D-pad. Left stick has a separate deadzone.
PAD = {
    0: "accept",
    1: "back",
    2: "diagnostics",
    3: "settings",
    9: "page_up",
    10: "page_down",
    11: "up",
    12: "down",
    13: "prev",
    14: "next",
}
# SDL scancodes, independent of the user's active keyboard layout.
KEYS = {
    40: "accept",
    41: "back",
    42: "delete",
    44: "accept",
    79: "next",
    80: "prev",
    81: "down",
    82: "up",
    88: "accept",
    27: "diagnostics",
    28: "settings",
}


def _sdl() -> c.CDLL:
    lib = c.CDLL("libSDL2-2.0.so.0")
    p, i, u, s = c.c_void_p, c.c_int, c.c_uint32, c.c_char_p
    bind(lib, "SDL_Init", i, u)
    bind(lib, "SDL_Quit", None)
    bind(lib, "SDL_CreateWindow", p, s, i, i, i, i, u)
    bind(lib, "SDL_DestroyWindow", None, p)
    bind(lib, "SDL_CreateRenderer", p, p, i, u)
    bind(lib, "SDL_DestroyRenderer", None, p)
    bind(lib, "SDL_RenderSetLogicalSize", i, p, i, i)
    bind(lib, "SDL_CreateTexture", p, p, u, i, i, i)
    bind(lib, "SDL_DestroyTexture", None, p)
    bind(lib, "SDL_UpdateTexture", i, p, p, p, i)
    bind(lib, "SDL_RenderClear", i, p)
    bind(lib, "SDL_RenderCopy", i, p, p, p, p)
    bind(lib, "SDL_RenderPresent", None, p)
    bind(lib, "SDL_GetError", s)
    bind(lib, "SDL_WaitEventTimeout", i, p, i)
    bind(lib, "SDL_PollEvent", i, p)
    bind(lib, "SDL_GameControllerOpen", p, i)
    bind(lib, "SDL_GameControllerGetJoystick", p, p)
    bind(lib, "SDL_JoystickInstanceID", i, p)
    bind(lib, "SDL_GameControllerClose", None, p)
    bind(lib, "SDL_StartTextInput", None)
    bind(lib, "SDL_StopTextInput", None)
    return lib


class CoreSession:
    """One I/O thread. Keep the download separate so the user can cancel it."""

    def __init__(self, client: CoreClient) -> None:
        self.client = client
        self.loop = asyncio.new_event_loop()
        self.changed = threading.Event()
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.pending: tuple[Request, Future[Data]] | None = None
        self.download: tuple[Request, Future[Data]] | None = None
        self.progress: deque[Data] = deque(maxlen=1)
        self.next_poll = 0.0
        self.last_visible: float | None = None
        self.thread.start()

    def _worker(self) -> None:
        def event(name: str, data: Data) -> None:
            if name == "update_progress":
                self.progress.append(data)
            else:
                self.changed.set()

        listener = self.loop.create_task(self.client.listen(event))
        try:
            self.loop.run_forever()
        finally:
            listener.cancel()
            for task in asyncio.all_tasks(self.loop):
                task.cancel()
            self.loop.run_until_complete(asyncio.gather(*asyncio.all_tasks(self.loop), return_exceptions=True))
            self.loop.close()

    async def _call(self, request: Request) -> Data:
        response = self.client.call(request.method, *request.args)
        if request.method == "get_snapshot":
            return await asyncio.wait_for(response, 5)
        return await response

    @staticmethod
    def _result(future: Future[Data]) -> Data:
        try:
            return future.result()
        except Exception:
            return {"success": False, "code": "CORE_UNAVAILABLE"}

    def tick(self, app: Library, visible: bool) -> bool:
        """Return whether the display needs refreshing. Only the main thread changes app."""
        now = time.monotonic()
        # Wall time advances across suspend, unlike CLOCK_MONOTONIC on Linux.
        wall = time.time()
        dirty = False
        restore = False
        if visible and (self.last_visible is None or abs(wall - self.last_visible) > 6):
            self.changed.set()
            if self.pending and self.pending[0].method == "get_snapshot":
                self.pending[1].cancel()
                self.pending = None
            app.refreshing = bool(app.snapshot)
            app.discard_confirmation()
            dirty = True
        self.last_visible = wall if visible else None
        if self.progress and app.update_progress(self.progress.pop()):
            dirty = True
        if self.download and self.download[1].done():
            request, future = self.download
            self.download = None
            app.apply(request, self._result(future))
            dirty = True
        if self.pending:
            request, future = self.pending
            if not future.done():
                return dirty
            self.pending = None
            reply = self._result(future)
            if request.method == "get_snapshot":
                # An explicit action started while a background refresh was pending.
                if app.busy is None or request == app.busy:
                    app.apply(request, reply)
                    dirty = True
                    restore = (
                        visible
                        and bool(app.snapshot)
                        and app.page == "updates"
                        and not self.download
                        and app.update_step in {"downloading", "installing"}
                    )
                self.next_poll = now + poll_interval(visible, app)
            elif request.method == "get_update_status" and app.busy != request:
                if not app.busy and app.update_step in {"downloading", "installing"}:
                    app.apply(request, reply)
                    dirty = True
            else:
                app.apply(request, reply)
                if request.method in {"connect", "disconnect", "retry_recovery", "premium_select", "import_connection"}:
                    # Lock out double activation until the authoritative state is back.
                    app.busy = Request("get_snapshot")
                dirty = True
                self.next_poll = 0
        next_request = app.busy
        if next_request and next_request.method == "download_update":
            if not self.download:
                self.download = next_request, asyncio.run_coroutine_threadsafe(self._call(next_request), self.loop)
            app.busy = None
            next_request = None
        if not next_request and restore:
            next_request = Request("get_update_status")
        if not next_request and visible and (now >= self.next_poll or self.changed.is_set()):
            next_request = Request("get_snapshot")
        if next_request:
            if next_request.method == "get_snapshot":
                self.changed.clear()
            future = asyncio.run_coroutine_threadsafe(self._call(next_request), self.loop)
            self.pending = (next_request, future)
        return dirty

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=1)


class Window:
    def __init__(self, stack: ExitStack) -> None:
        self.sdl = lib = _sdl()
        self.visible = True
        self.typing = False
        self.axis = 0
        self.controllers: dict[int, int] = {}
        stack.callback(lib.SDL_Quit)
        self._check(lib.SDL_Init(0x20 | 0x2000))  # video and game controller
        self.window = self._own(
            lib.SDL_CreateWindow(b"V-Deck", 0, 0, WIDTH, HEIGHT, 0x1001), lib.SDL_DestroyWindow, stack
        )
        self.renderer = self._own(lib.SDL_CreateRenderer(self.window, -1, 0), lib.SDL_DestroyRenderer, stack)
        self._check(lib.SDL_RenderSetLogicalSize(self.renderer, WIDTH, HEIGHT))
        # Cairo native-endian ARGB32 maps directly to SDL_PIXELFORMAT_ARGB8888.
        texture = lib.SDL_CreateTexture(self.renderer, 0x16362004, 1, WIDTH, HEIGHT)
        self.texture = self._own(texture, lib.SDL_DestroyTexture, stack)
        self.canvas = Canvas()
        stack.callback(self.canvas.close)
        stack.callback(self._close_controllers)
        lib.SDL_StopTextInput()

    def _own(self, handle: int | None, destroy: Any, stack: ExitStack) -> int:
        if not handle:
            raise RuntimeError(self.sdl.SDL_GetError().decode(errors="replace"))
        stack.callback(destroy, handle)
        return handle

    def _check(self, code: int) -> None:
        if code < 0:
            raise RuntimeError(self.sdl.SDL_GetError().decode(errors="replace"))

    def _close_controllers(self) -> None:
        for handle in self.controllers.values():
            self.sdl.SDL_GameControllerClose(handle)

    def render(self, app: Library) -> None:
        self.upload(app)
        self.present()

    def upload(self, app: Library) -> None:
        if self.typing != bool(app.editing):
            self.typing = bool(app.editing)
            if self.typing:
                self.sdl.SDL_StartTextInput()
            else:
                self.sdl.SDL_StopTextInput()
        pixels = self.canvas.render(app)
        self._check(self.sdl.SDL_UpdateTexture(self.texture, None, pixels, WIDTH * 4))

    def present(self, overlay: int | None = None) -> bool:
        self._check(self.sdl.SDL_RenderClear(self.renderer))
        self._check(self.sdl.SDL_RenderCopy(self.renderer, self.texture, None, None))
        if overlay and self.sdl.SDL_RenderCopy(self.renderer, overlay, None, None) < 0:
            return False
        self.sdl.SDL_RenderPresent(self.renderer)
        return True

    def _device(self, kind: int, device: int) -> None:
        if kind == ADDED:
            handle = self.sdl.SDL_GameControllerOpen(device)
            if handle:
                instance = self.sdl.SDL_JoystickInstanceID(self.sdl.SDL_GameControllerGetJoystick(handle))
                if instance < 0 or instance in self.controllers:
                    self.sdl.SDL_GameControllerClose(handle)
                else:
                    self.controllers[instance] = handle
        elif device in self.controllers:
            self.sdl.SDL_GameControllerClose(self.controllers.pop(device))
            self.axis = 0

    def handle(self, event: bytes, app: Library) -> bool:
        kind = struct.unpack_from("=I", event)[0]
        if kind == QUIT or (kind == WINDOW and event[12] == 14):
            app.closing = True
            return False
        if kind == WINDOW:
            if event[12] in (2, 7, 13):  # hidden, minimized, lost focus
                self.visible = False
                self.axis = 0
            elif event[12] in (1, 9, 12):  # shown, restored, focus gained
                self.visible = True
            return True
        if kind in (ADDED, REMOVED):
            self._device(kind, struct.unpack_from("=i", event, 8)[0])
        if not self.visible:
            return False
        action = ""
        if kind == BUTTON:
            action = PAD.get(event[12], "")
        elif kind == AXIS and event[12] == 1:
            value = struct.unpack_from("=h", event, 16)[0]
            if abs(value) < 10000:
                self.axis = 0
            elif abs(value) > 21000 and not self.axis:
                self.axis = value
                action = "down" if value > 0 else "up"
        elif kind == KEY:
            scan = struct.unpack_from("=i", event, 16)[0]
            if app.editing and scan == 44:  # a space is text
                return False
            action = KEYS.get(scan, "")
            if event[13] and action not in {"up", "down", "delete"}:
                return False
        elif kind == TEXT and app.editing:
            app.input("text", event[12:44].split(b"\0", 1)[0].decode(errors="replace"))
            return True
        elif kind == WHEEL:
            direction = struct.unpack_from("=i", event, 20)[0]
            if direction:
                action = "up" if direction > 0 else "down"
        elif kind == CLICK and event[16] == 1:
            if app.page == "unlink" and event[18] > 1:
                # A double tap on the device must not also confirm its removal.
                return False
            x, y = struct.unpack_from("=ii", event, 20)
            for left, top, width, height, command, index in self.canvas.targets:
                if left <= x < left + width and top <= y < top + height:
                    if index >= 0 and not app.editing and not app.busy:
                        app.index = index
                    action = command
                    break
        if action:
            previous_page = app.page
            app.input(action)
            if app.page != previous_page:
                # Batched SDL events may still hit the old rows before redraw.
                self.canvas.targets.clear()
        return bool(action)


def show_launch(ui: Window, app: Library, core: CoreSession) -> None:
    """Run once per process. Keep receiving live state, but consume skip input here."""
    if app.launch.animation == "off":
        return
    from .library_launch import open_launch

    core.tick(app, ui.visible)
    with ExitStack() as stack:
        launch = open_launch(stack, ui.sdl, ui.renderer, app.launch)
        if launch is None:
            return
        event = c.create_string_buffer(64)
        previous = -1
        while ui.visible and not app.closing and launch.advance():
            dirty = core.tick(app, ui.visible)
            if previous < 0 or dirty:
                ui.upload(app)
            if previous != launch.index or dirty:
                if not ui.present(launch.texture):
                    return
                previous = launch.index
            if ui.sdl.SDL_WaitEventTimeout(event, launch.delay_ms()):
                skip = False
                for batch in range(64):
                    kind = struct.unpack_from("=I", event.raw)[0]
                    if kind in (QUIT, WINDOW, ADDED, REMOVED):
                        ui.handle(event.raw, app)
                    elif kind in (BUTTON, CLICK, KEY):
                        skip = True
                    if app.closing or not ui.visible or batch == 63 or not ui.sdl.SDL_PollEvent(event):
                        break
                if skip:
                    return


def run() -> None:
    with ExitStack() as stack:
        app = Library()
        ui = Window(stack)
        core = CoreSession(CoreClient())
        stack.callback(core.close)
        show_launch(ui, app, core)
        event = c.create_string_buffer(64)
        dirty = True
        displayed_second = 0
        while not app.closing:
            if core.tick(app, ui.visible):
                dirty = True
            # Update the local session clock without extra service requests.
            second = int(time.time())
            if ui.visible and (dirty or (app.state == "CONNECTED" and second != displayed_second)):
                ui.render(app)
                displayed_second = second
                dirty = False
            # Sleep until input or a short I/O check. Never continuously redraw.
            delay = 40 if core.pending else 200 if ui.visible else 1000
            if ui.sdl.SDL_WaitEventTimeout(event, delay):
                # Return to the top of the loop on focus changes, before accepting input.
                for batch in range(64):
                    visible = ui.visible
                    if ui.handle(event.raw, app):
                        dirty = True
                    if app.closing or visible != ui.visible or batch == 63 or not ui.sdl.SDL_PollEvent(event):
                        break


def main() -> int:
    try:
        run()
    except (OSError, RuntimeError, AttributeError) as exc:
        print(f"V-Deck requires SDL2, Cairo and a graphical session. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
