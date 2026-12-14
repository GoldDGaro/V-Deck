"""On-demand structured tunnel diagnostics and privacy-safe reports."""

from __future__ import annotations

import ipaddress
import json
import logging
import platform
import re
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .atomic import atomic_write_bytes
from .backends.registry import BackendRegistry
from .backends.wireguard import effective_routes, traffic_probe_targets
from .binaries import BinaryManager
from .dns import DnsManager
from .logging_utils import ErrorHistory, daily_log_path
from .models import CheckStatus, ConnectionState, RuntimeState
from .network import FirewallManager, NetworkInspector
from .runner import CommandRunner
from .security import sanitize, sanitize_report
from .storage import VDeckStore, utc_now


def _mask_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if address.version == 4:
        octets = value.split(".")
        return f"{octets[0]}.{octets[1]}.x.x"
    network = ipaddress.ip_network(f"{address}/48", strict=False)
    return f"{network.network_address.compressed}/48"


def check(status: CheckStatus, detail: str = "") -> dict[str, str]:
    return {"status": status.value, "detail": detail}


class DiagnosticsManager:
    def __init__(
        self,
        store: VDeckStore,
        registry: BackendRegistry,
        runner: CommandRunner,
        inspector: NetworkInspector,
        firewall: FirewallManager,
        binaries: BinaryManager,
        errors: ErrorHistory,
    ):
        self.store = store
        self.registry = registry
        self.runner = runner
        self.inspector = inspector
        self.firewall = firewall
        self.binaries = binaries
        self.errors = errors

    def _same_session(self, runtime: RuntimeState) -> bool:
        current = self.store.load_runtime()
        return current.state == ConnectionState.CONNECTED.value and (
            current.connection_id,
            current.interface,
            current.started_at,
        ) == (runtime.connection_id, runtime.interface, runtime.started_at)

    async def _measure_ping(self, runtime: RuntimeState, routes: list[str]) -> int | None:
        logger = getattr(self.runner, "logger", None) or logging.getLogger(__name__)
        epoch = self.store.probe_epoch
        for targets in traffic_probe_targets(routes).values():
            for target in targets:
                # Never continue probing a stale interface after Disconnect/switch.
                if epoch != self.store.probe_epoch or not runtime.interface or not self._same_session(runtime):
                    return None
                code, exit_code, exception, ping_ms = "PING_FAILED", None, None, None
                try:
                    _, device = await self.inspector.route_to(target)
                    if epoch != self.store.probe_epoch or not self._same_session(runtime):
                        return None
                    if device != runtime.interface:
                        code = "PING_ROUTE_MISMATCH"
                        continue
                    ping = await self.runner.run(
                        [
                            "ping",
                            "-6" if ":" in target else "-4",
                            "-I",
                            runtime.interface,
                            "-c",
                            "1",
                            "-W",
                            "3",
                            target,
                        ],
                        check=False,
                        timeout=5,
                    )
                    exit_code = ping.returncode
                    match = re.search(r"time[=<]([0-9.]+)\s*ms", ping.stdout)
                    if exit_code == 0 and match:
                        ping_ms = round(float(match.group(1)))
                        code = "OK"
                        return ping_ms
                except Exception as exc:
                    # Never copy raw command output, configuration or exception text.
                    exception = type(exc).__name__
                finally:
                    logger.info(
                        "diagnostic ping stage=PING target=%s interface=%s code=%s "
                        "exit_code=%s exception=%s ping_ms=%s",
                        target,
                        runtime.interface,
                        code,
                        exit_code,
                        exception,
                        ping_ms,
                    )
        return None

    async def _sample(self, runtime: RuntimeState, routes: list[str], epoch: int) -> int | None:
        if epoch != self.store.probe_epoch or not runtime.connection_id:
            return None
        ms = await self._measure_ping(runtime, routes)
        if epoch != self.store.probe_epoch or not self._same_session(runtime):
            return None
        if ms is None:
            self.store.live_ping = None
            return None
        current = self.store.get(runtime.connection_id)
        at = utc_now()
        current.last_ping_at = at
        current.last_ping_ms = ms
        self.store.update_metadata(current)
        self.store.live_ping = (current.id, runtime.started_at, ms, at)
        return ms

    async def sample_latency(self, runtime: RuntimeState) -> None:
        if not runtime.connection_id or not runtime.interface or not self._same_session(runtime):
            return
        profile = self.store.get(runtime.connection_id)
        if profile.protocol == "xray":
            return
        info = self.store.parsed_runtime_info(profile.id)
        routes = (
            effective_routes(info)
            if profile.protocol in {"wireguard", "amneziawg"}
            else list(info.get("allowed_ips", []))
        )
        await self._sample(runtime, routes, self.store.probe_epoch)

    async def collect(self, connection_id: str, *, include_external_ip: bool = False) -> dict[str, Any]:
        metadata = self.store.get(connection_id)
        runtime = self.store.load_runtime()
        epoch = self.store.probe_epoch
        if runtime.connection_id != connection_id or runtime.state != "CONNECTED":
            return dict(
                overall="NOT_APPLICABLE",
                protocol=metadata.protocol,
                checks={},
                external_ip=None,
                ping_ms=None,
                last_ping_ms=metadata.last_ping_ms,
                last_ping_at=metadata.last_ping_at,
                session_seconds=None,
                rx_bytes=0,
                tx_bytes=0,
                interface=None,
                state=runtime.state if runtime.connection_id == connection_id else "DISCONNECTED",
            )
        backend_available = True
        backend = self.registry.get(metadata.protocol)
        active = runtime.connection_id == connection_id
        try:
            status = await backend.diagnostics(metadata, runtime) if active else {"connected": False, "tunnel": False}
        except Exception:
            backend_available = False
            status = {"connected": False, "tunnel": False, "rx_bytes": 0, "tx_bytes": 0}
        info = self.store.parsed_runtime_info(connection_id)
        configured_routes = [str(item) for item in info.get("allowed_ips", [])]
        if active and runtime.interface and metadata.protocol in {"wireguard", "amneziawg"}:
            configured_routes = effective_routes(info)
        full = any(item in {"0.0.0.0/0", "::/0"} for item in configured_routes)
        initial_rx = int(status.get("rx_bytes", 0))
        initial_tx = int(status.get("tx_bytes", 0))
        ping_ms = None
        ping_available = True
        if active and status.get("connected"):
            try:
                if metadata.protocol == "xray":
                    raise ValueError("ICMP is not supported by this Xray TUN")
                ping_ms = await self._sample(runtime, configured_routes, epoch)
            except Exception:
                ping_available = False
            if backend_available:
                try:
                    status = await backend.diagnostics(metadata, runtime)
                except Exception:
                    backend_available = False
        transfer_delta = max(0, int(status.get("rx_bytes", 0)) - initial_rx) + max(
            0, int(status.get("tx_bytes", 0)) - initial_tx
        )
        routes_available = True
        route_present = False
        if active and runtime.interface:
            try:
                route_present = await self.inspector.vpn_routes_present(runtime.interface, configured_routes)
            except Exception:
                routes_available = False
        try:
            ipv6_underlay: bool | None = await self.inspector.public_ipv6_present()
        except Exception:
            ipv6_underlay = None
        vpn_has_ipv6 = any(":" in value for value in configured_routes)
        ipv6_status = CheckStatus.OK
        ipv6_detail = ""
        if ipv6_underlay is None:
            ipv6_status = CheckStatus.UNKNOWN
            ipv6_detail = "IPv6 inspection unavailable"
        elif ipv6_underlay and not vpn_has_ipv6:
            blocked = active and (runtime.firewall_active or getattr(runtime, "ipv6_guard", False))
            ipv6_status = CheckStatus.OK if blocked else CheckStatus.WARNING
            ipv6_detail = "Direct IPv6 is blocked" if blocked else "Possible IPv6 leak"
        # Public-IP requests are now a separate explicit user action. Ordinary
        # diagnostics, background ping and exported reports never send one.
        duration = None
        if active and runtime.started_at:
            try:
                started = datetime.fromisoformat(runtime.started_at)
                duration = max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
            except ValueError:
                pass
        checks = {
            "tunnel": check(
                CheckStatus.UNKNOWN
                if not backend_available
                else CheckStatus.OK
                if status.get("tunnel")
                else CheckStatus.ERROR
            ),
            "handshake_state": check(
                CheckStatus.NOT_APPLICABLE
                if metadata.protocol == "xray"
                else CheckStatus.UNKNOWN
                if not backend_available
                else CheckStatus.WARNING
                if status.get("connected") and status.get("handshake_fresh") is False
                else CheckStatus.OK
                if status.get("connected")
                else CheckStatus.ERROR,
                "No recent handshake" if status.get("connected") and status.get("handshake_fresh") is False else "",
            ),
            "traffic": check(CheckStatus.OK if transfer_delta > 0 else CheckStatus.UNKNOWN),
            "routing": check(
                CheckStatus.UNKNOWN
                if not active or not routes_available
                else CheckStatus.OK
                if route_present
                else CheckStatus.ERROR,
                "Full tunnel" if full else "Limited routing / Split tunnel",
            ),
            "internet": check(
                CheckStatus.NOT_APPLICABLE
                if metadata.protocol == "xray"
                else CheckStatus.UNKNOWN
                if not ping_available
                else CheckStatus.OK
                if ping_ms is not None
                else CheckStatus.WARNING,
                "ICMP unsupported"
                if metadata.protocol == "xray"
                else "Ping utility unavailable"
                if not ping_available
                else "ICMP may be blocked"
                if ping_ms is None
                else "",
            ),
            "ipv4": check(
                CheckStatus.UNKNOWN
                if not backend_available
                else CheckStatus.OK
                if active and status.get("connected")
                else CheckStatus.ERROR
            ),
            "ipv6": check(ipv6_status, ipv6_detail),
        }
        overall = (
            CheckStatus.ERROR
            if any(item["status"] == CheckStatus.ERROR.value for item in checks.values())
            else (
                CheckStatus.WARNING
                if any(item["status"] == CheckStatus.WARNING.value for item in checks.values())
                else CheckStatus.OK
            )
        )
        return {
            "overall": overall.value,
            "protocol": metadata.protocol,
            "checks": checks,
            "external_ip": None,
            "ping_ms": ping_ms if epoch == self.store.probe_epoch and self._same_session(runtime) else None,
            "last_ping_ms": metadata.last_ping_ms,
            "last_ping_at": metadata.last_ping_at,
            "session_seconds": duration,
            "rx_bytes": status.get("rx_bytes", 0),
            "tx_bytes": status.get("tx_bytes", 0),
            "interface": runtime.interface if active else None,
            "state": runtime.state if active else "DISCONNECTED",
        }

    async def export(self, connection_id: str, decky_version: str | None = None) -> Path:
        metadata = self.store.get(connection_id)
        diagnostics = await self.collect(connection_id)
        diagnostics["external_ip"] = _mask_ip(diagnostics.get("external_ip"))
        os_release = ""
        with suppress(OSError):
            os_release = Path("/etc/os-release").read_text(encoding="utf-8")
        logs = ""
        log_path = daily_log_path(self.store.logs)
        if log_path.exists():
            with log_path.open("rb") as stream:
                stream.seek(max(0, log_path.stat().st_size - 100_000))
                logs = stream.read(100_000).decode("utf-8", errors="replace")
        report = {
            "vdeck_version": __version__,
            "steamos": sanitize(os_release),
            "decky_version": decky_version,
            "architecture": platform.machine(),
            "platform": platform.platform(),
            "backend_versions": self.binaries.versions(),
            "network_environment": await DnsManager(self.runner).environment(),
            "connection": {"display_name": metadata.display_name, "id": metadata.id, "protocol": metadata.protocol},
            "diagnostics": diagnostics,
            "firewall_active": await self._firewall_active(),
            "recent_errors": [
                {key: sanitize_report(value) for key, value in entry.items()} for entry in self.errors.list()
            ],
            "logs": sanitize_report(logs),
        }
        name = f"vdeck-diagnostics-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        path = self.store.reports / name
        atomic_write_bytes(path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())
        return path

    async def _firewall_active(self) -> bool | None:
        try:
            return await self.firewall.active()
        except Exception:
            return None
