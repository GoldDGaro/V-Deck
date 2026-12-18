"""Graphical and command-line V-Deck setup. Packaged as a self-contained zipapp."""

from __future__ import annotations

import argparse
import ctypes
import fcntl
import hashlib
import json
import os
import platform
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

from vdeck.release_version import version_key
from vdeck.steam_entry import steam_accounts, sync_steam

BASE = Path("/var/lib/v-deck")
UNIT = Path("/etc/systemd/system/v-deck.service")
PYTHON = "/usr/bin/python3"
DECKY = "plugin_loader.service"
CORE = "v-deck.service"
SYS = "/usr/bin/systemctl"
RU = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("ru")
KDE = "/usr/bin/kdialog"
ZENITY = "/usr/bin/zenity"
MARK = "managed-client"
MIGRATION_REFUSED = 42

# The small package only reuses fixed stock files in the root-owned installation.
# Neither a path from a client nor a file from the Decky panel is a link source.
REUSABLE = {
    "bin/amneziawg-go",
    "bin/awg",
    "bin/openvpn",
    "bin/wg",
    "bin/wireguard-go",
    "bin/xray",
    "assets/launch/prism.zip",
    "assets/launch/eclipse.zip",
}
REFERENCE = b"V-Deck-Installed-SHA256-v1 "


class SetupError(Exception):
    pass


class MigrationError(SetupError):
    """Only a refused legacy import may offer a fresh installation."""


def tr(ru: str, en: str) -> str:
    return ru if RU else en


def read_info(path: Path) -> dict[str, Any]:
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise SetupError(f"Invalid metadata file: {path.name}")
            value = json.loads(stream.read(128 * 1024 + 1))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise SetupError(f"Invalid V-Deck metadata in {path.name}")
    return value


def require_idle(settings: Path | None, runtime: Path | None) -> None:
    state = read_info(settings / "state/state.json") if settings else {}
    current = read_info(runtime / "runtime.json") if runtime else {}
    if (
        state.get("desired_state", "OFF") != "OFF"
        or state.get("active_connection_id")
        or current.get("state", "DISCONNECTED") != "DISCONNECTED"
        or current.get("connection_id")
        or current.get("error_code") == "CLEANUP_PENDING"
        or any(current.get(key) for key in ("process", "interface", "owned_routes", "firewall_active", "ipv6_guard"))
        or (runtime and read_info(runtime / "dns-ownership.json"))
    ):
        raise SetupError(
            tr(
                "Отключите VPN и завершите очистку сети перед установкой.",
                "Disconnect the VPN and finish network cleanup before setup.",
            )
        )


def _reference(bundle: zipfile.ZipFile, name: str, digest: str) -> bool:
    return (
        name.removeprefix("V-Deck/") in REUSABLE
        and bundle.getinfo(name).file_size == len(REFERENCE) + 64
        and bundle.read(name) == REFERENCE + digest.encode("ascii")
    )


def _compact(bundle: zipfile.ZipFile) -> bool:
    return any(_reference(bundle, name, digest) for name, digest in json.loads(bundle.read("files.json")).items())


def _full_required() -> SetupError:
    return SetupError(
        tr(
            "Для ручной установки или восстановления скачайте Full-Setup.run со страницы релиза V-Deck.",
            "For manual installation or repair, download Full-Setup.run from the V-Deck release page.",
        )
    )


def _link_installed(rel: str, digest: str, destination: Path) -> None:
    """Called under setup.lock. A shared inode must never be written or chmodded."""
    if rel not in REUSABLE:
        raise _full_required()
    parent = BASE / "app"
    for part in ("", *Path(rel).parts[:-1]):
        parent /= part
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise _full_required()
    source = parent / Path(rel).name
    mode = 0o755 if rel.startswith("bin/") else 0o644
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != mode
            or info.st_nlink != 1
        ):
            raise _full_required()
        actual = hashlib.sha256()
        while chunk := stream.read(256 * 1024):
            actual.update(chunk)
        if actual.hexdigest() != digest:
            raise _full_required()
        os.link(source, destination, follow_symlinks=False)
        if not os.path.samestat(info, destination.lstat()):
            destination.unlink()
            raise _full_required()


