"""Exercise update RPCs with disposable profiles, an in-memory GitHub and no host VPN."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from test_updates import VERSION, Response, installer, release
from vdeck import __version__, updates
from vdeck.errors import VDeckError
from vdeck.models import Protocol, RuntimeState
from vdeck.service import VDeckService

PROJECT = Path(__file__).resolve().parents[1]


class UpdateServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="V-Deck service ")
        self.root = Path(self.temp.name)
        self.service = self.new_service()
        self.store = self.service.store
        self.data = installer()
        self.sha256 = hashlib.sha256(self.data).hexdigest()
        self.expected = (VERSION, self.sha256)
        self.target = self.store.runtime / "updates" / f"vdeck-update-{self.sha256}.zip"
        self.marker = self.store.runtime / "pending-update.json"
        self.opener = Mock()
        for replacement in (
            patch.object(updates, "host_tls_context"),
            patch.object(updates, "verify_signature"),
            patch("urllib.request.build_opener", return_value=self.opener),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)
        self.backend = self.service.registry.get("wireguard")
        self.backend.stop = AsyncMock()
        self.service.firewall.disable = AsyncMock()

    def new_service(self):
        return VDeckService(self.root / "settings", PROJECT, self.root / "legacy", self.root / "runtime")

    async def asyncTearDown(self):
        await self.service.shutdown()
        for handler in list(self.service.logger.handlers):
            handler.close()
            self.service.logger.removeHandler(handler)
        self.temp.cleanup()

    def connect(self):
        self.profile = self.store.import_connection(
            Protocol.WIREGUARD, PROJECT / "tests/fixtures/wireguard.conf", "Home"
        )
        state = self.store.load_state()
        state.desired_state = "ON"
        state.active_connection_id = self.profile.id
        state.last_active_connection_id = self.profile.id
        self.store.save_state(state)
        self.session = (self.profile.id, "2026-01-01T00:00:00+00:00")
        self.store.save_runtime(
            RuntimeState(
                state="CONNECTED", connection_id=self.profile.id, started_at=self.session[1], established_once=True
            )
        )

    def github(self, *, prerelease=False, asset=None):
        metadata = json.dumps([release(data=self.data, prerelease=prerelease)]).encode()
        self.opener.open.side_effect = [
            Response(metadata),
            Response(metadata),
            asset or Response(self.data),
            Response(bytes(updates.SIGNATURE_SIZE)),
        ]

    async def download(self, *, prerelease=False):
        self.github(prerelease=prerelease)
        choice = await self.service.check_update()
        self.assertEqual((choice["version"], choice["sha256"]), self.expected)
        self.assertEqual(choice["prerelease"], prerelease)
        result = await self.service.download_update(*self.expected)
        self.assertTrue(result["success"], result)
        self.assertNotIn("uri", result)
        self.assertEqual(self.target.read_bytes(), self.data)
        self.assertFalse(self.marker.exists())
        self.opener.open.reset_mock()
        self.opener.open.side_effect = AssertionError("Unexpected HTTP request during offline install")

    async def test_legacy_settings_opt_in_without_polling_or_mutating_vpn_state(self):
        state = {"language": "ru", "auto_connect": True, "kill_switch": True, "kill_switch_warning_seen": True}
        self.store.state_path.write_text(json.dumps(state))
        snapshot = await self.service.get_snapshot()
        self.assertEqual(snapshot["version"], __version__)
        self.assertFalse(snapshot["settings"]["update_prereleases"])
        self.assertFalse((await self.service.set_update_prereleases("false"))["success"])
        self.assertTrue((await self.service.set_update_prereleases(True))["success"])
        self.assertTrue((await self.service.update_settings(True, True, "ru", True, "errors"))["success"])
        saved = self.store.load_state().to_dict()
        self.assertTrue(saved["update_prereleases"])
        for key, val in state.items():
            self.assertEqual(saved[key], val)
        self.assertNotIn("version", await self.service.get_update_status())
        self.opener.open.assert_not_called()

    async def test_download_over_vpn_then_explicit_offline_handoff_and_retry(self):
        self.connect()
        events = []
        self.service.on_event = lambda kind, data: events.append((kind, data))
        await self.download()
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")
        self.assertEqual(
            events[-1], ("update_progress", {"received": len(self.data), "size": len(self.data), "sha256": self.sha256})
        )
        status = await self.service.get_update_status()
        self.assertFalse(status["downloading"])
        self.assertEqual(status["received"], len(self.data))
        self.assertNotIn("uri", status)
        self.assertEqual((await self.service.prepare_update(*self.expected))["code"], "UPDATE_VPN_ACTIVE")
        self.backend.stop.assert_not_awaited()

        prepared = await self.service.prepare_update(*self.expected, *self.session)
        self.assertEqual(prepared["uri"], f"file://{self.target}")
        self.assertEqual((prepared["version"], prepared["sha256"]), self.expected)
        self.assertEqual(self.store.load_runtime().state, "DISCONNECTED")
        self.assertEqual(self.store.load_state().desired_state, "OFF")
        self.assertEqual(self.store.get(self.profile.id), self.profile)
        self.assertEqual(events[-1][0], "vpn_event")
        self.assertEqual(events[-1][1]["kind"], "disconnected")
        self.assertNotIn("connection_id", events[-1][1])
        self.assertEqual(await self.service.prepare_update(*self.expected), prepared)
        self.backend.stop.assert_awaited_once()
        self.opener.open.assert_not_called()

    async def test_channel_change_clears_selection_and_rejects_unchecked_downloads(self):
        self.github(prerelease=True)
        self.assertNotIn("version", await self.service.check_update())
        self.assertEqual((await self.service.download_update(*self.expected))["code"], "UPDATE_CHANGED")
        await self.service.set_update_prereleases(True)
        await self.download(prerelease=True)
        await self.service.set_update_prereleases(False)
        self.assertNotIn("version", await self.service.get_update_status())
        await self.service.set_update_prereleases(True)
        self.assertEqual((await self.service.prepare_update(*self.expected))["code"], "UPDATE_CHANGED")
        self.assertEqual((await self.service.download_update(*self.expected))["code"], "UPDATE_CHANGED")
        self.assertFalse(self.marker.exists())
        self.opener.open.assert_not_called()

    async def test_cancel_partial_download_releases_update_lock_without_blocking_vpn(self):
        self.connect()
        progress = asyncio.Event()
        release_read = threading.Event()
        finished = threading.Event()
        worker = updates._fetch
        asset = Response(self.data)

        def wait_for_cancel(size):
            if not asset.tell():
                return Response.read(asset, 100)
            release_read.wait(5)
            return Response.read(asset, size)

        def tracked_worker(*args):
            try:
                return worker(*args)
            finally:
                finished.set()

        asset.read = wait_for_cancel
        self.service.on_event = lambda kind, data: progress.set() if kind == "update_progress" else None
        self.github(asset=asset)
        await self.service.check_update()
        with patch.object(updates, "_fetch", tracked_worker):
            task = asyncio.create_task(self.service.download_update(*self.expected))
            try:
                await asyncio.wait_for(progress.wait(), 2)
                status = await self.service.get_update_status()
                self.assertTrue(status["downloading"])
                self.assertEqual(status["received"], 100)
                self.assertFalse(self.service.manager.lock.locked())
                self.assertEqual((await self.service.check_update())["code"], "UPDATE_BUSY")
                self.assertEqual((await self.service.download_update(*self.expected))["code"], "UPDATE_BUSY")
                self.assertEqual((await self.service.prepare_update(*self.expected))["code"], "UPDATE_BUSY")
                self.assertEqual((await self.service.set_update_prereleases(True))["code"], "UPDATE_BUSY")
                await self.service.cancel_update()
                self.assertEqual((await asyncio.wait_for(task, 2))["code"], "UPDATE_CANCELLED")
            finally:
                # A blocking read already in progress exits after its OS timeout.
                release_read.set()
                self.assertTrue(await asyncio.to_thread(finished.wait, 2))
        self.assertEqual(list(self.target.parent.iterdir()), [])
        self.assertNotIn("version", await self.service.get_update_status())
        self.assertFalse(self.store.load_state().update_prereleases)
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")
        self.backend.stop.assert_not_awaited()
        await self.download()

    async def test_tamper_or_low_space_never_disconnects_active_vpn(self):
        self.connect()
        await self.download()
        with patch("vdeck.updates.shutil.disk_usage", return_value=Mock(free=0)):
            failed = await self.service.prepare_update(*self.expected, *self.session)
            self.assertEqual(failed["code"], "UPDATE_STORAGE")
            self.assertEqual(failed["storage_area"], "decky_plugin")
            self.assertEqual((failed["needed_mib"], failed["free_mib"]), (17, 0))
        self.target.write_bytes(b"x" * len(self.data))
        failed = await self.service.prepare_update(*self.expected, *self.session)
        self.assertEqual(failed["code"], "UPDATE_INVALID")
        self.assertNotIn("version", await self.service.get_update_status())
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")
        self.backend.stop.assert_not_awaited()
        self.opener.open.assert_not_called()
        self.assertFalse(self.marker.exists())
        # A fresh download replaces the corrupt cached file without touching VPN.
        await self.download()
        self.backend.stop.assert_not_awaited()

    async def test_managed_low_space_response_identifies_service_storage(self):
        self.service.managed = True
        item = release(data=self.data)
        for asset in item["assets"]:
            asset["name"] = asset["name"].replace(".zip", "-Setup.run")
        metadata = json.dumps([item]).encode()
        self.opener.open.side_effect = [Response(metadata), Response(metadata)]
        self.assertTrue((await self.service.check_update())["success"])
        with patch("vdeck.updates.shutil.disk_usage", return_value=Mock(free=2 * updates.MIB)):
            result = await self.service.download_update(*self.expected)
        self.assertEqual(result["code"], "UPDATE_STORAGE")
        self.assertEqual(result["storage_area"], "managed")
        self.assertEqual((result["needed_mib"], result["free_mib"]), (17, 2))
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertEqual(self.opener.open.call_count, 2)

    async def test_cached_read_failure_never_disconnects_vpn_or_discloses_host_paths(self):
        self.connect()
        await self.download()
        with patch.object(updates, "_verify_archive", side_effect=OSError(errno.EIO, "I/O", str(self.target))):
            failed = await self.service.prepare_update(*self.expected, *self.session)
        self.assertEqual(failed["code"], "UPDATE_IO")
        self.assertEqual(failed["storage_area"], "decky_cache")
        self.assertNotIn(str(self.root), json.dumps(failed))
        self.backend.stop.assert_not_awaited()
        self.opener.open.assert_not_called()
        self.assertTrue(self.target.exists())
        self.target.parent.chmod(0o750)
        failed = await self.service.prepare_update(*self.expected, *self.session)
        self.assertEqual(failed["code"], "UPDATE_PERMISSIONS")
        self.assertEqual(failed["storage_area"], "decky_cache")
        self.backend.stop.assert_not_awaited()

    async def test_pending_marker_write_error_has_its_own_storage_area(self):
        await self.download()
        with patch.object(updates, "atomic_write_json", side_effect=OSError(errno.EROFS, "private detail")):
            result = await self.service.prepare_update(*self.expected)
        self.assertEqual(result["code"], "UPDATE_PERMISSIONS")
        self.assertEqual(result["storage_area"], "decky_cache")
        self.assertNotIn("private detail", json.dumps(result))
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.target.exists())
        self.backend.stop.assert_not_awaited()

    async def test_stale_session_or_network_change_while_verifying_cannot_stop_vpn(self):
        self.connect()
        await self.download()
        runtime = self.store.load_runtime()
        for session in ((self.profile.id, ""), ("old-id", self.session[1]), (self.profile.id, "old-start")):
            result = await self.service.prepare_update(*self.expected, *session)
            self.assertEqual(result["code"], "UPDATE_SESSION_CHANGED")
        verify = self.service.updater.verify

        async def changed(*args):
            path = await verify(*args)
            self.service.manager.network_revision += 1
            return path

        with patch.object(self.service.updater, "verify", changed):
            result = await self.service.prepare_update(*self.expected, *self.session)
            self.assertEqual(result["code"], "UPDATE_SESSION_CHANGED")
        self.assertEqual(self.store.load_runtime(), runtime)
        self.backend.stop.assert_not_awaited()
        self.opener.open.assert_not_called()
        self.assertFalse(self.marker.exists())

    async def test_disconnect_failure_keeps_cleanup_journal_and_blocks_installer(self):
        self.connect()
        await self.download()
        self.backend.stop.side_effect = VDeckError("DNS_RESTORE_FAILED", "Synthetic DNS failure")
        result = await self.service.prepare_update(*self.expected, *self.session)
        self.assertEqual(result["code"], "UPDATE_DISCONNECT_FAILED")
        self.assertEqual(self.store.load_runtime().error_code, "CLEANUP_PENDING")
        self.assertFalse(self.marker.exists())
        self.opener.open.assert_not_called()

    async def test_never_apply_while_vpn_is_busy_or_cleanup_pending(self):
        await self.download()
        for runtime in (
            RuntimeState(state="RECOVERING"),
            RuntimeState(state="ERROR", error_code="CLEANUP_PENDING"),
            RuntimeState(state="DISCONNECTING"),
            RuntimeState(firewall_active=True),
            RuntimeState(ipv6_guard=True),
            RuntimeState(owned_routes=[{"route": "test"}]),
            RuntimeState(process={"pid": 1}),
        ):
            self.store.save_runtime(runtime)
            result = await self.service.prepare_update(*self.expected)
            self.assertEqual(result["code"], "UPDATE_VPN_ACTIVE")
            self.assertEqual(self.store.load_runtime(), runtime)
        self.store.save_runtime(RuntimeState())
        self.service.dns._save({"owner": "unreleased"})
        self.assertEqual((await self.service.prepare_update(*self.expected))["code"], "UPDATE_VPN_ACTIVE")
        self.backend.stop.assert_not_awaited()
        self.opener.open.assert_not_called()
        self.assertFalse(self.marker.exists())

    async def test_damaged_restart_marker_does_not_break_startup_or_claim_success(self):
        self.marker.write_bytes(b"\xff")
        self.assertIsNone(updates.previous_version(self.store.runtime))

    async def test_event_payload_contains_no_profile_details(self):
        notify = Mock()
        self.service.on_event = notify
        self.store.event("synthetic-profile", "exhausted", "RECOVERY_EXHAUSTED")
        name, payload = notify.call_args.args
        self.assertEqual(name, "vpn_event")
        self.assertEqual(set(payload), {"id", "kind", "notifications", "language"})
        self.assertEqual(payload["id"], self.store.history()[-1]["id"])
        self.assertEqual(payload["kind"], "exhausted")

    async def test_only_restart_into_target_acknowledges_install_once(self):
        for running in (__version__, VERSION):
            await self.download()
            prepared = await self.service.prepare_update(*self.expected)
            self.assertTrue(prepared["success"])
            self.assertNotIn("updated_from", await self.service.get_update_status())
            self.assertTrue(self.marker.exists())
            restarted = self.new_service()
            with (
                patch.object(updates, "__version__", running),
                patch("vdeck.service.__version__", running),
                patch.object(restarted.binaries, "prepare"),
                patch.object(restarted.manager, "initialize", AsyncMock()),
                patch.object(restarted.monitor, "start"),
            ):
                await restarted.initialize()
                expected = __version__ if running == VERSION else None
                self.assertEqual((await restarted.get_snapshot()).get("updated_from"), expected)
                self.assertEqual((await restarted.get_update_status()).get("updated_from"), expected)
                self.assertIsNone(updates.previous_version(self.store.runtime))
                self.assertFalse(self.marker.exists())
                self.assertFalse(self.target.exists())
                await restarted.shutdown()
            self.opener.open.assert_not_called()
