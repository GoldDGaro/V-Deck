"""Local V-Deck API. One request per socket, or a push-only event subscription."""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import stat
import struct
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from .errors import VDeckError, ok
from .ipc_files import IMPORTS, MAX_PARTS, SUFFIXES, check_ovpn, pack_import, save_report
from .security import MAX_CONFIG_BYTES, secure_write

if TYPE_CHECKING:
    from .service import VDeckService

SOCKET_PATH = Path("/run/v-deck/core.sock")
VERSION = "vdeck/1"  # protocol version, independent of client and core release numbers
MAX_REQUEST = 32 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
MAX_CLIENTS = 12
REQUEST_TIMEOUT = 10
CALL_TIMEOUT = 120
EVENTS = {"vpn_event", "update_progress", "state_changed"}
MUTATIONS = {
    "import_connection",
    "rename_connection",
    "favorite_connection",
    "delete_connection",
    "save_credentials",
    "premium_import",
    "premium_select",
    "premium_favorite",
    "premium_forget",
    "premium_locations",
    "premium_devices",
    "premium_revoke_device",
    "update_settings",
    "set_update_prereleases",
    "disconnect",
}
Message = dict[str, Any]
Callback = Callable[[str, Message], None]

# Allowed wire signatures. Entries give the required argument count followed
# by validators for all positional arguments, including optional trailing ones.
Validator = Callable[[Any], bool]


def _text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= 4096
        and not any(c in value for c in "\x00\n\r")
        and not re.search("[\ud800-\udfff]", value)
    )


def _boolean(value: Any) -> bool:
    return type(value) is bool


def _profile(value: Any) -> bool:
    return _text(value) and bool(re.fullmatch("[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}", value))


def _release_version(value: Any) -> bool:
    from .release_version import version_key

    return _text(value) and version_key(value) is not None


def _digest(value: Any) -> bool:
    return _text(value) and bool(re.fullmatch("[0-9a-f]{64}", value))


def _subscription(value: Any) -> bool:
    return _text(value) and bool(re.fullmatch("[0-9a-f]{32}", value))


def _country(value: Any) -> bool:
    return _text(value) and bool(re.fullmatch("[A-Za-z0-9_-]{2,32}", value))


def _suffix(value: Any) -> bool:
    return _text(value) and value in SUFFIXES


def _protocol(value: Any) -> bool:
    return _text(value) and value in {"wireguard", "amneziawg", "xray", "openvpn", "auto"}


def _notifications(value: Any) -> bool:
    return value is None or (_text(value) and value in {"all", "off", "errors"})


_METHODS: dict[str, tuple[int, tuple[Validator, ...]]] = {
    "get_snapshot": (0, ()),
    "validate_import": (2, (_protocol, _suffix)),
    "import_connection": (2, (_protocol, _suffix, _text, _text, _text, _text)),
    "connect": (1, (_profile,)),
    "retry_recovery": (1, (_profile,)),
    "disconnect": (0, (_boolean,)),
    "favorite_connection": (2, (_profile, _boolean)),
    "rename_connection": (2, (_profile, _text)),
    "delete_connection": (1, (_profile,)),
    "save_credentials": (1, (_profile, _text, _text, _text)),
    "premium_subscriptions": (0, ()),
    "premium_import": (1, (_suffix,)),
    "premium_select": (2, (_subscription, _country)),
    "premium_locations": (1, (_subscription,)),
    "premium_devices": (1, (_subscription,)),
    "premium_revoke_device": (2, (_subscription, _subscription)),  # opaque single-use token
    "premium_favorite": (3, (_subscription, _country, _boolean)),
    "premium_forget": (1, (_subscription,)),
    "update_settings": (4, (_boolean, _boolean, _text, _boolean, _notifications)),
    "set_update_prereleases": (1, (_boolean,)),
    "check_update": (0, ()),
    "download_update": (2, (_release_version, _digest)),
    "cancel_update": (0, ()),
    "prepare_update": (2, (_release_version, _digest, lambda x: x == "" or _profile(x), _text)),
    "get_update_status": (0, ()),
    "get_diagnostics": (1, (_profile,)),
    "check_external_ip": (0, ()),
    "export_diagnostics": (1, (_profile, _text)),
    "subscribe": (0, ()),
}