def verify(bundle: zipfile.ZipFile) -> str:
    digests = json.loads(bundle.read("files.json"))
    expected = set(digests) | {
        "__main__.py",
        "files.json",
        "vdeck/__init__.py",
        "vdeck/steam_entry.py",
        "vdeck/release_version.py",
    }
    if len(bundle.namelist()) != len(expected) or set(bundle.namelist()) != expected:
        raise SetupError("Unexpected installer contents")
    for name, digest in digests.items():
        if (
            not name.startswith("V-Deck/")
            or "\\" in name
            or name != str(Path(name))
            or ".." in Path(name).parts
            or not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or (not _reference(bundle, name, digest) and hashlib.sha256(bundle.read(name)).hexdigest() != digest)
        ):
            raise SetupError(f"Invalid package entry: {name}")
    for name in (
        "launch.py",
        "bin/v-deck",
        "py_modules/vdeck/core.py",
        "py_modules/vdeck/ipc.py",
        "py_modules/vdeck/ipc_files.py",
        "py_modules/vdeck/library.py",
        "py_modules/vdeck/library_audio.py",
        "py_modules/vdeck/library_launch.py",
        "py_modules/vdeck/library_model.py",
        "py_modules/vdeck/library_preferences.py",
        "py_modules/vdeck/library_view.py",
        "py_modules/vdeck/legacy_validation.py",
        "main.py",
        "plugin.json",
        "dist/index.js",
        "v-deck.service",
        "assets/v-deck.svg",
        "assets/launch/prism.zip",
        "assets/launch/eclipse.zip",
    ):
        if f"V-Deck/{name}" not in digests:
            raise SetupError(f"Missing component: {name}")
    for source in ("vdeck/steam_entry.py", "vdeck/release_version.py"):
        if bundle.read(source) != bundle.read(f"V-Deck/py_modules/{source}"):
            raise SetupError(f"Installer module mismatch: {source}")
    versions = json.loads(bundle.read("V-Deck/backend/versions.json"))
    for name, meta in versions["components"].items():
        if digests[f"V-Deck/bin/{name}"] != meta["binary_sha256"]:
            raise SetupError(f"Native component mismatch: {name}")
    return str(json.loads(bundle.read("V-Deck/package.json"))["version"])


def unpack(bundle: zipfile.ZipFile, target: Path, *, panel: bool, library: bool = True, reuse: bool = False) -> None:
    target.mkdir(mode=0o755)
    target.chmod(0o755)
    for name, digest in json.loads(bundle.read("files.json")).items():
        rel = name.removeprefix("V-Deck/")
        if panel and not (
            rel in {"main.py", "plugin.json", "package.json", "LICENSE", "THIRD_PARTY_NOTICES.md"}
            or rel.startswith(("dist/", "py_modules/", "licenses/"))
        ):
            continue
        if (panel or not library) and (
            rel == "bin/v-deck" or rel.startswith(("py_modules/vdeck/library", "assets/launch/"))
        ):
            continue
        dest = target / rel
        dest.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        if not panel and rel in REUSABLE:
            reference = _reference(bundle, name, digest)
            if reuse:
                try:
                    _link_installed(rel, digest, dest)
                    continue
                except (OSError, SetupError) as exc:
                    if reference:
                        raise _full_required() from exc
                    # Full Setup can repair a missing or damaged local file.
            if reference:
                raise _full_required()
        data = bundle.read(name)
        if panel and rel == "plugin.json":
            manifest = json.loads(data)
            manifest["flags"] = []  # Decky runs this client as the host user.
            data = json.dumps(manifest).encode()
        with dest.open("xb") as stream:
            stream.write(data)
        dest.chmod(0o755 if rel.startswith("bin/") else 0o644)
    if panel:
        (target / MARK).touch(mode=0o644)


