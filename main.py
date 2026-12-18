"""Decky Loader entry point for V-Deck."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Any, BinaryIO

import decky

PLUGIN_ROOT = Path(decky.DECKY_PLUGIN_DIR)
MODULE_ROOT = PLUGIN_ROOT / "py_modules"
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from vdeck import __version__  # noqa: E402
from vdeck.core import claim_engine, managed_installation  # noqa: E402
from vdeck.import_logging import log_import_event  # noqa: E402
from vdeck.ipc import CoreClient  # noqa: E402
from vdeck.service import VDeckService  # noqa: E402


class Plugin:
    service: VDeckService
    _client: CoreClient | None = None
    _listener: asyncio.Task[None] | None = None
    _owner: BinaryIO | None = None

    async def _main(self) -> None:
        self._events: set[asyncio.Task[None]] = set()
        # A missing or temporarily restarting service must never spawn a second VPN.
        # A directly installed legacy Decky ZIP remains self-contained until migration.
        if (PLUGIN_ROOT / "managed-client").exists() or managed_installation() or os.geteuid() != 0:
            self._client = CoreClient()
            self._listener = asyncio.create_task(self._client.listen(self._send_event))
            return
        self._owner = claim_engine()
        fallback_root = Path(decky.DECKY_USER_HOME) / ".local" / "share" / "v-deck"
        settings_value = str(getattr(decky, "DECKY_PLUGIN_SETTINGS_DIR", "") or "").strip()
        storage_root = Path(settings_value) if settings_value else fallback_root
        runtime_value = str(getattr(decky, "DECKY_PLUGIN_RUNTIME_DIR", "") or "").strip()
        runtime_root = Path(runtime_value) if runtime_value else storage_root / "runtime"
        logs_value = str(getattr(decky, "DECKY_PLUGIN_LOG_DIR", "") or "").strip()
        logs_root = Path(logs_value) if logs_value else storage_root / "logs"
        legacy_root = Path(decky.DECKY_USER_HOME) / ".local" / "share" / "vpn-deck" / "configs"
        self.service = VDeckService(storage_root, PLUGIN_ROOT, legacy_root, runtime_root, logs_root)
        self.service.on_event = self._send_event
        # Decky's plugin-specific logger shares the same daily sanitized sink.
        for handler in list(decky.logger.handlers):
            decky.logger.removeHandler(handler)
            handler.close()
        for handler in self.service.logger.handlers:
            decky.logger.addHandler(handler)
        decky.logger.propagate = False
        package_logger = logging.getLogger("vdeck")
        package_logger.handlers = list(self.service.logger.handlers)
        package_logger.setLevel(logging.INFO)
        package_logger.propagate = False
        await self.service.initialize()
        decky.logger.info("V-Deck %s initialized", __version__)

    def _send_event(self, name: str, data: dict[str, Any]) -> None:
        async def emit() -> None:
            try:
                await decky.emit(name, data)
            except Exception:
                decky.logger.debug("Decky event unavailable: %s", name)

        task = asyncio.create_task(emit())
        self._events.add(task)
        task.add_done_callback(self._events.discard)

    async def _unload(self) -> None:
        if self._listener:
            self._listener.cancel()
            await asyncio.gather(self._listener, return_exceptions=True)
            self._listener = None
        if not self._client:
            self.service.on_event = None
        for task in self._events:
            task.cancel()
        await asyncio.gather(*self._events, return_exceptions=True)
        if not self._client:
            await self.service.shutdown(uninstall=False)
            if self._owner:
                self._owner.close()
                self._owner = None

    async def _uninstall(self) -> None:
        if not self._client:
            await self.service.shutdown(uninstall=True)

    async def _call(self, method: str, *args: Any) -> dict[str, Any]:
        if self._client:
            result = await self._client.call(method, *args)
            if method == "get_snapshot":
                result["managed"] = True
            return result
        return await getattr(self.service, method)(*args)

    async def get_snapshot(self) -> dict[str, Any]:
        return await self._call("get_snapshot")

    async def log_import_event(self, event: str, details: dict[str, Any]) -> dict[str, Any]:
        return log_import_event(decky.logger if self._client else self.service.logger, event, details)

    async def import_connection(
        self,
        protocol: str,
        path: str,
        display_name: str = "",
        username: str = "",
        password: str = "",
        passphrase: str = "",
    ) -> dict[str, Any]:
        return await self._call("import_connection", protocol, path, display_name, username, password, passphrase)

    async def validate_import(self, protocol: str, path: str, realpath: str = "") -> dict[str, Any]:
        return await self._call("validate_import", protocol, path, realpath)

    async def connect(self, connection_id: str) -> dict[str, Any]:
        return await self._call("connect", connection_id)

    async def favorite_connection(self, connection_id: str, enabled: bool) -> dict[str, Any]:
        return await self._call("favorite_connection", connection_id, enabled)

    async def premium_favorite(self, subscription_id: str, country: str, enabled: bool) -> dict[str, Any]:
        return await self._call("premium_favorite", subscription_id, country, enabled)

    async def premium_forget(self, subscription_id: str) -> dict[str, Any]:
        return await self._call("premium_forget", subscription_id)

    async def premium_subscriptions(self) -> dict[str, Any]:
        return await self._call("premium_subscriptions")

    async def premium_import(self, path: str, realpath: str = "") -> dict[str, Any]:
        return await self._call("premium_import", path, realpath)

    async def premium_locations(self, subscription_id: str) -> dict[str, Any]:
        return await self._call("premium_locations", subscription_id)

    async def premium_devices(self, subscription_id: str) -> dict[str, Any]:
        return await self._call("premium_devices", subscription_id)

    async def premium_revoke_device(self, subscription_id: str, token: str) -> dict[str, Any]:
        return await self._call("premium_revoke_device", subscription_id, token)

    async def premium_select(self, subscription_id: str, country: str) -> dict[str, Any]:
        return await self._call("premium_select", subscription_id, country)

    async def retry_recovery(self, connection_id: str) -> dict[str, Any]:
        return await self._call("retry_recovery", connection_id)

    async def disconnect(self, pending_cleanup_only: bool = False) -> dict[str, Any]:
        return await self._call("disconnect", pending_cleanup_only)

    async def rename_connection(self, connection_id: str, display_name: str) -> dict[str, Any]:
        return await self._call("rename_connection", connection_id, display_name)

    async def delete_connection(self, connection_id: str) -> dict[str, Any]:
        return await self._call("delete_connection", connection_id)

    async def save_credentials(
        self, connection_id: str, username: str = "", password: str = "", passphrase: str = ""
    ) -> dict[str, Any]:
        return await self._call("save_credentials", connection_id, username, password, passphrase)

    async def update_settings(
        self, auto_connect: bool, kill_switch: bool, language: str, warning_seen: bool, notifications: str | None = None
    ) -> dict[str, Any]:
        return await self._call("update_settings", auto_connect, kill_switch, language, warning_seen, notifications)

    async def set_update_prereleases(self, enabled: bool) -> dict[str, Any]:
        return await self._call("set_update_prereleases", enabled)

    async def check_update(self) -> dict[str, Any]:
        return await self._call("check_update")

    async def get_update_status(self) -> dict[str, Any]:
        return await self._call("get_update_status")

    async def download_update(self, version: str, sha256: str) -> dict[str, Any]:
        return await self._call("download_update", version, sha256)

    async def cancel_update(self) -> dict[str, Any]:
        return await self._call("cancel_update")

    async def prepare_update(
        self, version: str, sha256: str, disconnect_id: str = "", started_at: str = ""
    ) -> dict[str, Any]:
        return await self._call("prepare_update", version, sha256, disconnect_id, started_at)

    async def get_diagnostics(self, connection_id: str) -> dict[str, Any]:
        return await self._call("get_diagnostics", connection_id)

    async def check_external_ip(self) -> dict[str, Any]:
        return await self._call("check_external_ip")

    async def export_diagnostics(self, connection_id: str, decky_version: str = "") -> dict[str, Any]:
        detected_version = decky_version or str(getattr(decky, "DECKY_VERSION", ""))
        return await self._call("export_diagnostics", connection_id, detected_version)