def _invalid() -> VDeckError:
    return VDeckError("CORE_INVALID_REQUEST", "Invalid core request")


def _check(method: str, args: list[Any], sizes: list[int]) -> None:
    if (
        not isinstance(method, str)
        or method not in _METHODS
        or not isinstance(args, list)
        or not isinstance(sizes, list)
    ):
        raise _invalid()
    required, checks = _METHODS[method]
    if not required <= len(args) <= len(checks) or not all(test(args[i]) for i, test in enumerate(checks[: len(args)])):
        raise _invalid()
    if method in IMPORTS:
        if not 1 <= len(sizes) <= MAX_PARTS or not all(type(n) is int and n > 0 for n in sizes):
            raise _invalid()
        if sum(sizes) > MAX_CONFIG_BYTES or (len(sizes) > 1 and args[IMPORTS[method]] != ".ovpn"):
            raise _invalid()
    elif sizes:
        raise _invalid()


def _peer_uid(writer: asyncio.StreamWriter) -> int:
    sock = writer.get_extra_info("socket")
    option = getattr(socket, "SO_PEERCRED", None)
    if sock is None or option is None:
        raise PermissionError("Linux peer credentials required")
    credentials = struct.Struct("=iII")
    return int(credentials.unpack(sock.getsockopt(socket.SOL_SOCKET, option, credentials.size))[1])


def _packet(content: Message, limit: int = MAX_RESPONSE) -> bytes:
    data = json.dumps({"v": VERSION, **content}, ensure_ascii=False, allow_nan=False).encode()
    if len(data) > limit:
        raise _invalid()
    return struct.pack("!I", len(data)) + data


async def _receive(reader: asyncio.StreamReader, limit: int = MAX_RESPONSE) -> Message:
    (size,) = struct.unpack("!I", await reader.readexactly(4))
    if not 0 < size <= limit:
        raise _invalid()
    content = json.loads((await reader.readexactly(size)).decode("utf-8"))
    if not isinstance(content, dict):
        raise _invalid()
    if content.pop("v", None) != VERSION:
        raise VDeckError("CORE_INCOMPATIBLE", "Incompatible V-Deck core protocol")
    return content


T = TypeVar("T")


async def _bounded(operation: Awaitable[T], seconds: float) -> T:
    # Python 3.10 wait_for can swallow external cancellation when the handshake
    # completes in the same tick. The subscriber would then wait forever on unload.
    task = asyncio.ensure_future(operation)
    try:
        done, _ = await asyncio.wait({task}, timeout=seconds)
        if not done:
            raise asyncio.TimeoutError
        return task.result()
    except (asyncio.TimeoutError, asyncio.CancelledError):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise


async def _send(writer: asyncio.StreamWriter, data: bytes) -> None:
    writer.write(data)
    await _bounded(writer.drain(), REQUEST_TIMEOUT)