@contextmanager
def pinned(root: Path, *parts: str) -> Iterator[Path]:
    """Keep directory handles open while accessing the user's home from root."""
    with ExitStack() as handles:
        current = root
        for part in parts:
            descriptor = os.open(current / part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            handles.callback(os.close, descriptor)
            current = Path("/proc/self/fd") / str(descriptor)
        yield current


def legacy_settings(stack: ExitStack, home: Path, hb: Path | None) -> Path | None:
    """Check both runtime locations even if the user declined migration."""

    def directory(root: Path, *parts: str) -> Path | None:
        try:
            return stack.enter_context(pinned(root, *parts))
        except FileNotFoundError:
            return None

    settings = directory(hb, "settings", "V-Deck") if hb else None
    data = directory(hb, "data", "V-Deck") if hb else None
    if settings is None:
        settings = directory(home, ".local", "share", "v-deck")
    if settings and (settings / "state").is_symlink():
        raise SetupError("Unsafe legacy VPN state")
    require_idle(settings, data)
    if settings:
        require_idle(settings, directory(settings, "runtime"))
    return settings


def copy_profiles(source: Path, dest: Path, uid: int) -> bool:
    """Snapshot into private staging. Return whether desktop-controlled data needs validation."""
    remaining = 128 * 1024 * 1024
    entries = 8192
    needs_validation = False

    def check(info: os.stat_result) -> None:
        nonlocal needs_validation
        if info.st_uid not in (os.geteuid(), uid) or info.st_mode & 0o022:
            raise MigrationError(
                tr(
                    "Проверьте владельца и права записи старых данных VPN.",
                    "Check the owner and write permissions of the previous VPN data.",
                )
            )
        if info.st_uid != os.geteuid():
            needs_validation = True

    def unchanged(before: os.stat_result, after: os.stat_result) -> None:
        if not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns:
            raise MigrationError("Legacy profiles changed during migration")

    def copy(directory: Path, output: Path, depth: int) -> None:
        nonlocal remaining, entries
        original = directory.stat()
        check(original)
        output.mkdir(mode=0o700)
        for child in directory.iterdir():
            entries -= 1
            info = child.lstat()
            if depth > 7 or entries < 0 or stat.S_ISLNK(info.st_mode):
                raise MigrationError("Refusing unsafe legacy profile files")
            check(info)
            target = output / child.name
            if stat.S_ISDIR(info.st_mode):
                with pinned(directory, child.name) as sub:
                    unchanged(info, sub.stat())
                    copy(sub, target, depth + 1)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                remaining -= info.st_size
                if remaining < 0:
                    raise MigrationError("Legacy profiles exceed migration size limit")
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(child, flags), "rb") as src, target.open("xb") as dst:
                    unchanged(info, os.fstat(src.fileno()))
                    os.fchmod(dst.fileno(), 0o600)
                    left = info.st_size
                    while left:
                        chunk = src.read(min(left, 1024 * 1024))
                        if not chunk:
                            raise MigrationError("Legacy profile changed during migration")
                        dst.write(chunk)
                        left -= len(chunk)
                    unchanged(info, os.fstat(src.fileno()))
            else:
                raise MigrationError("Unexpected legacy profile entry")
        unchanged(original, directory.stat())

    dest.mkdir(mode=0o700)
    for key in ("configs", "state", "premium"):
        try:
            info = (source / key).lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(info.st_mode):
            raise MigrationError("Unsafe legacy profile directory")
        with pinned(source, key) as directory:
            unchanged(info, directory.stat())
            copy(directory, dest / key, 0)
    return needs_validation


def validate_copy(work: Path) -> None:
    """Use the new app's parsers offline. Never import Python from the legacy store."""
    result = subprocess.run(
        [PYTHON, "-I", "-B", str(work / "app/launch.py"), "validate", str(work / "profiles")],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=45,
        check=False,
    )
    if result.returncode:
        raise MigrationError(
            tr("Старые профили VPN не прошли проверку.", "The previous VPN profiles failed validation.")
        )


def systemctl(*args: str, check: bool = True) -> bool:
    result = subprocess.run(
        [SYS, *args],
        check=False,
        timeout=105,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"},
    )
    if check and result.returncode:
        raise SetupError("systemctl " + " ".join(args) + " failed")
    return result.returncode == 0


def replace(target: Path, staged: Path | None, backup: Path, undo: ExitStack) -> None:
    # The old tree is kept intact until the replacement and service start succeed.
    if target.is_symlink():
        raise SetupError(f"Unsafe installation path: {target.name}")
    if target.exists():
        target.rename(backup)
        undo.callback(backup.rename, target)
    if staged is not None:
        staged.rename(target)
        undo.callback(target.rename, staged)


