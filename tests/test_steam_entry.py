"""Steam library integration using only disposable user home directories."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vdeck import steam_entry as steam

EXE = b"/var/lib/v-deck/app/bin/v-deck"
HEADER = b"\x00shortcuts\x00"
END = b"\x08\x08"
FOREIGN = (
    b"\x02appid\x00\x08\x00\x08\x80"
    b"\x01AppName\x00\xff Example\x00\x01exe\x00/other\x00"
    b"\x01MoreFields\x00\x08\x08\x00"
    b"\x00Tags\x00\x010\x00Favorites\x00\x08\x08"
)


def shortcuts(*rows: bytes) -> bytes:
    return HEADER + b"".join(b"\x00" + str(i).encode() + b"\x00" + row for i, row in enumerate(rows)) + END


class SteamEntryTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="V Deck home ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.launcher = self.home / ".local/share/applications/v-deck.desktop"
        self.root = self.home / ".local/share/Steam/userdata"
        self.file = self.root / "123" / "config" / "shortcuts.vdf"
        self.file.parent.mkdir(parents=True)
        uid = patch.object(os, "geteuid", return_value=1000)
        uid.start()
        self.addCleanup(uid.stop)
        running = patch.object(steam, "_steam_running", return_value=False)
        self.running = running.start()
        self.addCleanup(running.stop)

    def test_creates_both_without_changing_user_directory_permissions(self) -> None:
        mode = self.file.parent.stat().st_mode
        self.assertEqual(steam.sync_steam(self.home, True), [self.file])
        self.assertEqual(self.file.parent.stat().st_mode, mode)
        self.assertIn(b"Exec=" + EXE + b"\n", self.launcher.read_bytes())
        self.assertIn("Icon=/var/lib/v-deck/app/assets/v-deck.svg", self.launcher.read_text())
        data = self.file.read_bytes()
        self.assertTrue(data.startswith(HEADER + b"\x000\x00\x02appid\x00"))
        self.assertIn(b'\x01Exe\x00"' + EXE + b'"\x00', data)
        self.assertIn(b"\x01AppName\x00V-Deck\x00", data)
        self.assertTrue(data.endswith(b"\x00tags\x00\x08\x08" + END))
        self.assertFalse(list(self.file.parent.glob("*.bak")))

    def test_preserves_raw_records_and_backups_across_install_update_and_removal(self) -> None:
        original = shortcuts(FOREIGN)
        self.file.write_bytes(original)
        steam.sync_steam(self.home, True)
        installed = self.file.read_bytes()
        self.assertTrue(installed.startswith(original[:-2] + b"\x001\x00"))
        # Steam may reassign the ID and alter capitalization, tags and last-played time.
        modified = installed.replace(b"\x02appid\x00" + steam._APP_ID, b"\x02appid\x00\x01\x02\x03\xe4")
        modified = modified.replace(b"AppName", b"appname").replace(b"LastPlayTime\x00\x00", b"LastPlayTime\x00\x07")
        self.file.write_bytes(modified)
        with patch.object(os, "replace", side_effect=AssertionError("unneeded write")):
            self.assertEqual(steam.sync_steam(self.home, True), [self.file])
        self.assertEqual(self.file.read_bytes(), modified)
        extra = FOREIGN.replace(b"/other", b"/third").replace(b"\x80", b"\x81")
        changed = modified[:-2] + b"\x002\x00" + extra + END
        self.file.write_bytes(changed)
        self.assertEqual(steam.sync_steam(self.home, False), [self.file])
        self.assertEqual(self.file.read_bytes(), shortcuts(FOREIGN.replace(b"AppName", b"appname"), extra))
        self.assertFalse(self.launcher.exists())
        self.assertEqual(steam.sync_steam(self.home, False), [self.file])
        backups = list(self.file.parent.glob("shortcuts.vdf.v-deck.*.bak"))
        self.assertCountEqual([backup.read_bytes() for backup in backups], [original, changed])

    def test_without_steam_or_when_running_desktop_is_available(self) -> None:
        self.running.return_value = True
        self.file.write_bytes(shortcuts(FOREIGN))
        self.assertEqual(steam.sync_steam(self.home, True), [])
        self.assertTrue(self.launcher.is_file())
        self.assertEqual(self.file.read_bytes(), shortcuts(FOREIGN))
        self.assertFalse(list(self.file.parent.glob("*.bak")))
        self.running.return_value = False
        self.root.rename(self.root.with_name("userdata-old"))
        self.assertEqual(steam.sync_steam(self.home, True), [])
        self.assertFalse(self.root.exists())

    def test_ambiguous_account_requires_explicit_numeric_selection(self) -> None:
        (self.root / "0").mkdir()
        (self.root / "not-a-user").mkdir()
        (self.root / "456").mkdir()
        (self.home / ".steam").mkdir()
        (self.home / ".steam/root").symlink_to(self.root.parent)
        self.assertEqual(steam.steam_accounts(self.home), ["123", "456"])
        self.assertEqual(steam.sync_steam(self.home, True), [])
        self.assertFalse(self.file.exists())
        other = self.root / "456/config/shortcuts.vdf"
        self.assertEqual(steam.sync_steam(self.home, True, "456"), [other])
        self.assertTrue(other.is_file())
        self.assertFalse(self.file.exists())
        for account in ("../../../", "0", "404"):
            with self.subTest(account=account), self.assertRaises(steam.SteamEntryError):
                steam.sync_steam(self.home, True, account)

    def test_steam_startup_and_concurrent_edits_abort_before_replacement(self) -> None:
        self.file.write_bytes(shortcuts(FOREIGN))
        self.running.side_effect = [False, True]
        self.assertEqual(steam.sync_steam(self.home, True), [])
        self.assertEqual(self.file.read_bytes(), shortcuts(FOREIGN))
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

        def other_editor() -> bool:
            if self.running.call_count == 2:
                self.file.write_bytes(shortcuts())
            return False

        self.running.reset_mock()
        self.running.side_effect = other_editor
        with self.assertRaises(steam.SteamEntryError):
            steam.sync_steam(self.home, True)
        self.assertEqual(self.file.read_bytes(), shortcuts())

    def test_malformed_shortcuts_are_never_replaced(self) -> None:
        cases = (
            b"",
            b"garbage" + END,
            shortcuts(b"\x08"),
            HEADER + b"\x000\x00\x01appname\x00no terminal" + END,
            HEADER + b"\x000\x00\x02appid\x00\x01" + END,
            HEADER + b"\x001\x00" + FOREIGN + END,
            shortcuts(FOREIGN) + b"\x08",
            shortcuts(b"\x01appname\x00a\x00\x01AppName\x00b\x00\x08"),
            shortcuts(b"\x01appid\x00abc\x00\x08"),
            shortcuts(b"\x09unknown-type\x00\x08"),
            shortcuts(b"\x00key\x00" * 20 + b"\x08" * 21),
        )
        for i, original in enumerate(cases):
            with self.subTest(case=i):
                self.file.write_bytes(original)
                with self.assertRaises(steam.SteamEntryError):
                    steam.sync_steam(self.home, True)
                self.assertEqual(self.file.read_bytes(), original)
                self.assertFalse(list(self.file.parent.glob("*.bak")))

    def test_unrelated_identical_name_or_id_and_duplicate_shortcuts_are_conflicts(self) -> None:
        for original in (
            shortcuts(steam._shortcut().replace(EXE, b"/different")),
            shortcuts(steam._shortcut().replace(b"V-Deck", b"other")),
            shortcuts(FOREIGN.replace(b"\x08\x00\x08\x80", steam._APP_ID)),
            shortcuts(steam._shortcut(), steam._shortcut()),
        ):
            self.file.write_bytes(original)
            for enabled in (True, False):
                with self.assertRaises(steam.SteamEntryError):
                    steam.sync_steam(self.home, enabled)
                self.assertEqual(self.file.read_bytes(), original)

    def test_refuses_root_unowned_launcher_and_unsafe_links(self) -> None:
        with patch.object(os, "geteuid", return_value=0), self.assertRaises(steam.SteamEntryError):
            steam.sync_steam(self.home, True)
        self.assertFalse(self.launcher.exists())
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_bytes(b"someone else's launcher")
        with self.assertRaises(steam.SteamEntryError):
            steam.sync_steam(self.home, False)
        self.assertTrue(self.launcher.exists())
        self.launcher.unlink()
        self.file.symlink_to(self.home / "missing")
        with self.assertRaises(steam.SteamEntryError):
            steam.sync_steam(self.home, True)
        self.assertTrue(self.file.is_symlink())
        self.file.unlink()
        self.file.parent.rmdir()
        with tempfile.TemporaryDirectory() as outside:
            self.file.parent.symlink_to(outside)
            with self.assertRaises(steam.SteamEntryError):
                steam.sync_steam(self.home, True)
            self.assertFalse(list(Path(outside).iterdir()))

    def test_os_error_cannot_destroy_original(self) -> None:
        self.file.write_bytes(shortcuts(FOREIGN))
        self.running.return_value = True
        steam.sync_steam(self.home, True)
        self.running.return_value = False
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            steam.sync_steam(self.home, True)
        self.assertEqual(self.file.read_bytes(), shortcuts(FOREIGN))
        self.assertFalse(list(self.file.parent.glob(".v-deck-*")))


class SteamProcessTests(unittest.TestCase):
    def test_procfs_unknown_fails_closed_and_recognizes_steam(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            proc = Path(temp) / "proc"
            self.assertTrue(steam._steam_running(proc))
            process = proc / "257"
            process.mkdir(parents=True)
            self.assertFalse(steam._steam_running(proc))
            comm = process / "comm"
            comm.write_text("steam-other\n")
            self.assertFalse(steam._steam_running(proc))
            for name in ("steam", "steam.sh", "steamwebhelper"):
                comm.write_text(name + "\n")
                self.assertTrue(steam._steam_running(proc))
