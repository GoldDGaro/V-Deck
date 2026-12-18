"""One-shot Steam launch overlay. Only the current WebP frame is decoded."""

from __future__ import annotations

import ctypes as c
import time
import zlib
from contextlib import ExitStack, suppress
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .library_audio import play_sound
from .library_preferences import LaunchPreferences
from .library_view import bind

ASSETS = Path(__file__).resolve().parents[2] / "assets/launch"
FRAMES = {"prism": 120, "eclipse": 132}
FPS = 60
PCM_PER_FRAME = 48_000 * 2 * 2 // FPS  # stereo, S16LE
WIDTH, HEIGHT = 960, 600
PITCH = WIDTH * 4
_ERRORS = (OSError, AttributeError, RuntimeError, ValueError, KeyError, BadZipFile, EOFError, zlib.error)


def _decoder() -> c.CDLL:
    for soname in ("libwebp.so.7", "libwebpdecoder.so.3"):
        with suppress(OSError, AttributeError):
            lib = c.CDLL(soname)
            p, n, i = c.c_void_p, c.c_size_t, c.c_int
            bind(lib, "WebPGetInfo", i, p, n, c.POINTER(i), c.POINTER(i))
            bind(lib, "WebPDecodeBGRAInto", p, p, n, p, n, i)
            return lib
    raise OSError("No WebP decoder")


def _read(archive: ZipFile, key: str, limit: int) -> bytes:
    entry = archive.getinfo(key)
    if not 0 < entry.file_size <= limit:
        raise ValueError("Invalid launch asset size")
    return archive.read(entry)


def clock() -> float:
    # A suspended Steam Deck must not finish the intro when it wakes up.
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


class Launch:
    def __init__(self, stack: ExitStack, sdl: c.CDLL, renderer: int, prefs: LaunchPreferences) -> None:
        # Include decoder and device setup in the time budget, even with a slow audio backend.
        self.start = clock()
        self.count = FRAMES[prefs.animation]
        self.frames = stack.enter_context(ZipFile(ASSETS / f"{prefs.animation}.zip"))
        self.decoder = _decoder()
        self.sdl = sdl
        self.pixels = c.create_string_buffer(PITCH * HEIGHT)
        bind(sdl, "SDL_SetTextureBlendMode", c.c_int, c.c_void_p, c.c_int)
        # ARGB8888 in little-endian memory is BGRA. SDL composites over the live UI.
        texture = sdl.SDL_CreateTexture(renderer, 0x16362004, 1, WIDTH, HEIGHT)
        if not texture:
            raise RuntimeError("No launch texture")
        self.texture: int = texture
        stack.callback(sdl.SDL_DestroyTexture, texture)
        if sdl.SDL_SetTextureBlendMode(texture, 1) < 0:
            raise RuntimeError("No alpha blending")
        with suppress(AttributeError):
            bind(sdl, "SDL_SetTextureScaleMode", c.c_int, c.c_void_p, c.c_int)
            sdl.SDL_SetTextureScaleMode(texture, 1)
        self._load(0)
        if prefs.sound:
            with suppress(*_ERRORS):
                pcm = _read(self.frames, "sound.pcm", self.count * PCM_PER_FRAME)
                if len(pcm) == self.count * PCM_PER_FRAME:
                    stack.callback(play_sound(sdl, pcm))
        self.index = 0

    def _load(self, index: int) -> None:
        data = _read(self.frames, f"{index}.webp", 512 * 1024)
        width, height = c.c_int(), c.c_int()
        if not self.decoder.WebPGetInfo(data, len(data), c.byref(width), c.byref(height)) or (
            width.value,
            height.value,
        ) != (WIDTH, HEIGHT):
            raise ValueError("Invalid launch frame")
        if not self.decoder.WebPDecodeBGRAInto(data, len(data), self.pixels, len(self.pixels), PITCH):
            raise ValueError("Invalid WebP data")
        if self.sdl.SDL_UpdateTexture(self.texture, None, self.pixels, PITCH) < 0:
            raise RuntimeError("Cannot upload launch frame")

    def advance(self) -> bool:
        """Skip late frames so slow rendering never lengthens the intro or drifts from the audio."""
        index = int((clock() - self.start) * FPS)
        if index >= self.count:
            return False
        if index > self.index:
            try:
                self._load(index)
            except _ERRORS:
                return False
            self.index = index
        return True

    def delay_ms(self) -> int:
        deadline = self.start + (self.index + 1) / FPS
        return max(1, round((deadline - clock()) * 1000))


def open_launch(stack: ExitStack, sdl: c.CDLL, renderer: int, prefs: LaunchPreferences) -> Launch | None:
    if prefs.animation in FRAMES:
        with suppress(*_ERRORS):
            return Launch(stack, sdl, renderer, prefs)
    return None
