"""Background health, latency and network monitoring for the running plugin."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from contextlib import suppress

from .diagnostics import DiagnosticsManager
from .logging_utils import safe_exception_details
from .manager import VPNManager
from .models import ConnectionState
from .runner import CommandResult, check_loader_error, child_environment
from .security import sanitize


def _suspended_seconds() -> float:
    # Linux CLOCK_BOOTTIME includes suspend; CLOCK_MONOTONIC excludes it.
    boot_clock = getattr(time, "CLOCK_BOOTTIME", None)
    if boot_clock is None:
        return 0.0
    return time.clock_gettime(boot_clock) - time.monotonic()


class NetworkMonitor:
    def __init__(self, manager: VPNManager, diagnostics: DiagnosticsManager, logger: logging.Logger):
        self.manager = manager
        self.diagnostics = diagnostics
        self.logger = logger
        self._suspended_at_last_check = _suspended_seconds()
        self._pending = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    def start(self) -> None:
        if not self._tasks:
            self._tasks = [
                asyncio.create_task(loop()) for loop in (self._health_loop, self._ping_loop, self._network_monitor)
            ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._pending.clear()

    def _request_check(self) -> None:
        # Invalidate probes started on the previous network, even while the worker is busy.
        self.manager.network_revision += 1
        self.manager.store.invalidate_ping()
        self._pending.set()

    def notice_resume(self) -> bool:
        suspended = _suspended_seconds()
        if suspended - self._suspended_at_last_check >= 1:
            self._request_check()
        self._suspended_at_last_check = suspended
        return self._pending.is_set()

    async def _health_loop(self) -> None:
        while True:
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._pending.wait(), timeout=15)
            try:
                self.notice_resume()
                if not await self.process_changes():
                    await self.manager.health_check()
            except Exception as exc:
                self.logger.warning("Health check failed: %s", safe_exception_details(exc))

    async def process_changes(self) -> bool:
        if not self._pending.is_set():
            return False
        self._pending.clear()
        await self.manager.network_event()
        return True

    async def _ping_loop(self) -> None:
        while True:
            # On Python 3.10 wait_for can swallow task cancellation when
            # an already-signalled event completes during plugin shutdown.
            requested = self.manager.latency_requested
            timer = asyncio.get_running_loop().call_later(60, requested.set)
            try:
                await requested.wait()
                requested.clear()
            finally:
                timer.cancel()
            runtime = self.manager.store.load_runtime()
            if runtime.state == ConnectionState.CONNECTED.value and runtime.connection_id:
                try:
                    await self.diagnostics.sample_latency(runtime)
                except Exception as exc:
                    self.logger.info("Active tunnel ping probe unavailable: %s", safe_exception_details(exc))

    async def _network_monitor(self) -> None:
        while True:
            try:
                await self._watch_network_devices()
            except Exception as exc:
                self.logger.warning("Network monitor failed: %s", safe_exception_details(exc))
            # NM can restart independently of Decky. Resume monitoring instead
            # of permanently losing Wi-Fi-restored events after EOF.
            await asyncio.sleep(5)

    async def _watch_network_devices(self) -> None:
        try:
            process = await asyncio.create_subprocess_exec(
                "nmcli",
                "--colors",
                "no",
                "device",
                "monitor",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=child_environment(),
            )
        except OSError as exc:
            self.logger.info("NetworkManager monitor unavailable details=%s", safe_exception_details(exc))
            return
        assert process.stdout is not None and process.stderr is not None

        async def drain_errors() -> bytes:
            tail = b""
            assert process.stderr is not None
            while chunk := await process.stderr.read(1024):
                tail = (tail + chunk)[-4096:]
            return tail

        errors = asyncio.create_task(drain_errors())
        try:
            while line := await process.stdout.readline():
                # Never log device-monitor messages (they can name profiles).
                device = line.decode(errors="replace").partition(":")[0]
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", device) or device.startswith(("vdeck-", "vdns-")):
                    continue
                self.logger.info("network device event device=%s", device)
                self._request_check()
            code = await asyncio.wait_for(process.wait(), 5)
            stderr = (await asyncio.wait_for(errors, 2)).decode(errors="replace")
            self.logger.info("stage=NETWORK_MONITOR exit_code=%s stderr=%s", code, sanitize(stderr)[-800:])
            check_loader_error(CommandResult(("nmcli",), code, "", stderr))
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 2)
                except asyncio.TimeoutError:
                    with suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
            errors.cancel()
            await asyncio.gather(errors, return_exceptions=True)