def update_selection(previous: dict[str, Any], version: str, source: str, target: str) -> tuple[int, Path, set[str]]:
    """Use only the locked local installation, never options sent by a client."""
    before, after = version_key(source), version_key(target)
    if source != previous.get("version") or target != version or not before or not after or after <= before:
        raise SetupError("Stale update or invalid upgrade path")
    uid = previous.get("uid")
    if type(uid) is not int or not 0 < uid < 2**32 - 1:
        raise SetupError("Invalid installation owner")
    names = ("library", "decky")
    if any(type(previous.get(name)) is not bool for name in names) or not any(previous[name] for name in names):
        raise SetupError("Invalid installed components")
    selected = {name for name in names if previous[name]}
    app = BASE / "app"
    for path in (
        BASE / "installation.json",
        app,
        BASE / "profiles",
        UNIT,
        app / "package.json",
        app / "v-deck.service",
    ):
        info = path.lstat()
        expected = stat.S_ISDIR if path in (app, BASE / "profiles") else stat.S_ISREG
        if not expected(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise SetupError("Unsafe existing installation")
    if (
        read_info(app / "package.json").get("version") != source
        or (app / "bin/v-deck").is_file() != previous["library"]
        or UNIT.read_text() != (app / "v-deck.service").read_text().replace("@UID@", str(uid))
    ):
        raise SetupError("Inconsistent installation, please run Setup manually")
    preflight(previous["library"])
    return uid, Path(pwd.getpwuid(uid).pw_dir), selected


def deploy(
    bundle: zipfile.ZipFile,
    uid: int | None = None,
    home: Path | None = None,
    components: set[str] | None = None,
    *,
    migrate: bool = True,
    upgrade: tuple[str, str] | None = None,
) -> None:
    """Install in /var and /etc only. No Steam database writes as root."""
    version = verify(bundle)
    if not upgrade and _compact(bundle):
        raise _full_required()
    base = BASE
    if not upgrade:
        base.mkdir(mode=0o755, exist_ok=True)
    if base.is_symlink() or base.stat().st_uid != os.geteuid() or base.stat().st_mode & 0o022:
        raise SetupError("Unsafe V-Deck directory")
    marker = base / "installation.json"
    profiles = base / "profiles"
    app = base / "app"
    with ExitStack() as stack:
        lock = stack.enter_context((base / "setup.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = read_info(marker)
        if upgrade:
            if uid is not None or home is not None or components is not None or not migrate:
                raise SetupError("Cannot change installation options during update")
            uid, home, components = update_selection(previous, version, *upgrade)
        else:
            base.chmod(0o755)
        if uid is None or home is None or components is None:
            raise SetupError("Missing installation options")
        library, panel = "library" in components, "decky" in components
        if not migrate and (previous or not components):
            raise SetupError(
                tr(
                    "Пропустить перенос можно только при первой установке.",
                    "Only the first installation can skip legacy migration.",
                )
            )
        if previous and previous.get("uid") != uid:
            raise SetupError("V-Deck already belongs to another SteamOS user")
        if not previous and (app.exists() or UNIT.exists() or UNIT.is_symlink() or profiles.exists()):
            raise SetupError("Existing unmanaged service or data. Check V-Deck installation.")
        if not previous and not components:
            raise SetupError("V-Deck is not installed")
        if UNIT.is_symlink() or (
            UNIT.exists() and not UNIT.read_text().startswith("# Managed by the V-Deck installer")
        ):
            raise SetupError("Unexpected systemd unit")
        if previous:
            require_idle(profiles, profiles / "runtime")
        hb = None
        plugins = None
        if (home / "homebrew").is_dir():
            hb = stack.enter_context(pinned(home, "homebrew"))
            if (hb / "plugins").is_dir():
                plugins = stack.enter_context(pinned(hb, "plugins"))
        if panel and (not plugins or not systemctl("cat", DECKY, check=False)):
            raise SetupError(
                tr(
                    "Установите Decky Loader или выберите только приложение Steam.",
                    "Install Decky Loader first or select the Steam app only.",
                )
            )
        target = plugins / "V-Deck" if plugins else None
        legacy_panel = False
        has_panel = bool(target and target.exists())
        if upgrade and has_panel != panel:
            raise SetupError("Decky installation changed, please run Setup manually")
        if target and has_panel:
            with pinned(target.parent, target.name) as old:
                plugin = read_info(old / "plugin.json")
                if plugin.get("name") != "V-Deck":
                    raise SetupError("Another application occupies the V-Deck plugin folder")
                legacy_panel = not (old / MARK).exists()
                if upgrade and (
                    not (old / MARK).is_file()
                    or (old / MARK).is_symlink()
                    or plugin.get("flags") != []
                    or read_info(old / "package.json").get("version") != previous["version"]
                ):
                    raise SetupError("Decky client is not managed by this installation")
                if previous and not panel and legacy_panel and not previous.get("decky"):
                    raise SetupError("Refusing to remove a separately installed plugin")
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=base, prefix=".setup-")))
        system = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=UNIT.parent, prefix=".v-deck-")))
        panel_work = None
        if panel or has_panel:
            assert hb is not None and target is not None
            stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=hb, prefix=".v-deck-")))
            panel_work = stack.enter_context(pinned(hb, stage.name))
            info = panel_work.stat()
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise SetupError("Unsafe Decky staging directory")
        if components:
            unpack(bundle, work / "app", panel=False, library=library, reuse=bool(previous))
            unit = (work / "app/v-deck.service").read_text().replace("@UID@", str(uid))
            (system / "unit").write_text(unit)
            (system / "unit").chmod(0o644)
        if panel and panel_work:
            unpack(bundle, panel_work / "panel", panel=True)
        (work / "marker").write_text(json.dumps(dict(version=version, uid=uid, library=library, decky=panel)))
        (work / "marker").chmod(0o644)

        # Never stop an active tunnel in order to update an interface.
        if not previous or legacy_panel:
            with ExitStack() as preflight_handles:
                legacy_settings(preflight_handles, home, hb)
        decky_running = bool(panel_work and systemctl("is-active", "--quiet", DECKY, check=False))
        running = systemctl("is-active", "--quiet", CORE, check=False)
        if upgrade and not running:
            raise SetupError("V-Deck service stopped before update")
        if running and not previous:
            raise SetupError("Unexpected existing v-deck.service")
        was_enabled = bool(previous and systemctl("is-enabled", "--quiet", CORE, check=False))
        try:
            if decky_running:
                systemctl("stop", DECKY)
            if running:
                require_idle(profiles, profiles / "runtime")
                systemctl("stop", CORE)
            with ExitStack() as undo:
                legacy = legacy_settings(stack, home, hb) if not previous or legacy_panel else None
                if previous:
                    require_idle(profiles, profiles / "runtime")
                else:
                    if legacy and migrate:
                        validate = copy_profiles(legacy, work / "profiles", uid)
                        require_idle(work / "profiles", None)
                        if validate:
                            validate_copy(work)
                    else:
                        (work / "profiles").mkdir(mode=0o700)
                    replace(profiles, work / "profiles", work / "old-profiles", undo)
                replace(app, work / "app" if components else None, work / "old-app", undo)
                replace(marker, work / "marker", work / "old-marker", undo)
                if not components and was_enabled:
                    systemctl("disable", CORE)
                replace(UNIT, system / "unit" if components else None, system / "old", undo)
                if panel_work and target:
                    replace(target, panel_work / "panel" if panel else None, panel_work / "old", undo)
                systemctl("daemon-reload")
                if components:
                    undo.callback(systemctl, "disable", CORE, check=False)
                    systemctl("enable", CORE)
                    undo.callback(systemctl, "stop", CORE, check=False)
                    systemctl("start", CORE)
                if decky_running:
                    undo.callback(systemctl, "stop", DECKY, check=False)
                    systemctl("start", DECKY)
                if upgrade:
                    systemctl("is-active", "--quiet", CORE)
                    if decky_running:
                        systemctl("is-active", "--quiet", DECKY)
                if legacy_panel and panel_work and hb:
                    # Keep the old direct plugin outside Decky's plugin scan.
                    backup = Path(tempfile.mkdtemp(dir=hb, prefix="v-deck-before-setup-"))
                    (panel_work / "old").rename(backup / "V-Deck")
                undo.pop_all()
        except Exception:
            # One timeout during recovery must not skip restoring the other service.
            with ExitStack() as restore:
                if decky_running:
                    restore.callback(systemctl, "start", DECKY, check=False)
                    restore.callback(systemctl, "reset-failed", DECKY, check=False)
                if running:
                    restore.callback(systemctl, "start", CORE, check=False)
                    restore.callback(systemctl, "reset-failed", CORE, check=False)
                if was_enabled:
                    restore.callback(systemctl, "enable", CORE, check=False)
                restore.callback(systemctl, "daemon-reload", check=False)
            raise


