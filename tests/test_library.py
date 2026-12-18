"""Gamepad flows, stale snapshots and native SDL/Cairo smoke tests."""

from __future__ import annotations

import asyncio
import os
import struct
import tempfile
import time
import unittest
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from vdeck.library import AXIS, BUTTON, CLICK, KEY, QUIT, WINDOW, CoreSession, Window
from vdeck.library_model import Data, Library, Request, age, poll_interval, premium_date
from vdeck.library_view import Canvas, amount

SNAPSHOT = Request("get_snapshot")
UPDATE_STATUS = Request("get_update_status")
RELEASE = {"success": True, "version": "0.5.1", "sha256": "a" * 64, "size": 1048576, "prerelease": False}
TARGET = ("0.5.1", "a" * 64)


def snapshot(state: str = "DISCONNECTED", **fields: object) -> Data:
    return {
        "success": True,
        "resolved_language": "ru",
        "runtime": {"state": state, "connection_id": None if state == "DISCONNECTED" else "one", **fields},
        "settings": {
            "language": "ru",
            "kill_switch": False,
            "kill_switch_warning_seen": False,
            "auto_connect": False,
            "desired_state": "OFF" if state == "DISCONNECTED" else "ON",
        },
        "connections": [
            {"id": "one", "display_name": "Дом", "protocol": "wireguard"},
            {"id": "two", "display_name": "Дача", "protocol": "amneziawg"},
        ],
    }


class LibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = Library()
        self.app.apply(SNAPSHOT, snapshot())

    def press(self, *keys: str) -> None:
        for key in keys:
            self.app.input(key)

    def test_connect_disconnect_and_exit_do_not_share_an_action(self) -> None:
        app = self.app
        self.press("accept", "accept")
        self.assertEqual(app.busy, Request("connect", ("one",)))
        app.apply(Request("connect", ("one",)), {"success": True})
        app.apply(SNAPSHOT, snapshot("CONNECTED"))
        self.assertEqual(app.selected.value, "Отключить")
        self.press("accept")
        self.assertEqual(app.busy, Request("disconnect"))
        app.apply(Request("disconnect"), {"success": True})
        self.press("back")
        self.assertTrue(app.closing)
        self.assertIsNone(app.busy)

    def test_active_profile_selection_and_disappearing_service(self) -> None:
        app = self.app
        self.press("down")
        app.apply(SNAPSHOT, snapshot("CONNECTED"))
        self.assertEqual(app.selected.key, "profile:two")
        self.press("accept")
        self.assertEqual(app.page, "switch")
        self.assertIsNone(app.busy)
        app.apply(SNAPSHOT, snapshot("CONNECTED", connection_id="two"))
        self.assertEqual(app.page, "home")
        app.apply(SNAPSHOT, {"success": False, "code": "CORE_UNAVAILABLE"})
        self.assertEqual(app.state, "UNKNOWN")
        self.assertFalse(app.profiles)
        self.press("accept")
        self.assertEqual(app.busy, SNAPSHOT)
        app.apply(SNAPSHOT, snapshot("CONNECTED", connection_id="two"))
        self.assertEqual(app.selected.key, "profile:two")

    def test_switch_requires_confirmation(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, snapshot("CONNECTED"))
        self.press("down", "accept", "accept")
        self.assertIsNone(app.busy)
        self.press("accept", "down", "accept")
        self.assertEqual(app.busy, Request("connect", ("two",)))

    def test_recovery_retry_and_manual_disconnect(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, snapshot("ERROR", error_code="RECOVERY_EXHAUSTED"))
        self.press("accept")
        self.assertEqual(app.busy, Request("retry_recovery", ("one",)))
        app.apply(Request("retry_recovery", ("one",)), {"success": False, "code": "RECOVERY_EXHAUSTED"})
        self.assertIn("Wi-Fi", app.notice)
        self.press("up", "accept")
        self.assertEqual(app.busy, Request("disconnect"))

    def test_reset_cleanup_only(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, snapshot("ERROR", can_reset_error=True))
        self.press("up", "accept")
        self.assertEqual(app.busy, Request("disconnect", (True,)))

    def test_confirm_kill_and_restore_selection(self) -> None:
        self.press("down", "settings", "down", "accept")
        self.assertEqual(self.app.page, "kill")
        self.press("back")
        self.assertIsNone(self.app.busy)
        self.assertEqual(self.app.selected.key, "kill_switch")
        self.press("accept", "down", "accept")
        update = Request("update_settings", (False, True, "ru", True, "errors"))
        self.assertEqual(self.app.busy, update)
        self.app.apply(update, {"success": True, "settings": {"kill_switch": True}, "resolved_language": "ru"})
        self.assertEqual(self.app.selected.value, "Вкл.")
        self.press("back")
        self.assertEqual(self.app.selected.key, "profile:two")

    def test_premium_location_needs_explicit_choice(self) -> None:
        app = self.app
        self.press("down", "down", "down", "accept")
        self.assertEqual(app.busy, Request("premium_subscriptions"))
        sub = {"id": "sub", "locations": [{"code": "de", "name": "Germany"}]}
        app.apply(Request("premium_subscriptions"), {"success": True, "subscriptions": [sub]})
        self.press("accept", "accept")
        self.assertIsNone(app.busy)
        self.assertEqual(app.page, "country")
        self.press("back", "accept", "down", "accept")
        self.assertEqual(app.busy, Request("premium_select", ("sub", "de")))
        app.apply(Request("premium_select", ("sub", "de")), {"success": True, "connection": {"id": "three"}})
        updated = snapshot()
        updated["connections"].append({"id": "three", "display_name": "Premium", "protocol": "amneziawg"})
        app.apply(SNAPSHOT, updated)
        self.assertEqual(app.selected.key, "profile:three")

    def test_file_picker_and_credential_privacy(self) -> None:
        app = self.app
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, "home", return_value=Path(temp)):
            downloads = Path(temp) / "Downloads"
            downloads.mkdir()
            path = downloads / "profile.ovpn"
            path.touch()
            (downloads / "backup.doc").touch()
            (downloads / "other.ovpn").symlink_to(path)
            self.press("down", "down", "accept", "accept")
            self.assertEqual(app.files, [path])
            self.press("accept")
            validate = Request("validate_import", ("auto", str(path)))
            self.assertEqual(app.busy, validate)
            app.apply(
                validate,
                {"success": True, "display_name": "VPN", "protocol": "openvpn", "requires_username_password": True},
            )
            self.press("accept")
            app.input("text", "username")
            self.press("accept", "down", "accept")
            app.input("text", "private")
            self.assertNotIn("private", str(app.rows()))
            self.press("accept", "down", "accept")
            self.assertEqual(
                app.busy, Request("import_connection", ("openvpn", str(path), "VPN", "username", "private", ""))
            )
            self.assertNotIn("private", repr(app.busy))
            assert app.busy
            app.apply(app.busy, {"success": True, "connection": {"id": "three"}})
            self.assertFalse(app.credentials)

    def test_premium_key_import_asks_before_using_network(self) -> None:
        self.app.path = "my-key.vpn"
        self.app.apply(Request("validate_import"), {"success": False, "code": "PREMIUM_IMPORT_REQUIRED"})
        self.assertEqual(self.app.page, "import")
        self.assertIsNone(self.app.busy)
        self.press("down", "accept")
        self.assertEqual(self.app.busy, Request("premium_import", ("my-key.vpn",)))
        self.app.apply(
            Request("premium_import", ("my-key.vpn",)), {"success": True, "subscription": {"id": "p", "locations": []}}
        )
        self.assertEqual(self.app.page, "account")
        self.press("down", "accept")
        self.assertEqual(self.app.busy, Request("premium_devices", ("p",)))

    def premium_account(self, **fields: object) -> Data:
        app = self.app
        app.select("premium")
        self.press("accept")
        self.assertEqual(app.busy, Request("premium_subscriptions"))
        sub = {"id": "sub", "locations": [{"code": "de", "name": "Germany"}], **fields}
        app.apply(Request("premium_subscriptions"), {"success": True, "subscriptions": [sub]})
        self.assertEqual(app.page, "account")
        self.assertIsNone(app.busy)
        return sub

    def premium_devices(self, sub: Data) -> None:
        self.assertEqual(self.app.busy, Request("premium_devices", ("sub",)))
        devices = [
            {"token": "a" * 32, "current": True, "can_revoke": True, "os_version": "SteamOS"},
            {
                "token": "b" * 32,
                "current": False,
                "can_revoke": True,
                "os_version": "Android",
                "label": "B351AC",
                "country": "de",
                "last_downloaded": "2026-11-22",
            },
            {"token": "c" * 32, "current": False, "can_revoke": False},
        ]
        self.app.apply(Request("premium_devices", ("sub",)), {"success": True, "subscription": sub, "devices": devices})

    def test_premium_account_without_profile_refreshes_on_demand(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, dict(snapshot(), connections=[]))
        sub = self.premium_account(locations=[], expires_at="2027-02-04")
        canvas = Mock()
        Canvas._subscription(canvas, app)
        self.assertIn("Нет данных", [call.args[2] for call in canvas.label.call_args_list])
        self.assertNotIn("04.02.2027", str(canvas.label.call_args_list))
        self.press("down", "down", "accept")
        refresh = Request("premium_locations", ("sub",))
        self.assertEqual(app.busy, refresh)
        sub.update(
            subscription_status="active",
            subscription_end_date="2028-09-15",
            active_device_count=7,
            max_device_count=7,
            account_checked_at="2026-11-27T18:30:00Z",
        )
        app.apply(refresh, {"success": True, "subscription": sub})
        self.assertIsNone(app.busy)
        canvas.reset_mock()
        Canvas._subscription(canvas, app)
        labels = [call.args[2] for call in canvas.label.call_args_list]
        for text in ("Активна", "15.09.2028", "7 из 7"):
            self.assertIn(text, labels)
        self.assertEqual(premium_date(None), "—")
        self.assertEqual(premium_date("invalid"), "—")
        self.assertEqual(
            premium_date("2028-09-15T23:59:00Z", with_time=True),
            premium_date("2028-09-16T02:59:00+03:00", with_time=True),
        )
        self.press("accept")
        app.apply(refresh, {"success": False, "code": "PREMIUM_UNAVAILABLE"})
        self.assertTrue(app.subscription["account_stale"])
        self.assertIsNone(app.busy)

    def test_premium_unlink_only_explicit_device_while_connected(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, snapshot("CONNECTED"))
        sub = self.premium_account()
        self.press("down", "accept")
        self.premium_devices(sub)
        self.press("down", "accept")
        self.assertEqual(app.page, "devices")
        self.assertEqual(app.selected.value, "Этот Deck")
        self.press("down", "down", "accept")
        self.assertEqual(app.page, "devices")
        self.assertIsNone(app.busy)
        self.press("up")
        self.assertIn("B351AC", app.selected.description)
        self.assertNotIn("b" * 32, repr(app.rows()))
        self.press("accept")
        self.assertEqual((app.page, app.selected.key), ("unlink", "back"))
        self.assertNotIn("b" * 32, repr(app.rows()))
        self.press("accept")
        self.assertEqual((app.page, app.selected.key), ("devices", "device:1"))
        self.assertIsNone(app.unlink_target)
        self.assertIsNone(app.busy)
        self.press("accept", "down", "accept")
        unlink = Request("premium_revoke_device", ("sub", "b" * 32))
        self.assertEqual(app.busy, unlink)
        self.assertNotIn("b" * 32, repr(app.busy))
        self.assertIsNone(app.devices)
        self.assertIsNone(app.unlink_target)
        app.apply(unlink, {"success": False, "code": "PREMIUM_REQUEST_UNCERTAIN"})
        self.assertIn("неизвестен", app.notice)
        self.assertIsNone(app.busy)
        self.assertEqual([row.key for row in app.rows()], ["refresh_devices"])
        self.press("accept")
        self.assertEqual(app.busy, Request("premium_devices", ("sub",)))

    def test_premium_device_limit_then_explicit_country_retry(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, dict(snapshot(), connections=[]))
        sub = self.premium_account()
        self.press("accept", "accept", "down", "accept")
        choose = Request("premium_select", ("sub", "de"))
        self.assertEqual(app.busy, choose)
        app.apply(choose, {"success": False, "code": "PREMIUM_DEVICE_LIMIT"})
        self.assertEqual(app.selected.key, "devices")
        self.press("accept")
        self.premium_devices(sub)
        self.press("down", "down", "accept", "down", "accept")
        unlink = Request("premium_revoke_device", ("sub", "b" * 32))
        self.assertEqual(app.busy, unlink)
        app.apply(unlink, {"success": True, "subscription": dict(sub, active_device_count=0), "devices": []})
        self.assertEqual(app.subscription["active_device_count"], 0)
        self.assertEqual((app.page, app.selected.key), ("country", "back"))
        self.assertIsNone(app.busy)
        self.press("down", "accept")
        self.assertEqual(app.busy, choose)

    def test_premium_device_confirmation_invalidated_by_wake_or_changed_list(self) -> None:
        app = self.app
        sub = self.premium_account()
        self.press("down", "accept")
        self.premium_devices(sub)
        self.press("down", "down", "accept", "down")
        app.discard_confirmation()
        self.assertEqual((app.page, app.selected.key), ("devices", "refresh_devices"))
        self.assertIsNone(app.unlink_target)
        self.assertIsNone(app.devices)
        self.press("accept")
        self.premium_devices(sub)
        self.press("down", "down", "accept", "down")
        app.devices = []
        self.press("accept")
        self.assertIsNone(app.busy)
        self.assertEqual((app.page, app.selected.key), ("devices", "refresh_devices"))
        self.press("back")
        self.assertEqual((app.page, app.selected.key), ("account", "devices"))

    def test_premium_multiple_accounts_and_expired_status(self) -> None:
        app = self.app
        first = {"id": "first", "country": "de"}
        second = {
            "id": "other",
            "locations": None,
            "subscription_status": "active",
            "subscription_end_date": "2030-01-01",
        }
        app.language = "en"
        app.apply(Request("premium_subscriptions"), {"success": True, "subscriptions": [first, second]})
        self.assertEqual(app.page, "premium")
        self.press("down", "accept", "down", "down", "accept")
        refresh = Request("premium_locations", ("other",))
        self.assertEqual(app.busy, refresh)
        app.apply(refresh, {"success": False, "code": "PREMIUM_SUBSCRIPTION_EXPIRED"})
        self.assertIn("expired", app.notice)
        canvas = Mock()
        Canvas._subscription(canvas, app)
        self.assertIn("Expired", [call.args[2] for call in canvas.label.call_args_list])
        self.assertNotIn("01.01.2030", str(canvas.label.call_args_list))
        self.press("back")
        self.assertEqual((app.page, app.selected.key), ("premium", "sub:other"))
        self.press("up", "accept", "down", "accept")
        self.assertEqual(app.busy, Request("premium_devices", ("first",)))
        app.apply(Request("premium_devices", ("first",)), {"success": False, "code": "PREMIUM_DEVICES_UNAVAILABLE"})
        self.assertEqual(app.selected.title, "Refresh devices")
        self.assertIn("unavailable", app.notice)

    def updates(self, **status: object) -> None:
        self.press("settings", "next", "accept")
        self.assertEqual(self.app.page, "updates")
        self.assertEqual(self.app.busy, UPDATE_STATUS)
        self.app.apply(UPDATE_STATUS, {"success": True, **status})
        self.assertIsNone(self.app.busy)

    def test_updates_are_on_demand(self) -> None:
        app = self.app
        self.updates(updated_from="0.4.0")
        self.assertIn("0.4.0", app.selected.description)
        self.press("accept")
        self.assertEqual(app.busy, Request("check_update"))
        app.apply(Request("check_update"), RELEASE)
        self.assertIn("0.5.1", app.selected.description)
        self.assertIsNone(app.busy)
        self.press("accept")
        download = Request("download_update", TARGET)
        self.assertEqual(app.busy, download)
        self.assertTrue(app.update_progress(dict(RELEASE, received=524288)))
        for bad in (
            {"received": 0},
            {"received": -1},
            {"received": 1.1},
            {"received": 1048577},
            {"received": 900000, "sha256": "wrong"},
            {"received": 900000, "size": 1000000},
        ):
            self.assertFalse(app.update_progress({**RELEASE, **bad}))
        self.assertEqual(app.selected.value, "50%")
        app.apply(download, RELEASE)
        self.assertEqual(app.selected.key, "install")
        self.press("accept")
        self.assertEqual(app.selected.key, "back")
        self.press("down", "accept")
        prepare = Request("prepare_update", (*TARGET, "", ""))
        self.assertEqual(app.busy, prepare)
        app.apply(prepare, {"success": True, "installing": True, "version": "0.5.1"})
        self.assertEqual(app.update_step, "installing")
        app.apply(SNAPSHOT, {"success": False})
        self.assertEqual(app.page, "updates")
        self.assertEqual(app.selected.key, "close")
        app.apply(SNAPSHOT, dict(snapshot(), version="0.5.1"))
        self.assertEqual(app.update_step, "reopen")
        self.press("back")
        self.assertTrue(app.closing)

    def test_update_reports_system_space_at_failed_step_and_allows_retry(self) -> None:
        app = self.app
        self.updates()
        self.press("accept")
        app.apply(Request("check_update"), RELEASE)
        self.press("accept")
        self.assertTrue(app.update_progress(dict(RELEASE, received=RELEASE["size"])))
        error = dict(
            success=False,
            code="UPDATE_STORAGE",
            storage_area="managed",
            needed_mib=84,
            free_mib=68,
            message="/private/path",
        )
        app.apply(Request("download_update", TARGET), error)
        self.assertTrue(app.warning)
        self.assertIn("системном разделе /var", app.notice)
        self.assertIn("Игры хранятся отдельно", app.notice)
        self.assertIn("Нужно 84 МиБ, свободно 68 МиБ.", app.notice)
        self.assertNotIn("/private/path", app.notice)
        self.assertEqual(app.selected.key, "download_update")
        self.press("accept")
        self.assertFalse(app.notice)
        app.apply(Request("download_update", TARGET), RELEASE)
        self.press("accept", "down", "accept")
        app.language = "en"
        app.apply(Request("prepare_update", (*TARGET, "", "")), {**error, "free_mib": 0})
        self.assertIn("system partition /var", app.notice)
        self.assertIn("Requires 84 MiB, 0 MiB free.", app.notice)
        self.assertEqual(app.update_step, "ready")

    def test_storage_notices_do_not_guess_counts_or_expose_rpc_details(self) -> None:
        app = self.app
        self.updates()
        for free in (True, -1, 3.5, "44", 100, None):
            reply = dict(success=False, code="UPDATE_STORAGE", needed_mib=84, free_mib=free)
            app.apply(Request("check_update"), reply)
            self.assertIn("системном разделе /var", app.notice)
            self.assertNotIn("МиБ", app.notice)
        for code, phrase in (("UPDATE_PERMISSIONS", "права доступа"), ("UPDATE_IO", "чтения или записи")):
            reply = dict(success=False, code=code, message="/private/path", needed_mib=84, free_mib=50)
            app.apply(Request("check_update"), reply)
            self.assertIn(phrase, app.notice)
            self.assertNotIn("/private/path", app.notice)
            self.assertNotIn("МиБ", app.notice)

    def test_install_requires_explicit_consent_for_the_same_vpn_session(self) -> None:
        app = self.app
        app.apply(SNAPSHOT, snapshot("CONNECTED", started_at="first"))
        self.updates(**RELEASE, downloading=False)
        self.press("accept")
        self.assertEqual(app.selected.key, "back")
        self.assertIn("напрямую", Canvas._update_hint(app))
        self.press("down")
        self.assertIn("Отключить VPN", app.selected.title)
        app.apply(SNAPSHOT, snapshot("CONNECTED", started_at="new"))
        self.assertEqual(app.selected.key, "install")
        self.assertIsNone(app.busy)
        self.press("accept", "back")
        self.assertEqual(app.selected.key, "install")
        self.press("accept", "down", "accept")
        prepare = Request("prepare_update", (*TARGET, "one", "new"))
        self.assertEqual(app.busy, prepare)
        app.apply(prepare, {"success": False, "code": "UPDATE_SIGNATURE"})
        self.assertIn("подпись", app.notice)
        self.assertIsNone(app.release)
        self.assertEqual(app.selected.key, "check_update")

    def test_no_update_during_recovery_and_cleanup(self) -> None:
        self.updates(**RELEASE)
        for reply in (
            snapshot("RECOVERING"),
            snapshot("CONNECTED", checking_network=True, started_at="start"),
            snapshot("CONNECTED"),
            snapshot(firewall_active=True),
            snapshot(cleanup_items=["interface"]),
        ):
            self.app.apply(SNAPSHOT, reply)
            self.press("accept")
            self.assertTrue(self.app.warning)
            self.assertIsNone(self.app.busy)
            self.assertIsNone(self.app.confirmed_session)

    def test_update_channel_and_release_validation(self) -> None:
        app = self.app
        self.updates()
        for malformed in (
            dict(RELEASE, prerelease=True),
            dict(RELEASE, version="../foo"),
            dict(RELEASE, size=-1),
            dict(RELEASE, sha256="short"),
        ):
            self.press("accept")
            app.apply(Request("check_update"), malformed)
            self.assertTrue(app.warning)
            self.assertIsNone(app.release)
        self.press("down", "accept")
        toggle = Request("set_update_prereleases", (True,))
        self.assertEqual(app.busy, toggle)
        app.apply(toggle, {"success": True})
        self.press("up", "accept")
        app.apply(Request("check_update"), dict(RELEASE, prerelease=True))
        self.assertEqual(app.selected.key, "download_update")
        app.apply(SNAPSHOT, snapshot())
        self.assertEqual(app.selected.key, "check_update")
        self.press("back")
        self.assertEqual(app.selected.key, "updates")

    def test_update_recovery_from_decky_and_rollback(self) -> None:
        app = self.app
        self.updates(**RELEASE, downloading=True, received=524288)
        self.assertEqual(app.selected.value, "50%")
        app.apply(UPDATE_STATUS, dict(RELEASE, downloading=False))
        self.assertEqual(app.selected.key, "install")
        self.press("accept", "down", "accept")
        app.apply(Request("prepare_update", (*TARGET, "", "")), {"success": False, "code": "CORE_UNAVAILABLE"})
        self.assertEqual(app.update_step, "installing")
        app.apply(UPDATE_STATUS, {"success": False, "code": "CORE_UNAVAILABLE"})
        self.assertEqual(app.update_step, "installing")
        app.apply(UPDATE_STATUS, {"success": True, "failed_version": "0.5.1"})
        self.assertIn("0.5.1", app.selected.description)
        self.assertTrue(app.warning)
        self.assertEqual(app.selected.key, "check_update")

    def test_update_progress_and_cancellation_use_independent_rpc(self) -> None:
        app = self.app
        self.updates()
        self.press("accept")
        app.apply(Request("check_update"), RELEASE)
        self.press("accept")
        cancelled = asyncio.Event()
        calls: list[str] = []
        events: list[Callable[[str, Data], None]] = []

        async def wait(callback: Callable[[str, Data], None]) -> None:
            events.append(callback)
            await asyncio.Event().wait()

        async def invoke(method: str, *args: object) -> Data:
            calls.append(method)
            if method == "download_update":
                events[0]("update_progress", dict(RELEASE, received=524288))
                await cancelled.wait()
                return {"success": False, "code": "UPDATE_CANCELLED"}
            if method == "cancel_update":
                cancelled.set()
            return snapshot() if method == "get_snapshot" else {"success": True}

        session = CoreSession(Mock(listen=AsyncMock(side_effect=wait), call=AsyncMock(side_effect=invoke)))
        self.addCleanup(session.close)
        deadline = time.monotonic() + 3
        while (app.progress != 50 or app.refreshing) and time.monotonic() < deadline:
            session.tick(app, True)
            time.sleep(0.005)
        self.assertEqual(app.progress, 50)
        self.assertIsNone(app.busy)
        self.press("down", "accept")
        self.assertEqual(app.busy, Request("cancel_update"))
        while (session.download or app.busy) and time.monotonic() < deadline:
            session.tick(app, True)
            time.sleep(0.005)
        self.assertTrue(cancelled.is_set())
        self.assertIsNone(session.download)
        self.assertNotIn("prepare_update", calls)
        self.assertEqual(calls.count("download_update"), 1)
        self.assertIn("get_update_status", calls)
        self.assertNotEqual(app.update_step, "downloading")

    def test_metrics_and_hidden_polling(self) -> None:
        self.assertEqual(amount(3072, self.app), "3.0 КБ")
        self.assertIsNone(age("stale"))
        self.assertEqual(poll_interval(False, self.app), float("inf"))

    def test_threaded_controller_stops_polling_when_hidden(self) -> None:
        calls = []

        async def wait(callback: object) -> None:
            await asyncio.Event().wait()

        async def invoke(method: str, *args: object) -> Data:
            calls.append(method)
            return snapshot("CONNECTED") if method == "get_snapshot" else {"success": True}

        client = Mock(listen=AsyncMock(side_effect=wait), call=AsyncMock(side_effect=invoke))
        session = CoreSession(client)
        try:
            session.changed.set()
            self.assertFalse(session.tick(self.app, False))
            self.assertIsNone(session.pending)
            self.press("accept")
            session.tick(self.app, True)
            deadline = time.monotonic() + 2
            while self.app.busy and time.monotonic() < deadline:
                time.sleep(0.005)
                session.tick(self.app, True)
            self.assertEqual(calls, ["connect", "get_snapshot"])
            self.assertEqual(self.app.state, "CONNECTED")
        finally:
            session.close()
        self.assertFalse(session.thread.is_alive())

    def test_resuming_hides_stale_status_until_a_fresh_response(self) -> None:
        async def wait(*args: object) -> None:
            await asyncio.Event().wait()

        self.app.apply(SNAPSHOT, snapshot("CONNECTED"))
        session = CoreSession(Mock(listen=AsyncMock(side_effect=wait), call=AsyncMock(side_effect=wait)))
        try:
            session.last_visible = time.time() - 120
            session.tick(self.app, True)
            self.assertEqual(self.app.state, "CHECKING")
            self.press("accept")
            self.assertIsNone(self.app.busy)
            assert session.pending
            stale = session.pending[1]
            session.tick(self.app, False)
            session.tick(self.app, True)
            self.assertTrue(stale.cancelled())
            self.assertEqual(self.app.state, "CHECKING")
        finally:
            session.close()
        self.app.apply(SNAPSHOT, snapshot())
        self.assertEqual(self.app.state, "DISCONNECTED")

    def test_diagnostics_back_restores_profile(self) -> None:
        self.press("down", "diagnostics")
        request = Request("get_diagnostics", ("two",))
        self.assertEqual(self.app.busy, request)
        self.app.apply(request, {"success": True, "diagnostics": {"checks": {"dns": {"status": "OK"}}}})
        self.assertEqual(self.app.rows()[1].value, "OK")
        self.press("back")
        self.assertEqual(self.app.selected.key, "profile:two")

    def test_native_dummy_video_and_input(self) -> None:
        with (
            patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy", "SDL_RENDER_DRIVER": "software"}),
            ExitStack() as stack,
        ):
            try:
                win = Window(stack)
            except OSError as exc:
                self.skipTest(f"Native libraries absent: {exc}")
            app = self.app

            def event(kind: int, button: int = 0, scan: int = 0, axis: int = 0) -> None:
                raw = bytearray(64)
                struct.pack_into("=I", raw, 0, kind)
                raw[12] = button
                struct.pack_into("=i", raw, 16, axis or scan)
                win.handle(bytes(raw), app)

            for state in ("CONNECTED", "DISCONNECTED", "CONNECTING", "RECOVERING", "ERROR"):
                app.apply(SNAPSHOT, snapshot(state))
                win.render(app)
            app.apply(SNAPSHOT, snapshot())
            event(BUTTON, 12)
            self.assertEqual(app.selected.key, "profile:two")
            event(AXIS, 1, axis=-24000)
            self.assertEqual(app.selected.key, "profile:one")
            event(BUTTON, 3)
            self.assertEqual(app.page, "settings")
            win.render(app)
            self.updates(**RELEASE, downloading=True, received=524288)
            win.render(app)
            app.apply(UPDATE_STATUS, RELEASE)
            self.press("accept")
            win.render(app)
            self.press("back", "back")
            event(KEY, scan=41)
            self.assertEqual(app.page, "home")
            event(WINDOW, 13)
            event(BUTTON, 0)
            self.assertIsNone(app.busy)
            event(WINDOW, 12)
            win.render(app)
            click = bytearray(64)
            sub = self.premium_account(subscription_status="active", active_device_count=7, max_device_count=7)
            win.render(app)
            self.press("down", "accept")
            self.premium_devices(sub)
            win.render(app)
            struct.pack_into("=I12xB3xii", click, 0, CLICK, 1, 130, 390)
            win.handle(bytes(click), app)
            self.assertEqual(app.page, "unlink")
            self.assertFalse(win.canvas.targets)
            win.render(app)
            struct.pack_into("=I12xBxBxii", click, 0, CLICK, 1, 2, 130, 290)
            win.handle(bytes(click), app)
            self.assertIsNone(app.busy)
            self.assertEqual(app.selected.key, "back")
            self.press("back", "back", "back")
            win.render(app)
            struct.pack_into("=I12xB3xii", click, 0, CLICK, 1, 130, 190)
            win.handle(bytes(click), app)
            self.assertEqual(app.busy, Request("connect", ("one",)))
            event(QUIT)
            self.assertTrue(app.closing)
