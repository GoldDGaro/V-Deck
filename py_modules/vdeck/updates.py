"""On-demand GitHub release selection and verified local installer staging."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from . import __version__
from .atomic import atomic_write_bytes, atomic_write_json, read_json
from .binaries import VERSIONS
from .errors import VDeckError, ok
from .external_ip import host_tls_context
from .release_version import version_key as _version

RELEASES = "https://api.github.com/repos/GoldDGaro/V-Deck/releases?per_page=100"
DOWNLOADS = "https://github.com/GoldDGaro/V-Deck/releases/download"
PUBLIC_KEY = Path(__file__).with_name("update-key.pem")
SIGNATURE_SIZE = 384  # detached RSA-3072/SHA-256 signature
SETUP_ENTRIES = {"__main__.py", "files.json", "vdeck/__init__.py", "vdeck/steam_entry.py", "vdeck/release_version.py"}
MAX_METADATA = 3 * 1024 * 1024
MAX_INSTALLER = 64 * 1024 * 1024
MAX_EXTRACTED = 192 * 1024 * 1024
CHUNK = 128 * 1024
MIB = 1024 * 1024
RESERVE = 16 * MIB
REQUIRED = {
    "V-Deck/plugin.json",
    "V-Deck/package.json",
    "V-Deck/main.py",
    "V-Deck/dist/index.js",
    "V-Deck/py_modules/vdeck/service.py",
    *(f"V-Deck/bin/{name}" for name in VERSIONS),
}


def _invalid() -> VDeckError:
    return VDeckError("UPDATE_INVALID", "GitHub release or installer verification failed")


@dataclass(frozen=True)
class Release:
    version: str
    prerelease: bool
    sha256: str
    size: int
    managed: bool = False

    def cache_path(self, runtime: Path) -> Path:
        suffix = "run" if self.managed else "zip"
        return runtime / "updates" / f"vdeck-update-{self.sha256}.{suffix}"

    def fields(self) -> dict[str, Any]:
        return dict(version=self.version, prerelease=self.prerelease, sha256=self.sha256, size=self.size)

    @property
    def url(self) -> str:
        suffix = "-Setup.run" if self.managed else ".zip"
        return f"{DOWNLOADS}/v{self.version}/V-Deck-v{self.version}{suffix}"


def select_release(releases: Any, installed: str, previews: bool, managed: bool = False) -> Release | None:
    newest = _version(installed)
    if newest is None or not isinstance(releases, list):
        raise _invalid()
    selected = None
    for item in releases:
        if not isinstance(item, dict) or item.get("draft") is not False:
            continue
        tag = item.get("tag_name")
        if not isinstance(tag, str) or not tag.startswith("v") or not isinstance(item.get("prerelease"), bool):
            continue
        key = _version(tag[1:])
        if not key or key <= newest:
            continue
        preview = item["prerelease"] or not key[3]
        if preview and not previews:
            continue
        newest, selected = key, (tag, preview, item.get("assets"))
    if selected is None:
        return None

    tag, preview, assets = selected
    if not isinstance(assets, list):
        raise _invalid()
    suffix = "-Setup.run" if managed else ".zip"
    name = f"V-Deck-{tag}{suffix}"
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(matches) != 1 or matches[0].get("state") != "uploaded":
        raise _invalid()
    digest, size = matches[0].get("digest"), matches[0].get("size")
    if not isinstance(digest, str) or not re.fullmatch("sha256:[0-9a-f]{64}", digest):
        raise _invalid()
    if type(size) is not int or not 0 < size <= MAX_INSTALLER:
        raise _invalid()
    signatures = [a for a in assets if isinstance(a, dict) and a.get("name") == name + ".sig"]
    if len(signatures) != 1 or signatures[0].get("state") != "uploaded" or signatures[0].get("size") != SIGNATURE_SIZE:
        raise _unsigned()
    # Never take a download URL from the UI or release body.
    return Release(tag[1:], preview, digest[7:], size, managed)


class _AssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        target = urlsplit(newurl)
        if not (
            req.full_url.startswith(DOWNLOADS + "/")
            and target.scheme == "https"
            and target.netloc == "release-assets.githubusercontent.com"
        ):
            raise _invalid()
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _chunks(opener: urllib.request.OpenerDirector, url: str, limit: int, cancelled: threading.Event) -> Iterator[bytes]:
    request = urllib.request.Request(  # noqa: S310 -- only the fixed API and validated V-Deck asset URLs
        url,
        headers={
            "User-Agent": f"V-Deck/{__version__}",
            "Accept": "application/vnd.github+json" if url == RELEASES else "application/octet-stream",
        },
    )
    try:
        if cancelled.is_set():
            raise TimeoutError
        with opener.open(request, timeout=12) as response:
            if response.status != 200:
                raise _invalid()
            while not cancelled.is_set():
                chunk = response.read(min(CHUNK, limit + 1))
                if not chunk:
                    return
                limit -= len(chunk)
                if limit < 0:
                    raise _invalid()
                yield chunk
            raise TimeoutError
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 429 or (exc.code == 403 and exc.headers.get("X-RateLimit-Remaining") == "0"):
            raise VDeckError("UPDATE_RATE_LIMIT", "GitHub request limit reached") from exc
        raise VDeckError("UPDATE_NETWORK", "GitHub request failed") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise VDeckError("UPDATE_NETWORK", "GitHub request failed") from exc


def _unsigned() -> VDeckError:
    return VDeckError("UPDATE_SIGNATURE", "Missing or invalid release signature")


def verify_signature(path: Path, signature: Path) -> None:
    """The pinned public key always comes from the running installation."""
    try:
        info = signature.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != SIGNATURE_SIZE:
            raise _unsigned()
        subprocess.run(
            [
                "/usr/bin/openssl",
                "dgst",
                "-sha256",
                "-verify",
                str(PUBLIC_KEY),
                "-signature",
                str(signature),
                str(path),
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin"},
            timeout=12,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise _unsigned() from exc


def _verify_archive(path: Path, version: str, managed: bool = False) -> int:
    # Decky removes the old plugin before extracting the ZIP. Check identity,
    # paths, expansion size and CRCs before even requesting the prompt.
    total = 0
    names: set[str] = set()
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = info.filename
            parts = name.split("/")
            total += info.file_size
            if (
                ((len(parts) < 2 or parts[0] != "V-Deck") and not (managed and name in SETUP_ENTRIES))
                or len(parts) > 32
                or any(part in ("", ".", "..") or len(part.encode()) > 255 for part in parts)
                or "\\" in name
                or name != info.orig_filename
                or name in names
                or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                or info.flag_bits & 1
                or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or total > MAX_EXTRACTED
                or len(names) >= 1024
            ):
                raise _invalid()
            names.add(name)
        if any(str(parent) in names for name in names for parent in PurePosixPath(name).parents):
            raise _invalid()
        if managed and not (SETUP_ENTRIES | {"V-Deck/launch.py", "V-Deck/v-deck.service"}).issubset(names):
            raise _invalid()
        if not REQUIRED.issubset(names) or any(not archive.getinfo(name).file_size for name in REQUIRED):
            raise _invalid()
        for name in ("V-Deck/plugin.json", "V-Deck/package.json"):
            if archive.getinfo(name).file_size > 64 * 1024:
                raise _invalid()
        plugin = json.loads(archive.read("V-Deck/plugin.json"))
        package = json.loads(archive.read("V-Deck/package.json"))
        if not (
            isinstance(plugin, dict)
            and plugin.get("name") == "V-Deck"
            and isinstance(plugin.get("flags"), list)
            and "root" in plugin["flags"]
            and isinstance(package, dict)
            and package.get("name") == "v-deck"
            and package.get("version") == version
            and not package.get("remote_binary")
            and archive.testzip() is None
        ):
            raise _invalid()
    return total


def _private_directory(directory: Path) -> bool:
    info = directory.lstat()
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077


def clear_staged_updates(runtime: Path, logger: logging.Logger) -> None:
    """Cleanup on next plugin start. The Decky confirmation may outlive the panel."""
    directory = runtime / "updates"
    try:
        if not _private_directory(directory):
            return
        for path in directory.iterdir():
            if re.fullmatch(r"vdeck-update-[0-9a-f]{64}\.(?:zip|run)(?:\.sig)?|\.vdeck-[a-z0-9_]+\.part", path.name):
                path.unlink(missing_ok=True)
    except FileNotFoundError:
        return
    except OSError:
        logger.warning("Could not clear the update cache")


class _StorageError(VDeckError):
    """Only share storage labels and measurements, never OS messages or local paths."""

    def __init__(self, code: str, message: str, area: str, **measurements: int):
        super().__init__(code, message)
        self.area = area
        self.measurements = measurements

    def response(self, **extra: Any) -> dict[str, Any]:
        return super().response(storage_area=self.area, **self.measurements, **extra)


def _area(managed: bool, *, plugin: bool = False) -> str:
    if managed:
        return "managed"
    return "decky_plugin" if plugin else "decky_cache"


def _storage_failure(exc: OSError, area: str) -> _StorageError:
    if exc.errno in {errno.ENOSPC, errno.EDQUOT}:
        return _StorageError("UPDATE_STORAGE", "Update storage or quota exhausted", area)
    if isinstance(exc, PermissionError) or exc.errno in {errno.EACCES, errno.EPERM, errno.EROFS}:
        return _StorageError("UPDATE_PERMISSIONS", "Update storage access denied", area)
    return _StorageError("UPDATE_IO", "Update storage I/O failed", area)


def _require_space(directory: Path, size: int, area: str) -> None:
    try:
        available = shutil.disk_usage(directory).free
    except OSError as exc:
        raise _storage_failure(exc, area) from exc
    required = size + RESERVE
    if available < required:
        # Compare bytes first. Measurements describe the filesystem at this
        # stage, which may already contain the downloaded installer.
        raise _StorageError(
            "UPDATE_STORAGE",
            "Not enough free space for the update",
            area,
            needed_mib=(required + MIB - 1) // MIB,
            free_mib=max(0, available // MIB),
        )


def verify_staged(release: Release, runtime: Path, plugin: Path) -> Path:
    """Validate the trusted in-memory selection again, without contacting GitHub."""
    directory = runtime / "updates"
    target = release.cache_path(runtime)
    try:
        if not _private_directory(directory):
            raise _StorageError("UPDATE_PERMISSIONS", "Update directory must be private", _area(release.managed))
        info = target.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or info.st_size != release.size
        ):
            raise _invalid()
        digest = hashlib.sha256()
        with target.open("rb") as source:
            for chunk in iter(lambda: source.read(CHUNK), b""):
                digest.update(chunk)
        if digest.hexdigest() != release.sha256:
            raise _invalid()
        verify_signature(target, target.with_suffix(target.suffix + ".sig"))
        _require_space(
            plugin, _verify_archive(target, release.version, release.managed), _area(release.managed, plugin=True)
        )
        return target.absolute()
    except (FileNotFoundError, ValueError, TypeError, RecursionError, zipfile.BadZipFile, zlib.error) as exc:
        raise _invalid() from exc
    except OSError as exc:
        raise _storage_failure(exc, _area(release.managed)) from exc


def _stage(
    opener: urllib.request.OpenerDirector,
    release: Release,
    runtime: Path,
    plugin: Path,
    cancelled: threading.Event,
    progress: Callable[[int], None] | None,
) -> Path:
    directory = runtime / "updates"
    area = _area(release.managed)
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
    except (FileExistsError, NotADirectoryError) as exc:
        raise _StorageError("UPDATE_PERMISSIONS", "Unsafe update directory", area) from exc
    if not _private_directory(directory):
        raise _StorageError("UPDATE_PERMISSIONS", "Update directory must be private", area)
    target = release.cache_path(runtime)
    if target.exists():
        try:
            return verify_staged(release, runtime, plugin)
        except VDeckError as exc:
            if exc.code not in {"UPDATE_INVALID", "UPDATE_SIGNATURE"}:
                raise
    last_progress = 0.0
    _require_space(directory, release.size, area)
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(prefix=".vdeck-", suffix=".part", dir=directory, delete=False) as stream:
        temp = Path(stream.name)
        try:
            for chunk in _chunks(opener, release.url, release.size, cancelled):
                stream.write(chunk)
                digest.update(chunk)
                now = time.monotonic()
                if progress and (now - last_progress >= 0.25 or stream.tell() == release.size):
                    progress(stream.tell())
                    last_progress = now
            if stream.tell() != release.size or digest.hexdigest() != release.sha256:
                raise _invalid()
            stream.flush()
            os.fsync(stream.fileno())
            signature = b"".join(_chunks(opener, release.url + ".sig", SIGNATURE_SIZE, cancelled))
            signature_path = target.with_suffix(target.suffix + ".sig")
            if len(signature) != SIGNATURE_SIZE:
                raise _unsigned()
            with tempfile.NamedTemporaryFile(prefix=".vdeck-", suffix=".part", dir=directory) as sig:
                sig.write(signature)
                sig.flush()
                verify_signature(temp, Path(sig.name))
            _require_space(
                plugin, _verify_archive(temp, release.version, release.managed), _area(release.managed, plugin=True)
            )
            if cancelled.is_set():
                raise VDeckError("UPDATE_NETWORK", "Update cancelled")
            atomic_write_bytes(signature_path, signature)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    # Decky reads this after the user confirms, not when the request returns.
    return target.absolute()


def _fetch(
    logger: logging.Logger,
    previews: bool,
    expected: tuple[str, str] | None,
    runtime: Path,
    plugin: Path,
    cancelled: threading.Event,
    progress: Callable[[int], None] | None,
    managed: bool = False,
) -> tuple[Release | None, Path | None]:
    try:
        context = host_tls_context(logger)
    except VDeckError as exc:
        raise VDeckError("UPDATE_NETWORK", "System TLS trust unavailable") from exc
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _AssetRedirect(), urllib.request.HTTPSHandler(context=context)
    )
    try:
        raw = b"".join(_chunks(opener, RELEASES, MAX_METADATA, cancelled))
        release = select_release(json.loads(raw), __version__, previews, managed)
        if expected is None:
            return release, None
        if not release or expected != (release.version, release.sha256):
            raise VDeckError("UPDATE_CHANGED", "Release changed since the last check")
        return release, _stage(opener, release, runtime, plugin, cancelled, progress)
    except (ValueError, TypeError, RecursionError, zipfile.BadZipFile, zlib.error) as exc:
        raise _invalid() from exc
    except OSError as exc:
        raise _storage_failure(exc, _area(managed)) from exc


async def fetch_update(
    logger: logging.Logger,
    previews: bool,
    expected: tuple[str, str] | None,
    runtime: Path,
    plugin: Path,
    progress: Callable[[int], None] | None = None,
    managed: bool = False,
) -> tuple[Release | None, Path | None]:
    cancelled = threading.Event()
    try:
        worker = asyncio.to_thread(_fetch, logger, previews, expected, runtime, plugin, cancelled, progress, managed)
        return await asyncio.wait_for(worker, 120 if expected else 20)
    except asyncio.TimeoutError as exc:
        raise VDeckError("UPDATE_NETWORK", "GitHub request timed out") from exc
    finally:
        cancelled.set()


def previous_version(runtime: Path) -> str | None:
    """A prompt is not a successful installation. Only acknowledge the running target."""
    record = runtime / "pending-update.json"
    try:
        if record.is_symlink() or not record.is_file() or record.stat().st_size > 512:
            return None
        data = read_json(record, {})
        record.unlink(missing_ok=True)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("target") != __version__:
        return None
    old = data.get("from")
    before = _version(old) if isinstance(old, str) else None
    after = _version(__version__)
    return old if isinstance(old, str) and before and after and before < after else None


class UpdateSession:
    """One on-demand download, one verified selection, and an offline handoff."""

    def __init__(self, logger: logging.Logger, runtime: Path, plugin: Path, *, managed: bool = False):
        self.managed = managed
        self.logger = logger
        self.runtime = runtime
        self.plugin = plugin
        self.selected: Release | None = None
        self.ready: Release | None = None
        self.worker: asyncio.Task[tuple[Release | None, Path | None]] | None = None
        self.received = 0
        self.cancelled = False
        self.lock = asyncio.Lock()

    def cancel(self) -> None:
        if self.worker and not self.worker.done():
            self.cancelled = True
            self.worker.cancel()

    def reset(self) -> None:
        self.cancel()
        self.ready = self.selected = None

    def status(self, previews: bool) -> dict[str, Any]:
        release = self.selected if self.worker else self.ready
        if not release or (release.prerelease and not previews):
            return ok()
        return ok(**release.fields(), downloading=bool(self.worker), received=self.received)

    async def check(self, previews: bool) -> dict[str, Any]:
        if self.lock.locked():
            raise VDeckError("UPDATE_BUSY", "An update operation is running")
        async with self.lock:
            release, _ = await fetch_update(
                self.logger, previews, None, self.runtime, self.plugin, managed=self.managed
            )
            if release != self.ready:
                self.ready = None
            self.selected = release
            return ok(**release.fields()) if release else ok()

    async def download(
        self, version: str, sha256: str, previews: bool, emit: Callable[[dict[str, Any]], None]
    ) -> dict[str, Any]:
        if self.lock.locked():
            raise VDeckError("UPDATE_BUSY", "An update operation is running")
        async with self.lock:
            release = self.selected
            if (
                not release
                or (version, sha256) != (release.version, release.sha256)
                or (release.prerelease and not previews)
            ):
                raise VDeckError("UPDATE_CHANGED", "Check for updates again")
            self.ready = None
            self.cancelled = False
            self.received = 0
            loop = asyncio.get_running_loop()

            def progress(count: int) -> None:
                if self.worker is not worker or self.cancelled:
                    return
                self.received = count
                emit(dict(sha256=release.sha256, received=count, size=release.size))

            def report(count: int) -> None:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(progress, count)

            worker = asyncio.create_task(
                fetch_update(
                    self.logger, previews, (version, sha256), self.runtime, self.plugin, report, managed=self.managed
                )
            )
            self.worker = worker
            try:
                verified, path = await worker
                if self.cancelled:
                    raise VDeckError("UPDATE_CANCELLED", "Download cancelled")
                if not path or release != verified:
                    raise VDeckError("UPDATE_CHANGED", "Check for updates again")
                self.received = release.size
                self.ready = release
                return ok(**release.fields())
            except asyncio.CancelledError as exc:
                if not self.cancelled:
                    raise
                raise VDeckError("UPDATE_CANCELLED", "Download cancelled") from exc
            finally:
                self.worker = None

    async def verify(self, version: str, sha256: str, previews: bool) -> Path:
        release = self.ready
        if (
            not release
            or (version, sha256) != (release.version, release.sha256)
            or (release.prerelease and not previews)
        ):
            raise VDeckError("UPDATE_CHANGED", "Download a verified release first")
        try:
            return await asyncio.to_thread(verify_staged, release, self.runtime, self.plugin)
        except VDeckError as exc:
            if exc.code in {"UPDATE_INVALID", "UPDATE_SIGNATURE"}:
                self.ready = None
            raise

    def handoff(self, staged: Path) -> dict[str, Any]:
        if self.managed or not self.ready:
            raise VDeckError("UPDATE_CHANGED", "Download a verified release first")
        try:
            atomic_write_json(self.runtime / "pending-update.json", {"from": __version__, "target": self.ready.version})
        except OSError as exc:
            raise _storage_failure(exc, _area(self.managed)) from exc
        # Decky reads the literal path including spaces after the file:// prefix.
        return ok(**self.ready.fields(), uri=f"file://{staged}")