class CoreClient:
    """Stateless proxy. Closing an interface never shuts down the VPN."""

    def __init__(self, socket_path: Path = SOCKET_PATH) -> None:
        self.path = socket_path

    async def _open(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        opening = asyncio.create_task(asyncio.open_unix_connection(str(self.path)))
        try:
            reader, writer = await _bounded(opening, 3)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            if opening.done() and not opening.cancelled() and opening.exception() is None:
                opening.result()[1].close()
            raise
        try:
            uid = _peer_uid(writer)
            if uid != 0 and (self.path == SOCKET_PATH or uid != os.geteuid()):
                raise PermissionError("Unexpected service owner")
        except Exception:
            writer.close()
            raise
        return reader, writer

    async def call(self, method: str, *args: Any) -> Message:
        values = list(args)
        parts: list[bytes] = []
        source = None
        try:
            # An old directly installed Decky ZIP may still carry the root
            # flag. Never let it open arbitrary paths on behalf of a user.
            if (method in IMPORTS or method == "export_diagnostics") and self.path == SOCKET_PATH and os.geteuid() == 0:
                raise VDeckError("CORE_INCOMPATIBLE", "Install the unprivileged V-Deck client")
            if method in IMPORTS:
                try:
                    source, parts = await asyncio.to_thread(pack_import, method, values)
                except (OSError, ValueError, IndexError, TypeError):
                    return VDeckError("CONFIG_FILE_NOT_ACCESSIBLE", "Cannot read the selected file").response()
            sizes = list(map(len, parts))
            _check(method, values, sizes)
            if method == "subscribe":
                raise _invalid()
            request = _packet({"method": method, "args": values, "sizes": sizes}, MAX_REQUEST)
            reader, writer = await self._open()
            try:
                await _send(writer, request)
                for part in parts:
                    await _send(writer, part)
                # Unlink makes at most three bounded calls (read, revoke, readback).
                timeout = {"download_update": 135, "premium_revoke_device": 175}.get(method, CALL_TIMEOUT)
                result = await _bounded(_receive(reader), timeout)
            finally:
                writer.close()
            if result.get("success"):
                if method == "validate_import" and source:
                    from .storage import display_name_from_path

                    result.update(path=str(source), display_name=display_name_from_path(source))
                elif method == "export_diagnostics":
                    try:
                        result["path"] = await asyncio.to_thread(save_report, result.pop("report"))
                    except OSError:
                        return VDeckError("EXPORT_FAILED", "Cannot save diagnostics").response()
            return result
        except VDeckError as exc:
            return exc.response()
        except (OSError, asyncio.TimeoutError, EOFError, ValueError, RecursionError):
            return VDeckError("CORE_UNAVAILABLE", "Cannot contact the V-Deck core").response()

    async def listen(self, callback: Callback) -> None:
        """Reattach after restarts. No timers or snapshots while subscribed."""
        delay = 1
        while True:
            try:
                reader, writer = await self._open()
                try:
                    await _send(writer, _packet({"method": "subscribe", "args": [], "sizes": []}))
                    ready = await _bounded(_receive(reader), REQUEST_TIMEOUT)
                    if not ready.get("success"):
                        raise _invalid()
                    delay = 1
                    while True:
                        event = await _receive(reader)
                        if event.get("name") not in EVENTS or not isinstance(event.get("data"), dict):
                            raise _invalid()
                        callback(event["name"], event["data"])
                finally:
                    writer.close()
            except (OSError, asyncio.TimeoutError, EOFError, ValueError, RecursionError, VDeckError):
                await asyncio.sleep(delay)
                delay = min(30, delay * 2)


class CoreServer:
    """Only the configured local Linux account and root may control this service."""

    def __init__(self, service: VDeckService, uid: int, socket_path: Path = SOCKET_PATH):
        self.service = service
        self.uid = uid
        self.path = socket_path
        self._server: asyncio.AbstractServer | None = None
        self._clients: dict[asyncio.Task[None], asyncio.StreamWriter] = {}
        self._listeners: set[asyncio.StreamWriter] = set()

    async def start(self) -> None:
        import pwd

        parent = self.path.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
            raise PermissionError("Unsafe V-Deck runtime directory")
        if self.path == SOCKET_PATH and os.geteuid() != 0:
            raise PermissionError("Core must run as root")
        gid = pwd.getpwuid(self.uid).pw_gid
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            # Explicit bind keeps asyncio from silently unlinking a live server.
            sock.bind(str(self.path))
            try:
                os.chown(self.path, -1, gid)
                os.chmod(self.path, 0o660)
                self._server = await asyncio.start_unix_server(self._accept, sock=sock, backlog=MAX_CLIENTS)
            except BaseException:
                self.path.unlink(missing_ok=True)
                raise
        except BaseException:
            sock.close()
            raise
        self.service.on_event = self._emit

    async def close(self) -> None:
        if not self._server:
            return
        self.service.on_event = None
        self._server.close()
        self.path.unlink(missing_ok=True)
        for writer in self._clients.values():
            writer.close()
        if self._clients:
            _, pending = await asyncio.wait(tuple(self._clients), timeout=REQUEST_TIMEOUT)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        await self._server.wait_closed()
        self._server = None

    def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if len(self._clients) >= MAX_CLIENTS:
            writer.close()
            return
        task = asyncio.create_task(self._serve(reader, writer))
        self._clients[task] = writer
        task.add_done_callback(self._clients.pop)

    def _emit(self, name: str, data: Message) -> None:
        if name not in EVENTS or not self._listeners:
            return
        packet = _packet({"name": name, "data": data})
        for writer in tuple(self._listeners):
            if writer.is_closing() or writer.transport.get_write_buffer_size() > MAX_REQUEST:
                writer.transport.abort()
                continue
            with suppress(OSError):
                writer.write(packet)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            if _peer_uid(writer) not in {0, self.uid}:
                return
            try:
                request = await _bounded(_receive(reader, MAX_REQUEST), REQUEST_TIMEOUT)
                if set(request) != {"method", "args", "sizes"}:
                    raise _invalid()
                method, args, sizes = request["method"], request["args"], request["sizes"]
                _check(method, args, sizes)
                if method == "subscribe":
                    self._listeners.add(writer)
                    await _send(writer, _packet(ok()))
                    await reader.read(1)
                    return
                response = await self._dispatch(method, args, sizes, reader)
                packet = _packet(response)
            except VDeckError as exc:
                packet = _packet(exc.response())
            except (ValueError, TypeError, RecursionError):
                packet = _packet(_invalid().response())
            except (asyncio.TimeoutError, OSError, EOFError):
                return
            except Exception:
                # Do not expose paths, credentials or log the request body.
                self.service.logger.error("Core RPC failed")
                packet = _packet(VDeckError("INTERNAL_ERROR", "Core operation failed").response())
            await _send(writer, packet)
        except (OSError, asyncio.TimeoutError):
            writer.transport.abort()
        finally:
            self._listeners.discard(writer)
            writer.close()

    async def _dispatch(self, method: str, args: list[Any], sizes: list[int], reader: asyncio.StreamReader) -> Message:
        # Only method names checked against the explicit _METHODS table reach here.
        if method in MUTATIONS or method in {"connect", "retry_recovery"}:
            self.service._require_no_install()
        operation = getattr(self.service, method)
        response: Message
        if method in IMPORTS:
            data = await _bounded(reader.readexactly(sum(sizes)), REQUEST_TIMEOUT)
            with tempfile.TemporaryDirectory(dir=self.service.store.runtime, prefix="incoming-") as tmp:
                index = IMPORTS[method]
                source = Path(tmp) / ("profile" + args[index])
                if source.suffix == ".ovpn":
                    check_ovpn(data[: sizes[0]], len(sizes))
                offset = 0
                for i, size in enumerate(sizes):
                    target = source if i == 0 else Path(tmp) / f"asset-{i}"
                    secure_write(target, data[offset : offset + size])
                    offset += size
                args[index] = str(source)
                if method in MUTATIONS:
                    self.service._require_no_install()
                response = await operation(*args)
                if method == "validate_import":
                    response.pop("path", None)
        else:
            response = await operation(*args)
        if response.get("success"):
            if method == "export_diagnostics":
                path = Path(response.pop("path"))
                if path.parent != self.service.store.reports or path.is_symlink():
                    raise _invalid()
                response["report"] = path.read_text(encoding="utf-8")
                path.unlink()
            if method in {"connect", "disconnect", "retry_recovery"}:
                response.pop("status", None)
                for key in ("boot_id", "endpoint_cache", "process", "owned_routes"):
                    response.get("runtime", {}).pop(key, None)
            if method in MUTATIONS:
                self._emit("state_changed", {})
        return response