def gui_command(*args: str) -> list[str]:
    if Path(KDE).exists():
        return [KDE, "--title", "V-Deck", *args]
    cmd = [ZENITY, "--title=V-Deck", "--width=465"]
    if args[0] == "--separate-output":
        cmd += [
            "--list",
            "--checklist",
            "--text",
            args[2],
            "--column=",
            "--column=ID",
            "--column=V-Deck",
            "--hide-column=2",
            "--print-column=2",
            "--separator=\n",
        ]
        for i in range(3, len(args), 3):
            cmd += ["TRUE" if args[i + 2] == "on" else "FALSE", args[i], args[i + 1]]
    elif args[0] == "--menu":
        cmd += ["--list", "--text", args[1], "--column=Steam", *args[2::2]]
    else:
        cmd += [
            "--no-markup",
            {"--yesno": "--question", "--error": "--error", "--msgbox": "--info"}[args[0]],
            "--text",
            args[1],
        ]
    return cmd


def dialog(*args: str) -> str:
    result = subprocess.run(gui_command(*args), text=True, capture_output=True, check=False)
    if result.returncode:
        if result.returncode != 1 or result.stderr.strip():
            print(result.stderr, file=sys.stderr)
            raise SystemExit(result.returncode)
        raise SystemExit(0)
    return result.stdout.strip()


