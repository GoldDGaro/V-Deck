"""Single system service for the library app and the optional Decky client."""

from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import os
import signal
import socket
from pathlib import Path
from typing import BinaryIO

from .ipc import CoreServer
from .service import VDeckService

BASE = Path("/var/lib/v-deck")
MANAGED = BASE / "installation.json"
ENGINE_LOCK = Path("/run/v-deck-engine.lock")


def managed_installation(path: Path = MANAGED) -> bool:
    try:
        selected = json.loads(path.read_bytes())
    except FileNotFoundError:
        return False
    except (ValueError, OSError):
        return True  # Uncertain ownership: do not start another engine.
    return not isinstance(selected, dict) or not (selected.get("library") is False and selected.get("decky") is False)


def claim_engine(path: Path = ENGINE_LOCK) -> BinaryIO:
    """Hold for the entire network owner's lifetime, including cleanup."""
    handle = os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+b")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise
    return handle


def notify_ready() -> None:
    address = os.environ.pop("NOTIFY_SOCKET", "")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect("\0" + address[1:] if address.startswith("@") else address)
            sock.sendall(b"READY=1")


async def serve(service: VDeckService, server: CoreServer, stop: asyncio.Event) -> None:
    await service.initialize()
    try:
        await server.start()
        notify_ready()
        await stop.wait()
    finally:
        # Closing either UI is NOT a service stop. Only systemd owns this lifecycle.
        await server.close()
        await service.shutdown()
        runtime = service.store.load_runtime()
        if runtime.state != "DISCONNECTED" or runtime.firewall_active or runtime.interface:
            # Clean up owned network changes, preserving auto-connect intent on shutdown.
            await service.manager.stop(manual=False)


async def main(uid: int) -> None:
    if uid <= 0 or os.geteuid() != 0:
        raise RuntimeError("Expected a system service and a non-root desktop user")
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    with claim_engine():
        service = VDeckService(BASE / "profiles", BASE / "app", BASE / "legacy", managed=True)
        logger = logging.getLogger("vdeck")
        logger.handlers = list(service.logger.handlers)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        await serve(service, CoreServer(service, uid), stop)
