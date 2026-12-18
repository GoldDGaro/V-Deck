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
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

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


class SetupError(Exception):
    pass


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


def require_idle(settings: Path, runtime: Path) -> None:
    state = read_info(settings / "state/state.json")
    current = read_info(runtime / "runtime.json")
    if (
        state.get("desired_state", "OFF") != "OFF"
        or state.get("active_connection_id")
        or current.get("state", "DISCONNECTED") != "DISCONNECTED"
        or any(current.get(key) for key in ("process", "interface", "owned_routes", "firewall_active", "ipv6_guard"))
        or read_info(runtime / "dns-ownership.json")
    ):
        raise SetupError(
            tr(
                "Отключите VPN и завершите очистку сети перед установкой.",
                "Disconnect the VPN and finish network cleanup before setup.",
            )
        )


def verify(bundle: zipfile.ZipFile) -> str:
    digests = json.loads(bundle.read("files.json"))
    expected = set(digests) | {"__main__.py", "files.json", "vdeck/__init__.py", "vdeck/steam_entry.py"}
    if len(bundle.namelist()) != len(expected) or set(bundle.namelist()) != expected:
        raise SetupError("Unexpected installer contents")
    for name, digest in digests.items():
        if (
            not name.startswith("V-Deck/")
            or "\\" in name
            or name != str(Path(name))
            or ".." in Path(name).parts
            or hashlib.sha256(bundle.read(name)).hexdigest() != digest
        ):
            raise SetupError(f"Invalid package entry: {name}")
    for name in (
        "launch.py",
        "bin/v-deck",
        "py_modules/vdeck/core.py",
        "py_modules/vdeck/ipc.py",
        "py_modules/vdeck/ipc_files.py",
        "py_modules/vdeck/library.py",
        "main.py",
        "plugin.json",
        "dist/index.js",
        "v-deck.service",
        "assets/v-deck.svg",
    ):
        if f"V-Deck/{name}" not in digests:
            raise SetupError(f"Missing component: {name}")
    if bundle.read("vdeck/steam_entry.py") != bundle.read("V-Deck/py_modules/vdeck/steam_entry.py"):
        raise SetupError("Steam integration mismatch")
    versions = json.loads(bundle.read("V-Deck/backend/versions.json"))
    for name, meta in versions["components"].items():
        if digests[f"V-Deck/bin/{name}"] != meta["binary_sha256"]:
            raise SetupError(f"Native component mismatch: {name}")
    return str(json.loads(bundle.read("V-Deck/package.json"))["version"])


def unpack(bundle: zipfile.ZipFile, target: Path, *, panel: bool) -> None:
    target.mkdir(mode=0o755)
    target.chmod(0o755)
    for name in json.loads(bundle.read("files.json")):
        rel = name.removeprefix("V-Deck/")
        if panel and not (
            rel in {"main.py", "plugin.json", "package.json", "LICENSE", "THIRD_PARTY_NOTICES.md"}
            or rel.startswith(("dist/", "py_modules/", "licenses/"))
        ):
            continue
        if panel and rel.startswith("py_modules/vdeck/library"):
            continue
        dest = target / rel
        dest.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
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


def copy_profiles(source: Path, dest: Path) -> None:
    """Only copy private files produced by the previous privileged backend."""
    remaining = 128 * 1024 * 1024

    def copy(directory: Path, output: Path, depth: int) -> None:
        nonlocal remaining
        output.mkdir(mode=0o700)
        for child in directory.iterdir():
            info = child.lstat()
            if depth > 7 or info.st_uid != os.geteuid() or info.st_mode & 0o022 or child.is_symlink():
                raise SetupError("Refusing unsafe legacy profile files")
            target = output / child.name
            if stat.S_ISDIR(info.st_mode):
                with pinned(directory, child.name) as sub:
                    copy(sub, target, depth + 1)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                remaining -= info.st_size
                if remaining < 0:
                    raise SetupError("Legacy profiles exceed migration size limit")
                with os.fdopen(os.open(child, os.O_RDONLY | os.O_NOFOLLOW), "rb") as src, target.open("xb") as dst:
                    if not os.path.samestat(info, os.fstat(src.fileno())):
                        raise SetupError("Legacy profile changed during migration")
                    os.fchmod(dst.fileno(), 0o600)
                    shutil.copyfileobj(src, dst)
            else:
                raise SetupError("Unexpected legacy profile entry")

    dest.mkdir(mode=0o700)
    for key in ("configs", "state", "premium"):
        if not (source / key).exists():
            continue
        with pinned(source, key) as directory:
            info = directory.stat()
            if info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise SetupError("Legacy profiles must be private")
            copy(directory, dest / key, 0)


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