def options(previous: dict[str, Any], home: Path) -> set[str]:
    library = previous.get("library", True)
    panel = previous.get("decky", (home / "homebrew/plugins").is_dir())
    answer = dialog(
        "--separate-output",
        "--checklist",
        tr(
            "Выберите интерфейсы. Оба используют одну службу VPN.\nЧтобы убрать интерфейс, снимите галочку.",
            "Choose interfaces for one shared VPN service.\nUncheck an installed interface to remove it.",
        ),
        "library",
        tr("Приложение в библиотеке Steam", "Steam Library app"),
        "on" if library else "off",
        "decky",
        tr("Панель Decky Loader", "Decky Loader panel"),
        "on" if panel else "off",
    )
    return {line.strip("'\" ") for line in answer.splitlines() if line.strip()}


def preflight(library: bool) -> None:
    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.version_info < (3, 10):
        raise SetupError("V-Deck requires SteamOS x86-64 with Python 3.10+")
    if not Path(SYS).exists() or not Path("/run/systemd/system").is_dir():
        raise SetupError("systemd is required")
    if library:
        for lib in ("libSDL2-2.0.so.0", "libcairo.so.2"):
            try:
                ctypes.CDLL(lib)
            except OSError as exc:
                raise SetupError(f"Missing library: {lib}") from exc


def install(command: list[str], *, graphical: bool, skip: bool) -> bool:
    """An explicit retry starts a new transaction, with the same component selection."""
    while True:
        result = subprocess.run(
            [*command, *(["--no-migrate"] if skip else [])],
            text=True,
            stderr=subprocess.PIPE if graphical else None,
            check=False,
        )
        if not result.returncode:
            return skip
        if result.returncode != MIGRATION_REFUSED or not graphical or skip:
            message = tr("Установка прервана.", "Setup did not complete.")
            raise SetupError(message + "\n" + (result.stderr or "").strip()[-650:])
        dialog(
            "--yesno",
            tr(
                "Не удалось безопасно перенести профили VPN из старого V-Deck. "
                "Выбор другого аккаунта Steam не поможет.\n\n"
                "Установить без переноса? Старые файлы останутся на месте. "
                "Конфигурации или ключи подписок потребуется добавить заново. "
                "Если у вас нет исходных файлов, выберите «Нет», чтобы отменить установку.",
                "V-Deck could not safely import the old VPN profiles. Switching Steam accounts will not help.\n\n"
                "Install without importing? Original files will stay in place. "
                "You will need to add your configurations or subscription keys again. "
                "Choose No to cancel if you do not have those files.",
            ),
        )
        skip = True


