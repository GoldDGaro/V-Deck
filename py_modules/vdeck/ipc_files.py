"""Read client-owned files without giving privileged RPCs caller-chosen paths."""

from __future__ import annotations

import os
import shlex
import stat
import tempfile
from pathlib import Path
from typing import Any

from .errors import VDeckError
from .security import MAX_CONFIG_BYTES, resolve_import_dependency

IMPORTS = {"premium_import": 0, "validate_import": 1, "import_connection": 1}
SUFFIXES = {".conf", ".ovpn", ".vpn", ".json", ".txt", ".vless"}
MAX_PARTS = 17  # one profile plus up to 16 external OpenVPN files


def _too_large() -> VDeckError:
    return VDeckError("CONFIG_TOO_LARGE", "The configuration and its referenced files are too large")


def _read(path: Path, remaining: int) -> bytes:
    # Check the opened object, not a separate stat() before opening. Never
    # follow a final symlink or block the client on a named pipe.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError("Not a regular file")
        if info.st_size > remaining:
            raise _too_large()
        data = stream.read(remaining + 1)
    if len(data) > remaining:
        raise _too_large()
    if not data:
        raise VDeckError("CONFIG_EMPTY", "Empty configuration")
    return data


def _bundle_ovpn(source: Path, data: bytes) -> list[bytes]:
    # Keep the existing containment and symlink rules. Only generated names
    # cross the privilege boundary; the core re-parses the entire configuration.
    from .parsers import OPENVPN_EXTERNAL, _openvpn_lines

    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise VDeckError("CONFIG_ENCODING", "Configuration must be UTF-8 text") from exc
    lines = text.split("\n")
    parts = [data]
    remaining = MAX_CONFIG_BYTES - len(data)
    for number, directive, tokens in _openvpn_lines(text):
        if directive not in OPENVPN_EXTERNAL or len(tokens) < 2 or tokens[1].startswith("[[INLINE]]"):
            continue
        if len(parts) >= MAX_PARTS:
            raise _too_large()
        path = resolve_import_dependency(source.parent, tokens[1])
        attachment = _read(path, remaining)
        lines[number - 1] = shlex.join([directive, f"asset-{len(parts)}", *tokens[2:]])
        parts.append(attachment)
        remaining -= len(attachment)
    if len(parts) > 1:
        parts[0] = "\n".join(lines).encode()
        if sum(map(len, parts)) > MAX_CONFIG_BYTES:
            raise _too_large()
    return parts


def pack_import(method: str, args: list[Any]) -> tuple[Path, list[bytes]]:
    """On the client, replace source paths with the extension and raw bytes."""
    from .storage import display_name_from_path

    index = IMPORTS[method]
    candidates: tuple[Any, ...]
    if method != "import_connection" and len(args) == index + 2:
        candidates = (args.pop(), args[index])
    else:
        candidates = (args[index],)
    for value in candidates:
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            continue
        source = Path(value.strip())
        try:
            data = _read(source, MAX_CONFIG_BYTES)
        except OSError:
            continue
        suffix = source.suffix.lower()
        if suffix not in SUFFIXES:
            raise VDeckError("CONFIG_EXTENSION", "Unsupported configuration file extension")
        args[index] = suffix
        if method == "import_connection":
            if len(args) == 2:
                args.append("")
            if not args[2]:
                args[2] = display_name_from_path(source)
        return source, _bundle_ovpn(source, data) if suffix == ".ovpn" else [data]
    raise VDeckError("CONFIG_FILE_NOT_ACCESSIBLE", "Cannot open the selected file")


def check_ovpn(data: bytes, parts: int) -> None:
    """Permit each staged item exactly once, even for custom IPC clients."""
    from .parsers import OPENVPN_EXTERNAL, _openvpn_lines

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise VDeckError("CONFIG_ENCODING", "Configuration must be UTF-8 text") from exc
    count = 1
    for _, directive, tokens in _openvpn_lines(text):
        if directive not in OPENVPN_EXTERNAL or len(tokens) < 2 or tokens[1].startswith("[[INLINE]]"):
            continue
        if count >= parts or tokens[1] != f"asset-{count}":
            raise VDeckError("CONFIG_UNSAFE_PATH", "Invalid OpenVPN material reference")
        count += 1
    if count != parts:
        raise VDeckError("CONFIG_UNSAFE_PATH", "Unexpected OpenVPN material")


def save_report(report: str) -> str:
    """Write the sanitized diagnostic report as the desktop user."""
    folder = Path.home() / "Downloads"
    folder.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix="vdeck-diagnostics-", suffix=".json", dir=folder, mode="w", encoding="utf-8", delete=False
    ) as output:
        output.write(report)
    return output.name