def deploy(bundle: zipfile.ZipFile, uid: int, home: Path, components: set[str]) -> None:
    """Install in /var and /etc only. No Steam database writes as root."""
    version = verify(bundle)
    library, panel = "library" in components, "decky" in components
    base = BASE
    base.mkdir(mode=0o755, exist_ok=True)
    if base.is_symlink() or base.stat().st_uid != os.geteuid() or base.stat().st_mode & 0o022:
        raise SetupError("Unsafe V-Deck directory")
    base.chmod(0o755)
    marker = base / "installation.json"
    profiles = base / "profiles"
    app = base / "app"
    with ExitStack() as stack:
        lock = stack.enter_context((base / "setup.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = read_info(marker)
        if previous and previous.get("uid") != uid:
            raise SetupError("V-Deck already belongs to another SteamOS user")
        if not previous and (app.exists() or UNIT.exists() or UNIT.is_symlink() or profiles.exists()):
            raise SetupError("Existing unmanaged service or data. Check V-Deck installation.")
        if not previous and not components:
            raise SetupError("V-Deck is not installed")
        if UNIT.exists() and not UNIT.read_text().startswith("# Managed by the V-Deck installer"):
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
        if target and has_panel:
            with pinned(target.parent, target.name) as old:
                if read_info(old / "plugin.json").get("name") != "V-Deck":
                    raise SetupError("Another application occupies the V-Deck plugin folder")
                legacy_panel = not (old / MARK).exists()
                if previous and not panel and legacy_panel and not previous.get("decky"):
                    raise SetupError("Refusing to remove a separately installed plugin")
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=base, prefix=".setup-")))
        system = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=UNIT.parent, prefix=".v-deck-")))
        panel_work = None
        if panel or has_panel:
            assert hb is not None and target is not None
            panel_work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=hb, prefix=".v-deck-")))
        if components:
            unpack(bundle, work / "app", panel=False)
            if not library:
                (work / "app/bin/v-deck").unlink()
                for module in (work / "app/py_modules/vdeck").glob("library*.py"):
                    module.unlink()
            unit = (work / "app/v-deck.service").read_text().replace("@UID@", str(uid))
            (system / "unit").write_text(unit)
            (system / "unit").chmod(0o644)
        if panel and panel_work:
            unpack(bundle, panel_work / "panel", panel=True)
        (work / "marker").write_text(json.dumps(dict(version=version, uid=uid, library=library, decky=panel)))
        (work / "marker").chmod(0o644)

        # Never stop an active tunnel in order to update an interface.
        if (not previous or legacy_panel) and hb:
            require_idle(hb / "settings/V-Deck", hb / "data/V-Deck")
        decky_running = bool(panel_work and systemctl("is-active", "--quiet", DECKY, check=False))
        running = systemctl("is-active", "--quiet", CORE, check=False)
        if running and not previous:
            raise SetupError("Unexpected existing v-deck.service")
        was_enabled = bool(previous and systemctl("is-enabled", "--quiet", CORE, check=False))
        if decky_running:
            systemctl("stop", DECKY)
        try:
            if running:
                require_idle(profiles, profiles / "runtime")
                systemctl("stop", CORE)
            with ExitStack() as undo:
                if legacy_panel and hb:
                    require_idle(hb / "settings/V-Deck", hb / "data/V-Deck")
                if previous:
                    require_idle(profiles, profiles / "runtime")
                else:
                    legacy = None
                    if hb:
                        require_idle(hb / "settings/V-Deck", hb / "data/V-Deck")
                        if (hb / "settings/V-Deck").is_dir():
                            legacy = stack.enter_context(pinned(hb, "settings", "V-Deck"))
                    if not legacy and (home / ".local/share/v-deck").is_dir():
                        legacy = stack.enter_context(pinned(home, ".local", "share", "v-deck"))
                    if legacy:
                        copy_profiles(legacy, work / "profiles")
                        require_idle(work / "profiles", legacy / "runtime")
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
                    systemctl("enable", CORE)
                    undo.callback(systemctl, "disable", CORE, check=False)
                    undo.callback(systemctl, "stop", CORE, check=False)
                    systemctl("start", CORE)
                if decky_running:
                    systemctl("start", DECKY)
                if legacy_panel and panel_work and hb:
                    # Keep the old direct plugin outside Decky's plugin scan.
                    backup = Path(tempfile.mkdtemp(dir=hb, prefix="v-deck-before-setup-"))
                    (panel_work / "old").rename(backup / "V-Deck")
                undo.pop_all()
        except Exception:
            systemctl("daemon-reload", check=False)
            if was_enabled:
                systemctl("enable", CORE, check=False)
            if running:
                systemctl("start", CORE, check=False)
            if decky_running:
                systemctl("start", DECKY, check=False)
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


