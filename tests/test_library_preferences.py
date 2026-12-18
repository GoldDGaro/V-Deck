"""Steam launch options are local, durable and independent from shared VPN settings."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vdeck.library_model import Library, Request
from vdeck.library_preferences import MAX_BYTES, LaunchPreferences


class LaunchPreferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "v-deck" / "library.json"
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.app = Library()

    def snapshot(self, language: str = "ru") -> None:
        self.app.apply(
            Request("get_snapshot"),
            {
                "success": True,
                "resolved_language": language,
                "runtime": {"state": "DISCONNECTED"},
                "settings": {"language": language},
                "connections": [],
            },
        )

    def press(self, *actions: str) -> None:
        for action in actions:
            self.app.input(action)
            self.assertIsNone(self.app.busy)

    def test_animation_cycle_persists_and_mute_survives_off(self) -> None:
        app = self.app
        self.assertEqual(app.launch, LaunchPreferences("prism", True))
        self.assertFalse(self.path.exists())
        self.snapshot()
        self.press("settings", "down", "down", "down")
        self.assertEqual(app.selected.value, "Призма")
        self.press("accept")
        self.assertEqual(app.selected.value, "Затмение")
        self.assertEqual(Library().launch, LaunchPreferences("eclipse", True))
        self.press("down", "accept")
        self.assertEqual(app.selected.value, "Выкл.")
        self.press("up", "next")
        self.assertEqual(app.selected.value, "Выкл.")
        self.assertEqual(Library().launch, LaunchPreferences("off", False))
        self.press("accept")
        self.assertEqual(app.launch, LaunchPreferences("prism", False))
        self.press("prev", "prev")
        self.snapshot("en")
        self.assertEqual(app.selected.value, "Eclipse")
        self.press("down")
        self.assertEqual(app.selected.value, "Off")
        self.press("next")
        self.assertEqual(app.selected.value, "On")
        self.assertEqual(app.settings, {"language": "en"})
        self.assertEqual(json.loads(self.path.read_bytes()), {"animation": "eclipse", "sound": True})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_shoulders_navigate_without_changing_preferences(self) -> None:
        self.snapshot()
        self.press("settings", "down", "down", "down", "page_down")
        self.assertEqual(self.app.selected.key, "updates")
        self.assertFalse(self.path.exists())

    def test_launch_settings_available_before_and_without_service(self) -> None:
        self.press("settings", "prev")
        self.assertEqual(self.app.launch, LaunchPreferences("off", True))
        self.app.apply(Request("get_snapshot"), {"success": False})
        self.assertEqual(self.app.selected.key, "launch_animation")
        self.press("down", "accept")
        self.assertEqual(Library().launch, LaunchPreferences("off", False))
        self.snapshot("en")
        self.assertEqual(self.app.selected.key, "launch_sound")
        self.assertEqual(self.app.selected.value, "Off")
        self.press("back")
        self.assertEqual(self.app.page, "home")

    def test_invalid_file_defaults_and_valid_fields_still_respected(self) -> None:
        self.path.parent.mkdir()
        for raw in (
            b"not JSON",
            b"\xff",
            b"[]",
            b"[" * 1600 + b"]" * 1600,
            b'{"animation": {}, "sound": 0}',
            b'{"animation": "off"}' + b" " * MAX_BYTES,
        ):
            with self.subTest(raw=raw[:32]):
                self.path.write_bytes(raw)
                self.assertEqual(LaunchPreferences.load(), LaunchPreferences())
        self.path.write_text('{"animation": "../x", "sound": false}')
        self.assertEqual(LaunchPreferences.load(), LaunchPreferences("prism", False))
        self.path.write_text('{"animation": "off", "sound": "false"}')
        self.assertEqual(LaunchPreferences.load(), LaunchPreferences("off", True))

    def test_failed_write_keeps_old_value_and_warns(self) -> None:
        self.press("settings", "accept")
        with patch("vdeck.atomic.os.replace", side_effect=OSError("disk full")):
            self.press("accept")
        self.assertTrue(self.app.warning)
        self.assertEqual(self.app.launch, LaunchPreferences("eclipse", True))
        self.assertEqual(Library().launch, self.app.launch)
        self.press("accept")
        self.assertFalse(self.app.warning)
        self.assertEqual(Library().launch, LaunchPreferences("off", True))

    def test_relative_config_path_ignored(self) -> None:
        with (
            patch.dict(os.environ, {"XDG_CONFIG_HOME": "relative"}),
            patch.object(Path, "home", return_value=self.root),
        ):
            self.press("settings", "down", "prev")
            self.assertTrue((self.root / ".config/v-deck/library.json").is_file())
            self.assertEqual(Library().launch, LaunchPreferences("prism", False))

    def test_symlink_destination_untouched(self) -> None:
        original = self.root / "original"
        original.write_text('{"sound": false}')
        self.path.parent.mkdir()
        self.path.symlink_to(original)
        self.assertEqual(LaunchPreferences.load(), LaunchPreferences())
        self.press("settings", "accept")
        self.assertTrue(self.app.warning)
        self.assertEqual(original.read_text(), '{"sound": false}')
