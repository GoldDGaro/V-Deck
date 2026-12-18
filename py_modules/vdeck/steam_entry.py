"""User-side Steam shortcut registration. Never start or stop Steam.

Steam keeps a binary KeyValues tree per account. Parse just the shortcut
subset, retain the original field bytes (including non-UTF8 strings), and
decline to write when the client or an unfamiliar tree might own the file.
"""

from __future__ import annotations

import os
import re
import stat
import tempfile
import zlib
from pathlib import Path

_APP = "/var/lib/v-deck/app"
_EXE = _APP + "/bin/v-deck"
_ICON = _APP + "/assets/v-deck.svg"
_DESKTOP = f"""[Desktop Entry]
Type=Application
Name=V-Deck
Comment=Manage VPN connections
Comment[ru]=Управление VPN-подключениями
Exec={_EXE}
Icon={_ICON}
Terminal=false
Categories=Network;Utility;
X-V-Deck-Managed=true
""".encode()
_ROOT = b"\0shortcuts\0"
_EMPTY = _ROOT + b"\x08\x08"
_MAX_BYTES = 16 * 1024 * 1024
_QUOTED_EXE = f'"{_EXE}"'.encode()
# A new shortcut gets a stable suggested ID. Steam may assign a different one.
_APP_ID = (zlib.crc32(_QUOTED_EXE + b"V-Deck") | 0x80000000).to_bytes(4, "little")


class SteamEntryError(ValueError):
    """No safe automatic change can be made. Keep manual registration available."""


def _shortcut() -> bytes:
    def string(key: str, value: str = "") -> bytes:
        return f"\x01{key}\x00{value}\x00".encode()

    def number(key: str, value: int = 0) -> bytes:
        return f"\x02{key}\x00".encode() + value.to_bytes(4, "little")

    return b"".join(
        (
            b"\x02appid\0" + _APP_ID,
            string("AppName", "V-Deck"),
            string("Exe", _QUOTED_EXE.decode()),
            string("StartDir", f'"{_APP}"'),
            string("icon", _ICON),
            string("ShortcutPath"),
            string("LaunchOptions"),
            number("IsHidden"),
            number("AllowDesktopConfig", 1),
            number("AllowOverlay", 1),
            number("OpenVR"),
            number("Devkit"),
            string("DevkitGameID"),
            number("DevkitOverrideAppID"),
            number("LastPlayTime"),
            string("FlatpakAppID"),
            b"\x00tags\0\x08\x08",
        )
    )


def _string(data: bytes, pos: int) -> tuple[bytes, int]:
    end = data.find(b"\x00", pos)
    if end < 0:
        raise SteamEntryError("Unterminated Steam shortcut string")
    return data[pos:end], end + 1


def _fields(data: bytes, pos: int, depth: int = 0) -> tuple[dict[bytes, bytes], int]:
    if depth > 8:
        raise SteamEntryError("Unexpected Steam shortcut nesting")
    fields: dict[bytes, bytes] = {}
    while pos < len(data):
        kind = data[pos]
        if kind == 8:
            return fields, pos + 1
        key, pos = _string(data, pos + 1)
        key = key.lower()
        if not key or key in fields or len(fields) >= 4096:
            raise SteamEntryError("Ambiguous Steam shortcut fields")
        if (key in (b"appname", b"exe") and kind != 1) or (key == b"appid" and kind != 2):
            raise SteamEntryError("Unexpected Steam shortcut field type")
        if kind == 0:
            _, pos = _fields(data, pos, depth + 1)
            fields[key] = b""
        elif kind == 1:
            fields[key], pos = _string(data, pos)
        elif kind == 2:
            fields[key] = data[pos : pos + 4]
            pos += 4
        else:
            raise SteamEntryError("Unsupported Steam shortcut field type")
    raise SteamEntryError("Truncated Steam shortcut")


def _edit(data: bytes, enabled: bool) -> bytes:
    if not data.startswith(_ROOT) or not data.endswith(b"\x08\x08"):
        raise SteamEntryError("Invalid Steam shortcut file")
    records: list[bytes] = []
    found = False
    pos = len(_ROOT)
    index = 0
    while pos < len(data) - 2:
        if data[pos] != 0:
            raise SteamEntryError("Unexpected item in Steam shortcut list")
        key, start = _string(data, pos + 1)
        if key != str(index).encode():
            raise SteamEntryError("Unexpected Steam shortcut numbering")
        index += 1
        fields, pos = _fields(data, start)
        if b"appname" not in fields or b"exe" not in fields:
            raise SteamEntryError("Incomplete Steam shortcut")
        same_name = fields[b"appname"].lower() == b"v-deck"
        same_exe = fields[b"exe"] in (_EXE.encode(), _QUOTED_EXE)
        if same_name != same_exe or (same_name and found) or (not same_name and fields.get(b"appid") == _APP_ID):
            raise SteamEntryError("Conflicting V-Deck Steam shortcut")
        if same_name:
            found = True
            if not enabled:
                continue
        records.append(data[start:pos])
    if pos != len(data) - 2:
        raise SteamEntryError("Invalid Steam shortcut terminator")
    if enabled == found:
        return data
    if enabled:
        records.append(_shortcut())
    # Only the outer slot numbers change when a middle record is removed.
    return _ROOT + b"".join(b"\0" + str(n).encode() + b"\0" + row for n, row in enumerate(records)) + b"\x08\x08"


