"""Application service exposed through Decky's structured RPC boundary."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import __version__
from .backends import AmneziaWGBackend, BackendContext, BackendRegistry, OpenVPNBackend, WireGuardBackend
from .backends.xray import XrayBackend
from .binaries import BinaryManager
from .diagnostics import DiagnosticsManager
from .errors import VDeckError, ok
from .external_ip import lookup_external_ip
from .i18n import resolve_language
from .logging_utils import ErrorHistory, create_logger, safe_exception_details
from .manager import VPNManager
from .migration import MigrationManager
from .models import ConnectionState, Protocol
from .monitor import NetworkMonitor
from .network import DnsManager, FirewallManager, NetworkInspector, RouteManager
from .parsers import parse_config
from .premium import PremiumManager
from .runner import CommandRunner
from .security import ensure_regular_file
from .storage import VDeckStore, display_name_from_path, utc_now

if TYPE_CHECKING:
    from .updates import UpdateSession


class VDeckService:
    def __init__(
        self,
        storage_root: Path,
        plugin_root: Path,
        legacy_root: Path,
        runtime_root: Path | None = None,
        logs_root: Path | None = None,
        *,
        managed: bool = False,
    ):
        effective_logs_root = logs_root or storage_root / "logs"
        self.logger = create_logger(effective_logs_root)
        self.store = VDeckStore(storage_root, runtime_root, effective_logs_root, self.logger)
        self._last_snapshot_connection_count: int | None = None
        effective_uid = getattr(os, "geteuid", lambda: None)()
        self.logger.info(
            "runtime storage initialized settings_dir=%s runtime_dir=%s logs_dir=%s uid=%s",
            self.store.root,
            self.store.runtime,
            self.store.logs,
            effective_uid,
        )
        self.errors = ErrorHistory(self.store.state_dir / "errors.json")
        self.runner = CommandRunner(self.logger)
        self.managed = managed
        self.plugin_root = plugin_root
        self._updates: UpdateSession | None = None
        self._preparing_update = False
        self._updated_from: str | None = None
        self.on_event: Callable[[str, dict[str, Any]], None] | None = None
        self.store.on_event = self._vpn_event
        self.binaries = BinaryManager(plugin_root / "bin")
        self.inspector = NetworkInspector(self.runner)
        self.routes = RouteManager(self.runner, self.inspector)
        self.dns = DnsManager(self.runner, self.store.runtime / "dns-ownership.json")
        self.firewall = FirewallManager(self.runner)
        context = BackendContext(self.store, self.binaries, self.runner, self.inspector, self.routes, self.dns)
        self.registry = BackendRegistry(
            [AmneziaWGBackend(context), WireGuardBackend(context), OpenVPNBackend(context), XrayBackend(context)]
        )
        self.manager = VPNManager(self.store, self.registry, self.firewall, self.errors)
        self.premium = PremiumManager(self.store, self.binaries)
        self._premium_lock = asyncio.Lock()
        self.manager.premium = self.premium
        self.diagnostics = DiagnosticsManager(
            self.store, self.registry, self.runner, self.inspector, self.firewall, self.binaries, self.errors
        )
        self.migration = MigrationManager(self.store, legacy_root)
        self.monitor = NetworkMonitor(self.manager, self.diagnostics, self.logger)
        self._external_ip_lock = asyncio.Lock()
        self._external_ip_samples: dict[str, Any] = {"before": None, "after": None}

    @property
    def updater(self) -> UpdateSession:
        if self._updates is None:
            from .updates import UpdateSession

            self._updates = UpdateSession(self.logger, self.store.runtime, self.plugin_root, managed=self.managed)
        return self._updates

    def managed_update_status(self) -> dict[str, Any]:
        if not self.managed:
            return {}
        from .managed_update import status

        return status(self.store.runtime)

    def _require_no_install(self) -> None:
        if self._preparing_update or self.managed_update_status().get("installing"):
            raise VDeckError("UPDATE_BUSY", "V-Deck is being updated")

    def _vpn_event(self, event: dict[str, Any]) -> None:
        if self.on_event:
            state = self.store.load_state()
            self.on_event(
                "vpn_event",
                {
                    "id": event["id"],
                    "kind": event["kind"],
                    "language": resolve_language(state.language),
                    "notifications": state.notifications,
                },
            )

    def _update_progress(self, data: dict[str, Any]) -> None:
        if self.on_event:
            self.on_event("update_progress", data)

    async def initialize(self) -> None:
        self.binaries.prepare()
        if (self.store.runtime / "updates").exists() and not self.managed_update_status().get("installing"):
            from .updates import clear_staged_updates

            clear_staged_updates(self.store.runtime, self.logger)
        self.migration.run()
        try:
            await self.manager.initialize()
        except Exception as exc:
            # Keep RPC/UI available for diagnostics and an explicit cleanup
            # retry. Do not discard the failed recovery ownership journal.
            runtime = self.store.load_runtime()
            runtime.state = ConnectionState.ERROR.value
            runtime.error_code = exc.code if isinstance(exc, VDeckError) else "INITIALIZATION_FAILED"
            runtime.error_message = "Previous VPN resources could not be cleaned up; see technical log"
            self.store.save_runtime(runtime)
            self.logger.error("initialization cleanup pending code=%s", runtime.error_code)
        self.monitor.start()
        if not self.managed and (self.store.runtime / "pending-update.json").is_file():
            from .updates import previous_version

            self._updated_from = previous_version(self.store.runtime)

    async def shutdown(self, uninstall: bool = False) -> None:
        if self._updates:
            self._updates.cancel()
        # Stop event producers before cancelling the recovery task they can schedule.
        await self.monitor.stop()
        await self.manager.cancel_recovery()
        if uninstall:
            await self.manager.stop(manual=True)

    async def _rpc(self, operation: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
        try:
            return await operation()
        except VDeckError as exc:
            self.logger.warning("RPC error %s: %s", exc.code, exc.message)
            return exc.response()
        except Exception as exc:
            self.logger.error("Unhandled backend error code=INTERNAL_ERROR details=%s", safe_exception_details(exc))
            return VDeckError("INTERNAL_ERROR", "Unexpected V-Deck backend error").response()

    async def get_snapshot(self) -> dict[str, Any]:
        try:
            check_pending = self.monitor.notice_resume()
            result = self.manager.snapshot()
            if check_pending:
                result["runtime"]["checking_network"] = True
        except VDeckError as exc:
            self.logger.error("snapshot failed code=%s", exc.code)
            return exc.response()
        connection_count = len(result["connections"])
        if connection_count != self._last_snapshot_connection_count:
            self.logger.info("snapshot contains %d connections", connection_count)
            self._last_snapshot_connection_count = connection_count
        result["version"] = __version__
        if self._updated_from:
            result["updated_from"] = self._updated_from
        result["backend_versions"] = self.binaries.versions()
        result["resolved_language"] = resolve_language(result["settings"]["language"])
        return ok(**result)

    async def import_connection(
        self,
        protocol: str,
        path: str,
        display_name: str = "",
        username: str = "",
        password: str = "",
        passphrase: str = "",
    ) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            self.logger.info("import_connection started protocol=%s source=%s", protocol, path)
            try:
                selected = self._protocol(protocol)
                source = self._accessible_import_path(path)
                metadata = self.store.import_connection(
                    selected,
                    source,
                    display_name or None,
                    username or None,
                    password if username else None,
                    passphrase or None,
                )
                committed = self.store.get(metadata.id)
                connections = self.store.list()
                connection_count = len(connections)
                if not any(item.id == metadata.id for item in connections):
                    raise VDeckError(
                        "IMPORT_COMMIT_NOT_VISIBLE",
                        "The imported connection was committed but is not visible in storage",
                    )
            except Exception as exc:
                self.logger.warning(
                    "import_connection failed protocol=%s source=%s code=%s error=%s",
                    protocol,
                    path,
                    self._error_code(exc),
                    safe_exception_details(exc),
                )
                raise
            self.logger.info(
                "import_connection succeeded connection=%s protocol=%s connections=%d",
                committed.id,
                committed.protocol,
                connection_count,
            )
            return ok(connection=committed.to_dict(), connections_count=connection_count)

        return await self._rpc(operation)

    async def validate_import(self, protocol: str, path: str, realpath: str = "") -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            self.logger.info("file selected path=%s realpath=%s", path, realpath or "[not provided]")
            self.logger.info("protocol selected protocol=%s", protocol)
            self.logger.info("validate_import started protocol=%s", protocol)
            try:
                selected = None if protocol == "auto" else self._protocol(protocol)
                source = self._accessible_import_path(realpath, path)
                parsed = parse_config(selected, source)
            except Exception as exc:
                self.logger.warning(
                    "validate_import failed protocol=%s code=%s error=%s",
                    protocol,
                    self._error_code(exc),
                    safe_exception_details(exc),
                )
                raise
            self.logger.info("validate_import succeeded protocol=%s source=%s", parsed.protocol, source)
            return ok(
                protocol=parsed.protocol,
                path=str(source),
                display_name=display_name_from_path(source),
                requires_username_password=parsed.requires_username_password,
                requires_key_passphrase=parsed.requires_key_passphrase,
            )

        return await self._rpc(operation)

    @staticmethod
    def _protocol(value: str) -> Protocol:
        try:
            return Protocol(value)
        except ValueError as exc:
            raise VDeckError("PROTOCOL_INVALID", "Unsupported VPN protocol") from exc

    @staticmethod
    def _accessible_import_path(*values: str) -> Path:
        seen: set[str] = set()
        semantic_error: VDeckError | None = None
        for raw in values:
            value = str(raw or "").strip()
            if not value or value in seen:
                continue
            seen.add(value)
            try:
                source = ensure_regular_file(Path(value))
                with source.open("rb") as stream:
                    stream.read(1)
                return source
            except VDeckError as exc:
                if exc.code in {"CONFIG_EMPTY", "CONFIG_TOO_LARGE"}:
                    semantic_error = semantic_error or exc
            except OSError:
                continue
        if semantic_error:
            raise semantic_error
        raise VDeckError(
            "CONFIG_FILE_NOT_ACCESSIBLE",
            "The selected configuration file is not accessible to V-Deck",
        )

    @staticmethod
    def _error_code(exc: Exception) -> str:
        return exc.code if isinstance(exc, VDeckError) else type(exc).__name__

    async def connect(self, connection_id: str) -> dict[str, Any]:
        self.logger.info("connect requested connection=%s", connection_id)
        self.store.audit(connection_id, "before connect")
        try:
            return await self._rpc(lambda: self.manager.start(connection_id))
        finally:
            self.store.audit(connection_id, "after connect")

    async def retry_recovery(self, connection_id: str) -> dict[str, Any]:
        return await self._rpc(lambda: self.manager.retry_recovery(connection_id))

    async def disconnect(self, pending_cleanup_only: bool = False) -> dict[str, Any]:
        return await self._rpc(lambda: self.manager.stop(manual=True, pending_cleanup_only=pending_cleanup_only))

    async def favorite_connection(self, connection_id: str, enabled: bool) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            profile = self.store.get(connection_id)
            profile.favorite = bool(enabled)
            self.store.update_metadata(profile)
            return ok(connection=profile.to_dict())

        return await self._rpc(operation)

    async def _premium_rpc(self, operation: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
        # One account action across the library and Decky. A slow device list must
        # never block an emergency VPN disconnect or automatic network recovery.
        if self._premium_lock.locked():
            return VDeckError("OPERATION_IN_PROGRESS", "Another Premium action is in progress").response()
        async with self._premium_lock:
            return await self._rpc(operation)

    async def premium_favorite(self, subscription_id: str, country: str, enabled: bool) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            async with self.manager.lock:
                return ok(subscription=self.premium.favorite(subscription_id, country, enabled))

        return await self._rpc(operation)

    async def premium_forget(self, subscription_id: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            async with self.manager.lock:
                runtime = self.store.load_runtime()
                if (
                    runtime.state != "DISCONNECTED"
                    or runtime.firewall_active
                    or self.store.load_state().desired_state != "OFF"
                ):
                    raise VDeckError("PREMIUM_DISCONNECT_REQUIRED", "Disconnect before removing a subscription")
                for profile in self.store.list():
                    if profile.premium_id == subscription_id:
                        self.manager.delete_stored(profile.id)
                self.premium.forget(subscription_id)
                return ok()

        return await self._premium_rpc(operation)

    async def premium_subscriptions(self) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            return ok(subscriptions=self.premium.subscriptions())

        return await self._rpc(operation)

    async def premium_import(self, path: str, realpath: str = "") -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            source = self._accessible_import_path(realpath, path)
            return ok(subscription=await self.premium.import_subscription(source))

        return await self._premium_rpc(operation)

    async def premium_locations(self, subscription_id: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            return ok(subscription=await self.premium.locations(subscription_id))

        return await self._premium_rpc(operation)

    async def premium_select(self, subscription_id: str, country: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            async with self.manager.lock:
                # Do not replace keys or endpoints while a tunnel/recovery owns
                # them. Explicit OFF also clears any persistent Kill Switch.
                runtime = self.store.load_runtime()
                if runtime.state != ConnectionState.DISCONNECTED.value or runtime.firewall_active:
                    raise VDeckError("PREMIUM_DISCONNECT_REQUIRED", "Disconnect VPN before changing Premium location")
                metadata = await self.premium.select(subscription_id, country)
                return ok(connection=metadata.to_dict())

        return await self._premium_rpc(operation)

    async def premium_devices(self, subscription_id: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            return ok(**await self.premium.devices(subscription_id))

        return await self._premium_rpc(operation)

    async def premium_revoke_device(self, subscription_id: str, token: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            return ok(**await self.premium.revoke_device(subscription_id, token))

        return await self._premium_rpc(operation)

    async def rename_connection(self, connection_id: str, display_name: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            return ok(connection=self.store.rename(connection_id, display_name).to_dict())

        return await self._rpc(operation)

    async def delete_connection(self, connection_id: str) -> dict[str, Any]:
        self.logger.warning("explicit delete_connection RPC connection=%s", connection_id)
        return await self._rpc(lambda: self.manager.delete(connection_id))

    async def save_credentials(
        self, connection_id: str, username: str = "", password: str = "", passphrase: str = ""
    ) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            self.store.get(connection_id)
            self.store.save_credentials(
                connection_id, username or None, password if username else None, passphrase or None
            )
            return ok()

        return await self._rpc(operation)

    async def update_settings(
        self, auto_connect: bool, kill_switch: bool, language: str, warning_seen: bool, notifications: str | None = None
    ) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            if language not in {"automatic", "ru", "en"}:
                raise VDeckError("LANGUAGE_INVALID", "Unsupported language")
            if kill_switch and not warning_seen:
                raise VDeckError("KILL_SWITCH_CONFIRMATION_REQUIRED", "Accept the Kill Switch warning first")
            async with self.manager.lock:
                state = self.store.load_state()
                runtime = self.store.load_runtime()
                previous_kill_switch = state.kill_switch
                # Commit preferences only after the corresponding network change.
                # OFF also works while recovery is exhausted or between attempts.
                if not kill_switch and (previous_kill_switch or runtime.firewall_active):
                    await self.firewall.disable()
                    runtime.firewall_active = False
                    self.store.save_runtime(runtime)
                elif kill_switch and not previous_kill_switch and runtime.established_once and runtime.connection_id:
                    metadata = self.store.get(runtime.connection_id)
                    backend = self.registry.get(metadata.protocol)
                    try:
                        await self.manager._enable_kill_switch(backend, metadata, runtime)
                        if runtime.state == ConnectionState.CONNECTED.value:
                            await backend.verify_connected(metadata, runtime)
                    except (Exception, asyncio.CancelledError):
                        # Preserve the ownership flag if rollback itself fails.
                        await self.firewall.disable()
                        runtime.firewall_active = False
                        self.store.save_runtime(runtime)
                        raise
                state.auto_connect = bool(auto_connect)
                state.kill_switch = bool(kill_switch)
                state.kill_switch_warning_seen = bool(warning_seen)
                state.language = language
                if notifications in ("all", "errors", "off"):
                    state.notifications = str(notifications)
                self.store.save_state(state)
                self.store.save_runtime(runtime)
            return ok(settings=state.to_dict(), resolved_language=resolve_language(language))

        return await self._rpc(operation)

    async def set_update_prereleases(self, enabled: bool) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            self._require_no_install()
            if not isinstance(enabled, bool):
                raise VDeckError("UPDATE_INVALID", "Expected a boolean preference")
            async with self.manager.lock:
                state = self.store.load_state()
                if self._updates and self._updates.lock.locked():
                    raise VDeckError("UPDATE_BUSY", "An update operation is running")
                if state.update_prereleases != enabled:
                    state.update_prereleases = enabled
                    self.store.save_state(state)
                    if self._updates:
                        self._updates.reset()
            return ok()

        return await self._rpc(operation)

    def _require_update_idle(self) -> None:
        runtime = self.store.load_runtime()
        state = self.store.load_state()
        if (
            self.manager.lock.locked()
            or runtime.state != ConnectionState.DISCONNECTED.value
            or state.desired_state != "OFF"
            or state.active_connection_id
            or runtime.connection_id
            or runtime.firewall_active
            or runtime.ipv6_guard
            or runtime.process
            or runtime.interface
            or runtime.owned_routes
            or runtime.error_code == "CLEANUP_PENDING"
            or self.dns._load()
        ):
            raise VDeckError("UPDATE_VPN_ACTIVE", "Finish disconnecting VPN before updating")

    async def check_update(self) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            self._require_no_install()
            return await self.updater.check(self.store.load_state().update_prereleases is True)

        return await self._rpc(operation)

    async def get_update_status(self) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            result = self.updater.status(self.store.load_state().update_prereleases is True)
            if self._updated_from:
                result["updated_from"] = self._updated_from
            result.update(self.managed_update_status())
            return result

        return await self._rpc(operation)

    async def cancel_update(self) -> dict[str, Any]:
        if self._updates:
            self._updates.cancel()
        return ok()

    async def download_update(self, version: str, sha256: str) -> dict[str, Any]:
        # Download over the current route. Do not touch the VPN or hold its lock.
        async def operation() -> dict[str, Any]:
            self._require_no_install()
            return await self.updater.download(
                version, sha256, self.store.load_state().update_prereleases is True, self._update_progress
            )

        return await self._rpc(operation)

    async def prepare_update(
        self, version: str, sha256: str, disconnect_id: str = "", started_at: str = ""
    ) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            self._require_no_install()
            if self._premium_lock.locked():
                raise VDeckError("UPDATE_BUSY", "Finish the Premium request before updating")
            updater = self.updater
            if updater.lock.locked():
                raise VDeckError("UPDATE_BUSY", "An update operation is running")
            async with updater.lock:
                self._preparing_update = self.managed
                try:
                    return await prepare()
                finally:
                    self._preparing_update = False

        async def prepare() -> dict[str, Any]:
            updater = self.updater
            if not disconnect_id:
                self._require_update_idle()
            elif not started_at:
                raise VDeckError("UPDATE_SESSION_CHANGED", "VPN session changed")
            revision = self.manager.network_revision
            previews = self.store.load_state().update_prereleases is True
            # No GitHub requests from here on. Validate before asking the
            # VPN manager to release the explicitly confirmed session.
            staged = await updater.verify(version, sha256, previews)
            if revision != self.manager.network_revision:
                raise VDeckError("UPDATE_SESSION_CHANGED", "Network changed while verifying update")
            if disconnect_id:
                try:
                    await self.manager.stop(manual=True, expected_session=(disconnect_id, started_at))
                except VDeckError as exc:
                    if exc.code == "UPDATE_SESSION_CHANGED":
                        raise
                    raise VDeckError("UPDATE_DISCONNECT_FAILED", "Could not disconnect VPN") from exc
            self._require_update_idle()
            if self.managed:
                from .managed_update import schedule

                if not updater.ready or not updater.ready.managed:
                    raise VDeckError("UPDATE_CHANGED", "Missing verified setup")
                return await schedule(self.store.runtime, updater.ready)
            return updater.handoff(staged)

        return await self._rpc(operation)

    async def get_diagnostics(self, connection_id: str) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            diagnostics = await self.diagnostics.collect(connection_id, include_external_ip=False)
            diagnostics["external_ip_checks"] = dict(self._external_ip_samples)
            return ok(diagnostics=diagnostics)

        return await self._rpc(operation)

    async def check_external_ip(self) -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            if self._external_ip_lock.locked():
                raise VDeckError("OPERATION_IN_PROGRESS", "An external IP check is already running")
            async with self._external_ip_lock:
                runtime = self.store.load_runtime()
                revision = self.manager.network_revision
                if runtime.state == ConnectionState.CONNECTED.value:
                    slot = "after"
                elif runtime.state == ConnectionState.DISCONNECTED.value or (
                    runtime.state == ConnectionState.ERROR.value
                    and self.store.load_state().desired_state == "OFF"
                    and not (
                        runtime.interface
                        or runtime.process
                        or runtime.owned_routes
                        or runtime.firewall_active
                        or runtime.ipv6_guard
                    )
                ):
                    slot = "before"
                else:
                    raise VDeckError("EXTERNAL_IP_VPN_BUSY", "Wait for a stable connection or manually turn VPN off")
                self.logger.info("external IP check started mode=%s vpn_state=%s", slot, runtime.state)
                result = await lookup_external_ip(self.logger)
                current = self.store.load_runtime()
                if revision != self.manager.network_revision or (
                    runtime.state,
                    runtime.connection_id,
                    runtime.started_at,
                ) != (current.state, current.connection_id, current.started_at):
                    raise VDeckError("EXTERNAL_IP_NETWORK_CHANGED", "Network changed during the check; try again")
                sample = {
                    **result,
                    "checked_at": utc_now(),
                    "vpn_state": runtime.state,
                    "connection_id": runtime.connection_id if slot == "after" else None,
                    "connection_name": self.store.get(runtime.connection_id or "").display_name
                    if slot == "after"
                    else None,
                }
                self._external_ip_samples[slot] = sample
                return ok(external_ip_checks=dict(self._external_ip_samples))

        return await self._rpc(operation)

    async def export_diagnostics(self, connection_id: str, decky_version: str = "") -> dict[str, Any]:
        async def operation() -> dict[str, Any]:
            path = await self.diagnostics.export(connection_id, decky_version or None)
            return ok(path=str(path))

        return await self._rpc(operation)
