"""Gamepad flows, stale snapshots and native SDL/Cairo smoke tests."""

from __future__ import annotations

import asyncio
import os
import struct
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from vdeck.library import AXIS, BUTTON, CLICK, KEY, QUIT, WINDOW, CoreSession, Window
from vdeck.library_model import Data, Library, Request, age, poll_interval
from vdeck.library_view import amount

SNAPSHOT = Request("get_snapshot")


def snapshot(state: str = "DISCONNECTED", **fields: object) -> Data:
    return {
        "success": True,
        "resolved_language": "ru",
        "runtime": {"state": state, "connection_id": None if state == "DISCONNECTED" else "one", **fields},
        "settings": {"language": "ru", "kill_switch": False, "kill_switch_warning_seen": False, "auto_connect": False},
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

    def test_updates_are_on_demand(self) -> None:
        self.press("settings", "next")
        self.assertIsNone(self.app.busy)
        self.press("accept")
        self.assertEqual(self.app.busy, Request("check_update"))
        self.app.apply(Request("check_update"), {"success": True, "version": "0.5.1"})
        self.assertIn("0.5.1", self.app.notice)
        self.assertIsNone(self.app.busy)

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
            event(KEY, scan=41)
            self.assertEqual(app.page, "home")
            event(WINDOW, 13)
            event(BUTTON, 0)
            self.assertIsNone(app.busy)
            event(WINDOW, 12)
            win.render(app)
            click = bytearray(64)
            struct.pack_into("=I12xB3xii", click, 0, CLICK, 1, 130, 190)
            win.handle(bytes(click), app)
            self.assertEqual(app.busy, Request("connect", ("one",)))
            event(QUIT)
            self.assertTrue(app.closing)
