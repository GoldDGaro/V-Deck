"""Offline, single-use handoff from the core to an independent systemd service."""

from __future__ import annotations

import asyncio
import fcntl
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, BinaryIO

from . import __version__
from .atomic import atomic_write_json, read_json
from .errors import VDeckError, ok
from .release_version import version_key
from .updates import MAX_INSTALLER, Release, verify_staged

BASE = Path("/var/lib/v-deck")
JOB = "managed-update.json"
LOCK = "managed-update.lock"
LAUNCH = [
    "/usr/bin/systemd-run",
    "--unit=v-deck-update",
    "--collect",
    "--service-type=exec",
    "--property=UMask=0022",
    "/usr/bin/python3",
    "-I",
    "-B",
    str(BASE / "app/launch.py"),
    "update",
]


def _lock(runtime: Path) -> BinaryIO:
    handle = os.fdopen(os.open(runtime / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+b")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise
    return handle


def _job(runtime: Path) -> dict[str, Any]:
    try:
        data = read_json(runtime / JOB, {})
        if isinstance(data, dict) and all(
            isinstance(data.get(key), str) and version_key(data[key]) for key in ("target", "from")
        ):
            return data
    except (ValueError, RecursionError):
        pass
    return {}


def status(runtime: Path) -> dict[str, Any]:
    data = _job(runtime)
    if not data or __version__ not in (data["target"], data["from"]):
        return {}
    if data.get("phase") == "pending":
        # The launcher may not yet have reached the lock. Once it has,
        # flock keeps the lease valid through core and Decky restarts.
        started = data.get("started")
        if isinstance(started, int | float) and 0 <= time.monotonic() - started < 30:
            return {"installing": True}
        try:
            _lock(runtime).close()
        except BlockingIOError:
            return {"installing": True}
    if data["target"] == __version__:
        if data.get("phase") == "done":
            return {"updated_from": data["from"]}
        return {}
    return {"failed_version": data["target"]}


async def schedule(runtime: Path, release: Release) -> dict[str, Any]:
    """Only the core chooses the file. No URI, command or path crosses IPC."""
    if not release.managed or status(runtime).get("installing"):
        raise VDeckError("UPDATE_BUSY", "An update is in progress")
    data = dict(release.fields(), target=release.version)
    data.update({"from": __version__, "phase": "pending", "started": time.monotonic()})
    try:
        atomic_write_json(runtime / JOB, data)
        await asyncio.to_thread(subprocess.run, LAUNCH, stdin=subprocess.DEVNULL, check=True, timeout=12)
    except (OSError, subprocess.SubprocessError) as exc:
        # A timeout of the launcher is ambiguous. Never unlock a running worker.
        if not isinstance(exc, subprocess.TimeoutExpired):
            atomic_write_json(runtime / JOB, {**data, "phase": "failed"})
        raise VDeckError("UPDATE_INSTALL_FAILED", "Could not start the system update") from exc
    return ok(**release.fields(), installing=True)


def _selected(data: dict[str, Any]) -> Release:
    before = version_key(__version__)
    after = version_key(data["target"])
    digest, size = data.get("sha256"), data.get("size")
    if (
        data["from"] != __version__
        or not before
        or not after
        or after <= before
        or not isinstance(digest, str)
        or not re.fullmatch("[a-f0-9]{64}", digest)
        or type(size) is not int
        or not 0 < size <= MAX_INSTALLER
    ):
        raise ValueError("Invalid update transaction")
    return Release(data["target"], bool(data.get("prerelease")), digest, size, managed=True)


def run_worker() -> int:
    """Run outside the core's cgroup, without inheriting its ProtectHome sandbox."""
    runtime = BASE / "profiles/runtime"
    with _lock(runtime):
        data = _job(runtime)
        if data.get("phase") != "pending":
            return 1
        done = False
        path: Path | None = None
        try:
            release = _selected(data)
            path = verify_staged(release, runtime, BASE / "app")
            # No network or UI. The signed installer owns setup.lock, checks
            # the installed identity and rolls back on service start failures.
            result = subprocess.run(
                ["/usr/bin/python3", "-I", "-B", str(path), "--apply-update", __version__, release.version],
                stdin=subprocess.DEVNULL,
                check=False,
            )
            marker = read_json(BASE / "installation.json", {})
            done = isinstance(marker, dict) and marker.get("version") == release.version and result.returncode == 0
        finally:
            atomic_write_json(runtime / JOB, {**data, "phase": "done" if done else "failed"})
            if path and done:
                path.unlink(missing_ok=True)
                path.with_suffix(".run.sig").unlink(missing_ok=True)
    return 0 if done else 1