def run(args: argparse.Namespace, graphical: bool) -> str:
    executable = Path(sys.argv[0]).resolve()
    with zipfile.ZipFile(executable) as bundle:
        if args.apply_update:
            if os.geteuid() != 0:
                raise SetupError("Update requires the system installer")
            os.umask(0o022)
            deploy(bundle, upgrade=(args.apply_update[0], args.apply_update[1]))
            return ""
        version = verify(bundle)
        compact = _compact(bundle)
        if args.check:
            kind = " (compact update, installed files verified during upgrade)" if compact else ""
            return f"Verified V-Deck {version}{kind}"
        if compact:
            raise _full_required()
        if args.deploy:
            if not args.components and not args.remove:
                raise SetupError("Choose components or request removal explicitly")
            if os.geteuid() != 0:
                raise SetupError("Administrator privileges required")
            uid = int(os.environ.get("PKEXEC_UID", os.environ.get("SUDO_UID", "0")))
            if uid <= 0 or uid != args.uid:
                raise SetupError("Invalid desktop user")
            os.umask(0o022)
            deploy(bundle, uid, Path(pwd.getpwuid(uid).pw_dir), set(args.components or []), migrate=not args.no_migrate)
            return ""
    if os.geteuid() == 0:
        raise SetupError(tr("Запустите от обычного пользователя без sudo.", "Run as the desktop user without sudo."))
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    previous = read_info(BASE / "installation.json")
    skipped = False
    if args.no_migrate and previous:
        raise SetupError(tr("V-Deck уже установлен.", "V-Deck is already installed."))
    if args.remove:
        selected: set[str] = set()
    elif args.components:
        selected = set(args.components)
    elif args.sync:
        selected = {k for k in ("library", "decky") if previous.get(k)}
    elif graphical:
        selected = options(previous, home)
    else:
        raise SetupError("Use --components library decky, --components library or --components decky")
    if not selected and not args.remove and not (args.sync and previous):
        raise SetupError(tr("Выберите хотя бы один интерфейс.", "Choose at least one interface."))
    if not selected <= {"decky", "library"}:
        raise SetupError("Invalid installation selection")
    library = "library" in selected
    update_steam = library or bool(previous.get("library")) or args.sync
    account = args.account
    if update_steam:
        accounts = steam_accounts(home)
        if len(accounts) > 1 and not account and graphical:
            choices = [s for code in accounts for s in (code, f"Steam · {code}")]
            account = dialog(
                "--menu",
                tr(
                    "В какой аккаунт Steam добавить ярлык V-Deck?"
                    if library
                    else "Из какого аккаунта убрать ярлык V-Deck?",
                    "Which Steam account should get the V-Deck shortcut?"
                    if library
                    else "Remove the shortcut from which Steam account?",
                ),
                *choices,
            )
        if account is not None and account not in accounts:
            raise SetupError("Unknown Steam account")
    if args.sync and previous.get("uid") != os.getuid():
        raise SetupError("V-Deck is not installed for this account")
    if not args.sync:
        if selected:
            preflight(library)
        action = (
            tr("Установить", "Install") + f" V-Deck {version} ({', '.join(sorted(selected))})"
            if selected
            else tr("Удалить V-Deck, сохранив профили", "Remove V-Deck and keep profiles")
        )
        if graphical:
            dialog(
                "--yesno",
                action
                + "?\n\n"
                + (
                    tr(
                        "Панель V-Deck будет убрана из Decky. Настройки сохранятся.\n",
                        "The V-Deck panel will be removed. Your settings will be kept.\n",
                    )
                    if "decky" not in selected and (home / "homebrew/plugins/V-Deck").is_dir()
                    else ""
                )
                + tr(
                    "Отключите VPN. Закройте Steam для автоматической регистрации ярлыка. "
                    "При замене панели Decky перезапустится. Потребуется пароль администратора.",
                    "Disconnect the VPN. Exit Steam to register the shortcut automatically. "
                    "Replacing the panel restarts Decky. Administrator access is required.",
                ),
            )
        # The privileged half never edits shortcuts.vdf or executes in the Steam session.
        elevation = "/usr/bin/pkexec" if graphical or not sys.stdin.isatty() else "/usr/bin/sudo"
        command = [elevation, PYTHON, "-I", "-B", str(executable), "--deploy", "--uid", str(os.getuid())]
        if selected:
            command.extend(["--components", *sorted(selected)])
        else:
            command.append("--remove")
        skipped = install(command, graphical=graphical, skip=args.no_migrate)
    success = (
        tr("V-Deck готов.", "V-Deck is ready.")
        if selected
        else tr("V-Deck удалён. Профили сохранены.", "V-Deck removed. Profiles retained.")
    )
    if skipped:
        success += "\n" + tr(
            "Старые файлы сохранены. Добавьте VPN заново через «Добавить VPN».",
            "Original files retained. Import your profiles again with Add VPN.",
        )
    if update_steam:
        try:
            synced = sync_steam(home, library, account)
            if not synced and graphical and accounts:
                dialog(
                    "--yesno",
                    success
                    + "\n"
                    + tr(
                        "Закройте Steam через меню «Выход» и нажмите «Да», чтобы повторить добавление ярлыка. "
                        "Кнопка «Нет» оставит ярлыки Steam без изменений.",
                        "Exit Steam and choose Yes to retry updating the shortcut. "
                        "Choose No to leave Steam shortcuts unchanged.",
                    ),
                )
                synced = sync_steam(home, library, account)
        except (OSError, ValueError) as error:
            raise SetupError(
                success
                + "\n"
                + tr(
                    "Не удалось обновить ярлык Steam. Закройте Steam и повторите с --sync.",
                    "Steam shortcut could not be updated. Exit Steam and retry with --sync.",
                )
            ) from error
        if not synced:
            return (
                success
                + "\n"
                + tr(
                    "Для обновления ярлыка закройте Steam и повторите запуск с --sync. "
                    "Можно также управлять ярлыком V-Deck через меню Steam вручную.",
                    "Exit Steam and run again with --sync to update the shortcut, "
                    "or manage the non-Steam shortcut manually.",
                )
            )
        success += "\n" + tr("Ярлык Steam обновлён.", "Steam shortcut updated.")
    return success


