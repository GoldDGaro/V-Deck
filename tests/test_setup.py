"""Installer tests always operate in a temporary filesystem with an isolated service manager."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from vdeck.core import claim_engine, managed_installation, serve

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("installer", REPO / "setup/installer.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def build_bundle(target: Path, *, corrupt=False):
    data = {
        "launch.py": b"entry",
        "bin/v-deck": b"launcher",
        "py_modules/vdeck/core.py": b"core",
        "py_modules/vdeck/ipc.py": b"client",
        "py_modules/vdeck/ipc_files.py": b"import",
        "py_modules/vdeck/library.py": b"library",
        "py_modules/vdeck/steam_entry.py": b"shortcuts",
        "main.py": b"plugin",
        "dist/index.js": b"panel",
        "plugin.json": b'{"name":"V-Deck","flags":["root"]}',
        "package.json": b'{"version":"0.5.0-alpha.1"}',
        "backend/versions.json": b'{"components":{}}',
        "v-deck.service": (REPO / "setup/v-deck.service").read_bytes(),
        "assets/v-deck.svg": b"icon",
    }
    hashes = {f"V-Deck/{name}": hashlib.sha256(content).hexdigest() for name, content in data.items()}
    if corrupt:
        data["main.py"] = b"changed"
    with zipfile.ZipFile(target, "w") as bundle:
        bundle.writestr("files.json", json.dumps(hashes))
        bundle.writestr("__main__.py", b"installer")
        bundle.writestr("vdeck/__init__.py", b"")
        bundle.writestr("vdeck/steam_entry.py", b"shortcuts")
        for name, content in data.items():
            bundle.writestr("V-Deck/" + name, content)


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.uid = 1000
        self.home = self.root / "home"
        self.home.mkdir()
        self.base = self.root / "service"
        self.unit = self.root / "system" / "v-deck.service"
        self.unit.parent.mkdir()
        self.hb = self.home / "homebrew"
        self.panel = self.hb / "plugins/V-Deck"
        self.settings = self.hb / "settings/V-Deck"
        self.marker = self.base / "installation.json"
        self.app = self.base / "app"
        self.profiles = self.base / "profiles"
        self.package = self.root / "package.run"
        build_bundle(self.package)
        self.actions = []
        self.running = {installer.DECKY}
        self.enabled = False
        self.fail = None
        replace = patch.multiple(installer, BASE=self.base, UNIT=self.unit, systemctl=self.systemctl)
        replace.start()
        self.addCleanup(replace.stop)

    def systemctl(self, command, *args, check=True):
        self.actions.append((command, *args))
        target = args[-1] if args else ""
        if command == "is-active":
            return target in self.running
        if command == "is-enabled":
            return self.enabled
        if command == "start":
            if target == self.fail:
                self.fail = None
                raise installer.SetupError("test start failure")
            self.running.add(target)
        if command == "stop":
            self.running.discard(target)
        if command in ("disable", "enable"):
            self.enabled = command == "enable"
        return True

    def deploy(self, *selected):
        with zipfile.ZipFile(self.package) as bundle:
            installer.deploy(bundle, self.uid, self.home, set(selected))

    def old_decky(self):
        self.panel.mkdir(parents=True)
        (self.panel / "plugin.json").write_text('{"name":"V-Deck","flags":["root"]}')
        (self.panel / "main.py").write_text("old")
        for key in ("state", "premium", "configs/profile/files"):
            (self.settings / key).mkdir(parents=True)
        (self.settings / "state/state.json").write_text('{"language":"ru","desired_state":"OFF"}')
        (self.settings / "premium/test.json").write_text("demo")
        (self.settings / "configs/profile/files/demo").write_text("fixture")
        runtime = self.hb / "data/V-Deck"
        runtime.mkdir(parents=True)
        (runtime / "dns-ownership.json").write_text("{}")
        (runtime / "runtime.json").write_text('{"state":"DISCONNECTED"}')

    def test_library_without_decky_removal_and_reinstall_keep_profiles(self):
        self.deploy("library")
        self.assertFalse(self.hb.exists())
        self.assertTrue(self.enabled)
        self.assertFalse(any(installer.DECKY in call for call in self.actions))
        self.assertTrue(managed_installation(self.marker))
        self.assertIn("launch.py core 1000", self.unit.read_text())
        self.assertTrue(os.access(self.app / "bin/v-deck", os.X_OK))
        (self.profiles / "sentinel").write_text("profile")
        self.deploy()
        self.assertFalse(self.app.exists() or self.unit.exists() or self.enabled)
        self.assertFalse(managed_installation(self.marker))
        self.deploy("library")
        self.assertEqual((self.profiles / "sentinel").read_text(), "profile")

    def test_corrupt_package_wrong_account_and_missing_loader(self):
        build_bundle(self.package, corrupt=True)
        with self.assertRaises(installer.SetupError):
            self.deploy("library")
        self.assertFalse(self.base.exists())
        build_bundle(self.package)
        with self.assertRaises(installer.SetupError):
            self.deploy("decky")
        self.assertFalse(self.unit.exists())
        self.deploy("library")
        self.uid += 1
        with self.assertRaises(installer.SetupError):
            self.deploy("library")

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_migrate_to_library_only_keeps_backup_and_profiles(self):
        self.old_decky()
        self.deploy("library")
        self.assertFalse(self.panel.exists())
        backups = list(self.hb.glob("v-deck-before-setup-*/V-Deck/main.py"))
        self.assertEqual([path.read_text() for path in backups], ["old"])
        self.assertEqual((self.profiles / "configs/profile/files/demo").read_text(), "fixture")
        self.assertEqual((self.settings / "configs/profile/files/demo").read_text(), "fixture")
        self.assertTrue(self.running.issuperset({installer.DECKY, installer.CORE}))

    def test_gui_selection_preserves_previous_components_and_parses_both(self):
        with patch.object(installer, "dialog", return_value="library\ndecky") as dialog:
            self.assertEqual(installer.options({}, self.home), {"library", "decky"})
            self.assertEqual(dialog.call_args.args[5::3], ("on", "off"))
            dialog.return_value = '"decky"'
            self.assertEqual(installer.options({"library": False, "decky": True}, self.home), {"decky"})
            self.assertEqual(dialog.call_args.args[5::3], ("off", "on"))
            with patch.object(installer, "KDE", str(self.root / "missing-kdialog")):
                zenity = installer.gui_command(*dialog.call_args.args)
                self.assertIn("--print-column=2", zenity)
                self.assertEqual(zenity[-6::3], ["FALSE", "TRUE"])

    def test_never_interrupt_active_tunnel(self):
        self.deploy("library")
        runtime = self.profiles / "runtime"
        runtime.mkdir(exist_ok=True)
        for contents in (
            '{"state":"CONNECTED"}',
            '{"firewall_active":true}',
            '{"owned_routes":[{}]}',
            '{"state":"RECOVERING"}',
        ):
            (runtime / "runtime.json").write_text(contents)
            self.actions.clear()
            with self.assertRaises(installer.SetupError):
                self.deploy()
            self.assertFalse(self.actions)
            self.assertTrue(self.app.is_dir())

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_migrate_change_components_and_preserve_settings(self):
        self.old_decky()
        self.deploy("library", "decky")
        self.assertEqual(json.loads((self.panel / "plugin.json").read_text())["flags"], [])
        self.assertTrue((self.panel / "managed-client").exists())
        self.assertFalse((self.panel / "bin").exists())
        self.assertFalse((self.profiles / "runtime").exists())
        for path in ("state/state.json", "premium/test.json", "configs/profile/files/demo"):
            self.assertEqual((self.profiles / path).read_bytes(), (self.settings / path).read_bytes())
            self.assertEqual((self.profiles / path).stat().st_mode & 0o777, 0o600)
        (self.profiles / "premium/test.json").write_text("new")
        self.deploy("decky")
        self.assertTrue(self.panel.exists())
        self.deploy("library")
        self.assertFalse(self.panel.exists())
        self.assertEqual((self.profiles / "premium/test.json").read_text(), "new")
        self.assertEqual((self.settings / "premium/test.json").read_text(), "demo")
        self.assertIn(installer.DECKY, self.running)

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_migration_rejects_links_and_real_dns_ownership(self):
        self.old_decky()
        journal = self.hb / "data/V-Deck/dns-ownership.json"
        journal.write_text('{"owned":true}')
        with self.assertRaises(installer.SetupError):
            self.deploy("library", "decky")
        self.assertNotIn(("stop", installer.DECKY), self.actions)
        journal.write_text("{}")
        (self.settings / "configs/profile/files/link").symlink_to(self.package)
        with self.assertRaises(installer.SetupError):
            self.deploy("decky")
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.package.exists())
        self.assertEqual((self.panel / "main.py").read_text(), "old")
        self.assertIn(installer.DECKY, self.running)

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_rollback_after_failed_first_start_and_failed_upgrade(self):
        self.old_decky()
        self.fail = installer.CORE
        with self.assertRaises(installer.SetupError):
            self.deploy("library", "decky")
        self.assertFalse(self.unit.exists() or self.marker.exists() or self.enabled or self.profiles.exists())
        self.assertEqual((self.panel / "main.py").read_text(), "old")
        self.assertIn(installer.DECKY, self.running)
        self.deploy("library", "decky")
        (self.app / "main.py").write_text("previous")
        self.fail = installer.DECKY
        with self.assertRaises(installer.SetupError):
            self.deploy("library")
        self.assertEqual((self.app / "main.py").read_text(), "previous")
        self.assertTrue(self.panel.exists() and self.unit.exists() and self.enabled)
        self.assertEqual(self.running, {installer.DECKY, installer.CORE})

    def test_single_network_owner(self):
        path = self.root / "owner"
        with claim_engine(path), self.assertRaises(BlockingIOError):
            claim_engine(path)
        with claim_engine(path):
            pass

    def test_broken_installation_marker_does_not_allow_second_engine(self):
        self.marker.parent.mkdir()
        self.marker.write_text("{")
        self.assertTrue(managed_installation(self.marker))


class SystemServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_releases_network_and_preserves_autoconnect_intent(self):
        service = Mock()
        service.initialize = AsyncMock()
        service.shutdown = AsyncMock()
        service.manager.stop = AsyncMock()
        service.store.load_runtime.return_value.state = "CONNECTED"
        server = AsyncMock()
        stop = asyncio.Event()
        stop.set()
        with patch("vdeck.core.notify_ready") as ready:
            await serve(service, server, stop)
        ready.assert_called_once()
        server.close.assert_awaited_once()
        service.manager.stop.assert_awaited_once_with(manual=False)