def run(args: argparse.Namespace, graphical: bool) -> str:
    executable = Path(sys.argv[0]).resolve()
    with zipfile.ZipFile(executable) as bundle:
        version = verify(bundle)
        if args.check:
            return f"Verified V-Deck {version}"
        if args.deploy:
            if not args.components and not args.remove:
                raise SetupError("Choose components or request removal explicitly")
            if os.geteuid() != 0:
                raise SetupError("Administrator privileges required")
            uid = int(os.environ.get("PKEXEC_UID", os.environ.get("SUDO_UID", "0")))
            if uid <= 0 or uid != args.uid:
                raise SetupError("Invalid desktop user")
            os.umask(0o022)
            deploy(bundle, uid, Path(pwd.getpwuid(uid).pw_dir), set(args.components or []))
            return ""
    if os.geteuid() == 0:
        raise SetupError(tr("Запустите от обычного пользователя без sudo.", "Run as the desktop user without sudo."))
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    previous = read_info(BASE / "installation.json")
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
            account = dialog("--menu", tr("Выберите профиль Steam", "Choose Steam profile"), *choices)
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
        result = subprocess.run(command, text=True, stderr=subprocess.PIPE if graphical else None, check=False)
        if result.returncode:
            message = tr("Установка прервана.", "Setup did not complete.")
            raise SetupError(message + "\n" + (result.stderr or "").strip()[-650:])
    success = (
        tr("V-Deck готов.", "V-Deck is ready.")
        if selected
        else tr("V-Deck удалён. Профили сохранены.", "V-Deck removed. Profiles retained.")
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
    parser = argparse.ArgumentParser(prog="V-Deck Setup")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--components", choices=["library", "decky"], nargs="+")
    mode.add_argument("--remove", action="store_true", help="Remove service and interfaces, keep VPN profiles")
    mode.add_argument("--sync", action="store_true", help="Retry Steam registration without reinstalling")
    mode.add_argument("--check", action="store_true", help="Verify package only, no system changes")
    parser.add_argument("--account", help="Numeric Steam userdata folder")
    parser.add_argument("--deploy", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--uid", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    graphical = bool(
        not args.deploy
        and not args.check
        and not args.components
        and (Path(KDE).exists() or Path(ZENITY).exists())
        and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    )
    try:
        message = run(args, graphical)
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