def main() -> int:
    parser = argparse.ArgumentParser(prog="V-Deck Setup", allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--components", choices=["library", "decky"], nargs="+")
    mode.add_argument("--remove", action="store_true", help="Remove service and interfaces, keep VPN profiles")
    mode.add_argument("--sync", action="store_true", help="Retry Steam registration without reinstalling")
    mode.add_argument("--check", action="store_true", help="Verify package only, no system changes")
    mode.add_argument("--apply-update", nargs=2, help=argparse.SUPPRESS)
    parser.add_argument("--account", help="Numeric Steam userdata folder")
    parser.add_argument(
        "--no-migrate",
        action="store_true",
        help="First install only. Keep legacy VPN files in place without importing them",
    )
    parser.add_argument("--deploy", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--uid", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.apply_update and (args.deploy or args.uid is not None or args.no_migrate or args.account is not None):
        parser.error("--apply-update does not accept installation options")
    if args.no_migrate and (args.remove or args.sync or args.check):
        parser.error("--no-migrate is available for first installation only")
    graphical = bool(
        not args.deploy
        and not args.apply_update
        and not args.check
        and not args.components
        and (Path(KDE).exists() or Path(ZENITY).exists())
        and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    )
    try:
        message = run(args, graphical)
    except MigrationError as exc:
        print(str(exc), file=sys.stderr)
        print(
            tr(
                "Старые файлы сохранены. Если есть копия конфигураций, можно повторить с --no-migrate.",
                "Legacy files were retained. If you have your original profiles, you may retry with --no-migrate.",
            ),
            file=sys.stderr,
        )
        return MIGRATION_REFUSED
    except (SetupError, OSError, ValueError, subprocess.TimeoutExpired, zipfile.BadZipFile, KeyError) as exc:
        if graphical:
            dialog("--error", str(exc))
        else:
            print(str(exc), file=sys.stderr)
        return 1
    if message:
        if graphical:
            dialog("--msgbox", message)
        else:
            print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
