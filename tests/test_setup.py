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
LAUNCH_FILES = {
    "py_modules/vdeck/library_audio.py": b"sound",
    "py_modules/vdeck/library_launch.py": b"animation",
    "py_modules/vdeck/library_preferences.py": b"preferences",
    "assets/launch/prism.zip": b"prism",
    "assets/launch/eclipse.zip": b"eclipse",
}


def build_bundle(target: Path, *, corrupt=None, omit=None):
    data = {
        **LAUNCH_FILES,
        "launch.py": b"entry",
        "bin/v-deck": b"launcher",
        "py_modules/vdeck/core.py": b"core",
        "py_modules/vdeck/ipc.py": b"client",
        "py_modules/vdeck/ipc_files.py": b"import",
        "py_modules/vdeck/library.py": b"library",
        "py_modules/vdeck/library_model.py": b"model",
        "py_modules/vdeck/library_view.py": b"view",
        "py_modules/vdeck/legacy_validation.py": b"validation",
        "py_modules/vdeck/steam_entry.py": b"shortcuts",
        "main.py": b"plugin",
        "dist/index.js": b"panel",
        "plugin.json": b'{"name":"V-Deck","flags":["root"]}',
        "package.json": b'{"version":"0.5.0-alpha.1"}',
        "backend/versions.json": b'{"components":{}}',
        "v-deck.service": (REPO / "setup/v-deck.service").read_bytes(),
        "assets/v-deck.svg": b"icon",
    }
    if omit:
        del data[omit]
    hashes = {f"V-Deck/{name}": hashlib.sha256(content).hexdigest() for name, content in data.items()}
    if corrupt:
        data[corrupt] = b"changed"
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

    def deploy(self, *selected, migrate=True):
        with zipfile.ZipFile(self.package) as bundle:
            installer.deploy(bundle, self.uid, self.home, set(selected), migrate=migrate)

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

    def test_launch_files_verified_before_install(self):
        for name in LAUNCH_FILES:
            with self.subTest(missing=name):
                build_bundle(self.package, omit=name)
                with self.assertRaisesRegex(installer.SetupError, "Missing component"):
                    self.deploy("library")
            with self.subTest(corrupt=name):
                build_bundle(self.package, corrupt=name)
                with self.assertRaisesRegex(installer.SetupError, "Invalid package entry"):
                    self.deploy("library")
        self.assertFalse(self.base.exists())

    def test_launch_files_only_extracted_for_the_library_app(self):
        self.deploy("library")
        self.panel.parent.mkdir(parents=True)
        with zipfile.ZipFile(self.package) as bundle:
            installer.unpack(bundle, self.panel, panel=True)
            installer.unpack(bundle, self.root / "core", panel=False, library=False)
        for name, content in LAUNCH_FILES.items():
            self.assertEqual((self.app / name).read_bytes(), content)
            self.assertFalse((self.panel / name).exists())
            self.assertFalse((self.root / "core" / name).exists())

    def test_corrupt_package_wrong_account_and_missing_loader(self):
        build_bundle(self.package, corrupt="main.py")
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

    def test_migration_retry_requires_consent_and_keeps_the_selection(self):
        cmd = ["pkexec", "setup", "--components", "decky", "library"]
        refused = Mock(returncode=installer.MIGRATION_REFUSED, stderr="private metadata")
        with patch.object(installer.subprocess, "run") as run, patch.object(installer, "dialog") as dialog:
            run.side_effect = [refused, Mock(returncode=0)]
            self.assertTrue(installer.install(cmd, graphical=True, skip=False))
            self.assertEqual([c.args[0] for c in run.call_args_list], [cmd, [*cmd, "--no-migrate"]])
            dialog.assert_called_once()
            self.assertNotIn("private metadata", dialog.call_args.args[1])
            run.reset_mock()
            run.side_effect = [refused]
            dialog.side_effect = SystemExit(0)
            with self.assertRaises(SystemExit):
                installer.install(cmd, graphical=True, skip=False)
            run.assert_called_once()

    def test_migration_retry_never_masks_other_failures(self):
        for code, graphical in [(1, True), (126, True), (installer.MIGRATION_REFUSED, False)]:
            with (
                patch.object(installer.subprocess, "run", return_value=Mock(returncode=code, stderr="")) as run,
                patch.object(installer, "dialog") as dialog,
                self.assertRaises(installer.SetupError),
            ):
                installer.install(["setup"], graphical=graphical, skip=False)
            run.assert_called_once()
            dialog.assert_not_called()

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_desktop_uid_migration_requires_validation_before_replacement(self):
        self.old_decky()
        self.uid = os.getuid()
        with patch.object(installer.os, "geteuid", return_value=self.uid + 1):
            # Simulate an elevated reader of files owned by the desktop UID without chown.
            self.assertTrue(installer.copy_profiles(self.settings, self.root / "copied", self.uid))
            with self.assertRaises(installer.MigrationError):
                installer.copy_profiles(self.settings, self.root / "foreign", self.uid + 2)
        with (
            patch.object(installer, "copy_profiles", return_value=True),
            patch.object(installer, "validate_copy", side_effect=installer.MigrationError("invalid")) as validate,
            self.assertRaises(installer.MigrationError),
        ):
            self.deploy("library", "decky")
        validate.assert_called_once()
        self.assertFalse(self.profiles.exists() or self.marker.exists())
        self.assertIn(installer.DECKY, self.running)
        self.assertEqual((self.panel / "main.py").read_text(), "old")

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_skip_unsafe_data_keeps_originals_and_never_resets_existing_install(self):
        self.old_decky()
        folder = self.settings / "configs"
        folder.chmod(0o770)
        with self.assertRaises(installer.MigrationError):
            self.deploy("library", "decky")
        self.assertFalse(self.marker.exists())
        self.assertEqual((self.panel / "main.py").read_text(), "old")
        self.deploy("library", "decky", migrate=False)
        self.assertEqual(list(self.profiles.iterdir()), [])
        self.assertEqual((folder / "profile/files/demo").read_text(), "fixture")
        self.assertEqual(folder.stat().st_mode & 0o777, 0o770)
        (self.profiles / "retained").write_text("fixture")
        with self.assertRaises(installer.SetupError):
            self.deploy("library", migrate=False)
        self.assertEqual((self.profiles / "retained").read_text(), "fixture")

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_skip_never_bypasses_active_network_or_fallback_runtime(self):
        self.old_decky()
        for location in (self.hb / "data/V-Deck", self.settings / "runtime", self.home / ".local/share/v-deck/runtime"):
            location.mkdir(parents=True, exist_ok=True)
            if ".local" in location.parts:
                self.settings.rename(self.settings.with_name("retired"))
            journal = location / "runtime.json"
            journal.write_text('{"state":"CONNECTED"}')
            with self.subTest(location=location), self.assertRaises(installer.SetupError):
                self.deploy("library", "decky", migrate=False)
            self.assertNotIn(("stop", installer.DECKY), self.actions)
            self.assertFalse(self.marker.exists())
            journal.unlink()

    @unittest.skipUnless(sys.platform == "linux", "Linux directory handles")
    def test_legacy_source_rejects_hardlinks_fifos_and_dangling_roots(self):
        self.old_decky()
        linked = self.settings / "configs/link"
        os.link(self.settings / "state/state.json", linked)
        with self.assertRaises(installer.MigrationError):
            self.deploy("library")
        linked.unlink()
        os.mkfifo(linked)
        with self.assertRaises(installer.MigrationError):
            self.deploy("library")
        (self.settings / "configs").rename(self.settings / "saved")
        (self.settings / "configs").symlink_to(self.root / "missing")
        with self.assertRaises(installer.MigrationError):
            self.deploy("library")
        self.assertFalse(self.profiles.exists())
        self.assertIn(installer.DECKY, self.running)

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
        self.assertTrue((self.app / "assets/launch/prism.zip").is_file())
        self.assertFalse((self.panel / "assets/launch").exists())
        self.assertFalse((self.profiles / "runtime").exists())
        for path in ("state/state.json", "premium/test.json", "configs/profile/files/demo"):
            self.assertEqual((self.profiles / path).read_bytes(), (self.settings / path).read_bytes())
            self.assertEqual((self.profiles / path).stat().st_mode & 0o777, 0o600)
        (self.profiles / "premium/test.json").write_text("new")
        self.deploy("decky")
        self.assertTrue(self.panel.exists())
        self.assertFalse((self.app / "assets/launch").exists())
        self.assertFalse((self.app / "bin/v-deck").exists())
        self.assertFalse(list((self.app / "py_modules/vdeck").glob("library*.py")))
        self.deploy("library")
        self.assertFalse(self.panel.exists())
        self.assertTrue((self.app / "assets/launch/eclipse.zip").is_file())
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