def _under(home: Path, directory: Path) -> Path:
    resolved = directory.resolve()
    if not resolved.is_relative_to(home):
        raise SteamEntryError("Launcher directory outside user home")
    return resolved


def _accounts(home: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    seen: set[tuple[int, int]] = set()
    roots = (".local/share/Steam", ".local/share/steam", ".steam/steam", ".steam/root")
    for root in roots:
        userdata = home / root / "userdata"
        if not userdata.is_dir():
            continue
        root_dir = _under(home, userdata)
        info = root_dir.stat()
        identity = info.st_dev, info.st_ino
        if identity in seen:
            continue
        seen.add(identity)
        for folder in root_dir.iterdir():
            if not re.fullmatch("[1-9][0-9]{0,9}", folder.name) or not folder.is_dir():
                continue
            config = _under(home, folder / "config")
            if folder.name in found and found[folder.name] != config:
                raise SteamEntryError("Multiple Steam installations for the same account")
            found[folder.name] = config
    return found


def steam_accounts(home: Path) -> list[str]:
    """Return the numeric userdata IDs only. Never read Steam login credentials."""
    return sorted(_accounts(home.resolve()))


def _steam_running(procfs: Path = Path("/proc")) -> bool:
    # Linux process names avoid stale PID files. If procfs cannot be read it
    # is safer to leave Steam registration to the user.
    try:
        for process in procfs.iterdir():
            if not process.name.isdigit():
                continue
            try:
                if process.stat().st_uid == os.geteuid() and (process / "comm").read_bytes().strip() in (
                    b"steam",
                    b"steam.sh",
                    b"steamwebhelper",
                ):
                    return True
            except (FileNotFoundError, ProcessLookupError):
                continue
    except OSError:
        return True
    return False


def _read(path: Path) -> bytes | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > _MAX_BYTES:
        raise SteamEntryError(f"Unsafe launcher file: {path.name}")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise SteamEntryError("Launcher file changed during registration")
        data = stream.read(_MAX_BYTES + 1)
    if len(data) != info.st_size:
        raise SteamEntryError("Launcher file changed during registration")
    return data


def _save(path: Path, before: bytes | None, after: bytes, *, steam: bool) -> bool:
    if before == after:
        return True
    if len(after) > _MAX_BYTES:
        raise SteamEntryError("Insufficient space in Steam shortcut file")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".v-deck-")
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if steam and _steam_running():
            return False
        if steam and before is not None:
            with tempfile.NamedTemporaryFile(
                dir=path.parent, prefix="shortcuts.vdf.v-deck.", suffix=".bak", delete=False
            ) as backup:
                backup.write(before)
                backup.flush()
                os.fsync(backup.fileno())
        if _read(path) != before:
            raise SteamEntryError("Launcher file changed during registration")
        if before is None:
            # Never replace a file created by Steam between the check and write.
            os.link(temp, path)
        else:
            os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return True
    finally:
        temp.unlink(missing_ok=True)


def sync_steam(home: Path, enabled: bool, account: str | None = None) -> list[Path]:
    """Manage the desktop launcher first, then one Steam account as that user.

    Return the synced shortcuts.vdf path, including for an idempotent run.
    An empty list means Steam was running or no unique profile could be chosen.
    In this case the KDE launcher is still ready for manual Add to Steam.
    """
    if os.geteuid() == 0:
        raise SteamEntryError("Run Steam registration as the desktop user")
    home = home.resolve(strict=True)
    launcher = _under(home, home / ".local/share/applications") / "v-deck.desktop"
    existing = _read(launcher)
    if existing is not None and b"X-V-Deck-Managed=true" not in existing.splitlines():
        raise SteamEntryError("Unmanaged V-Deck desktop entry")
    if enabled:
        _save(launcher, existing, _DESKTOP, steam=False)
    elif existing is not None:
        launcher.unlink()

    if _steam_running():
        return []
    accounts = _accounts(home)
    if account is None:
        if len(accounts) != 1:
            return []
        account = next(iter(accounts))
    if account not in accounts:
        raise SteamEntryError("Unknown Steam account")
    shortcuts = accounts[account] / "shortcuts.vdf"
    original = _read(shortcuts)
    if enabled or original is not None:
        updated = _edit(original if original is not None else _EMPTY, enabled)
        if not _save(shortcuts, original, updated, steam=True):
            return []
    return [shortcuts]
