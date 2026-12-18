"""Exercise both IPC clients, real detached signatures and the offline worker."""

from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from test_updates import VERSION, Response, installer, release, signature_asset
from vdeck import __version__, ipc, managed_update, updates
from vdeck.errors import VDeckError
from vdeck.service import VDeckService


def setup_archive():
    archive = io.BytesIO(installer())
    with zipfile.ZipFile(archive, "a") as bundle:
        for name in sorted(updates.SETUP_ENTRIES | {"V-Deck/launch.py", "V-Deck/v-deck.service"}):
            bundle.writestr(name, "test")
    return archive.getvalue()


def metadata(data):
    item = release(data=data)
    setup = {**item["assets"][0], "name": f"V-Deck-v{VERSION}-Setup.run"}
    item["assets"].extend([setup, signature_asset(setup)])
    return item


class SelectionTests(unittest.TestCase):
    def test_managed_never_falls_back_to_zip_and_rejects_incomplete_signatures(self):
        item = metadata(b"test")
        for managed, suffix in ((False, ".zip"), (True, "-Setup.run")):
            choice = updates.select_release([item], __version__, True, managed)
            self.assertEqual(choice.url, f"{updates.DOWNLOADS}/v{VERSION}/V-Deck-v{VERSION}{suffix}")
            sig = item["assets"][3 if managed else 1]
            for invalid in ([], [sig, sig], [{**sig, "size": 0}], [{**sig, "state": "starter"}]):
                bad = {**item, "assets": [x for x in item["assets"] if x != sig] + invalid}
                with self.assertRaises(VDeckError) as error:
                    updates.select_release([bad], __version__, True, managed)
                self.assertEqual(error.exception.code, "UPDATE_SIGNATURE")
        with self.assertRaises(VDeckError):
            updates.select_release([release()], __version__, True, True)

    def test_ipc_disallows_any_path_url_or_command(self):
        digest = "a" * 64
        for method, args in (
            ("download_update", ["https://example.org", digest]),
            ("prepare_update", [VERSION, "../bad"]),
            ("prepare_update", [VERSION, digest, "not-a-uuid", "time"]),
            ("cancel_update", ["/tmp/zip"]),
            ("apply_update", [VERSION, digest]),
        ):
            with self.assertRaises(VDeckError):
                ipc._check(method, args, [])


class ManagedUpdateTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not Path("/usr/bin/openssl").is_file():
            raise unittest.SkipTest("OpenSSL CLI required for integration tests")
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        secret = Path(directory.name) / "key"
        cls.public = secret.with_suffix(".pub")
        cls.archive = setup_archive()
        cls.digest = hashlib.sha256(cls.archive).hexdigest()

        def openssl(*args, data=None):
            return subprocess.run(["/usr/bin/openssl", *args], input=data, check=True, capture_output=True).stdout

        openssl("genrsa", "-out", secret, "3072")
        openssl("rsa", "-in", secret, "-pubout", "-out", cls.public)
        cls.signature = openssl("dgst", "-sha256", "-sign", secret, data=cls.archive)

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        (self.base / "app").mkdir()
        self.service = VDeckService(self.base / "profiles", self.base / "app", self.base / "legacy", managed=True)
        self.runtime = self.service.store.runtime
        self.github = Mock()
        for patcher in (
            patch.object(updates, "host_tls_context"),
            patch.object(updates, "PUBLIC_KEY", self.public),
            patch.object(managed_update, "BASE", self.base),
            patch("urllib.request.build_opener", return_value=self.github),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        if not hasattr(socket, "SO_PEERCRED"):
            peer = patch.object(ipc, "_peer_uid", return_value=os.geteuid())
            peer.start()
            self.addCleanup(peer.stop)
        path = self.base / "test.sock"
        self.server = ipc.CoreServer(self.service, os.geteuid(), path)
        await self.server.start()
        self.app, self.deck = ipc.CoreClient(path), ipc.CoreClient(path)

    async def asyncTearDown(self):
        await self.server.close()
        await self.service.shutdown()
        for handler in list(self.service.logger.handlers):
            handler.close()
            self.service.logger.removeHandler(handler)

    async def stage(self, signature=None):
        info = json.dumps([metadata(self.archive)]).encode()
        self.github.open.side_effect = [
            Response(info),
            Response(info),
            Response(self.archive),
            Response(signature or self.signature),
        ]
        selected = await self.app.call("check_update")
        self.assertEqual(selected.get("sha256"), self.digest, selected)
        response = await self.deck.call("download_update", VERSION, self.digest)
        self.assertNotIn("uri", response)
        self.assertTrue(self.github.open.call_args.args[0].full_url.endswith("-Setup.run.sig"))
        self.github.open.side_effect = AssertionError("Offline step contacted GitHub")
        return response

    async def schedule(self):
        self.assertTrue((await self.stage())["success"])
        ready = await self.app.call("get_update_status")
        self.assertEqual(ready["received"], len(self.archive))
        with patch("vdeck.managed_update.LAUNCH", ["/usr/bin/true" if Path("/usr/bin/true").exists() else "/bin/true"]):
            result = await self.app.call("prepare_update", VERSION, self.digest, "", "")
        self.assertTrue(result.get("installing"), result)
        self.assertNotIn("uri", result)
        self.assertTrue((await self.deck.call("get_update_status"))["installing"])
        for method, args in (
            ("connect", ["12345678-aaaa-eeee-abcd-123456789abc"]),
            ("check_update", []),
            ("prepare_update", [VERSION, self.digest]),
        ):
            self.assertEqual((await self.deck.call(method, *args))["code"], "UPDATE_BUSY")

    async def test_signed_download_shared_between_clients_and_offline_commit(self):
        await self.schedule()
        staged = self.service.updater.ready.cache_path(self.runtime)

        def apply(args, **kwargs):
            self.assertEqual(
                args, ["/usr/bin/python3", "-I", "-B", str(staged), "--apply-update", __version__, VERSION]
            )
            (self.base / "installation.json").write_text(json.dumps({"version": VERSION}))
            return subprocess.CompletedProcess(args, 0)

        real_run = subprocess.run

        def invoke(args, **kwargs):
            return real_run(args, **kwargs) if args[0] == "/usr/bin/openssl" else apply(args, **kwargs)

        with patch("subprocess.run", side_effect=invoke):
            self.assertEqual(managed_update.run_worker(), 0)
            self.assertEqual(managed_update.run_worker(), 1)
        with patch.object(managed_update, "__version__", VERSION):
            self.assertEqual(managed_update.status(self.runtime), {"updated_from": __version__})
        self.assertFalse(staged.exists())

    async def test_signature_rejected_even_with_matching_github_hash(self):
        result = await self.stage(bytes(updates.SIGNATURE_SIZE))
        self.assertEqual(result["code"], "UPDATE_SIGNATURE")
        self.assertFalse(list((self.runtime / "updates").iterdir()))
        self.assertFalse((self.runtime / managed_update.JOB).exists())

    async def test_failed_launcher_leaves_retry_available(self):
        self.assertTrue((await self.stage())["success"])
        with patch.object(managed_update, "LAUNCH", ["/nonexistent/v-deck-test"]):
            result = await self.deck.call("prepare_update", VERSION, self.digest)
        self.assertEqual(result["code"], "UPDATE_INSTALL_FAILED")
        status = await self.app.call("get_update_status")
        self.assertEqual(status["failed_version"], VERSION)
        self.assertNotIn("installing", status)
        self.assertEqual(status["sha256"], self.digest)

    async def test_worker_revalidates_detached_signature_after_handoff(self):
        await self.schedule()
        self.service.updater.ready.cache_path(self.runtime).with_suffix(".run.sig").write_bytes(bytes(384))
        with self.assertRaises(VDeckError) as error:
            managed_update.run_worker()
        self.assertEqual(error.exception.code, "UPDATE_SIGNATURE")
        self.assertEqual(managed_update.status(self.runtime), {"failed_version": VERSION})

    async def test_dead_worker_does_not_hold_vpn_or_report_success(self):
        await self.schedule()
        with patch("vdeck.managed_update.time.monotonic", return_value=time.monotonic() + 90):
            with managed_update._lock(self.runtime):
                self.assertTrue(managed_update.status(self.runtime)["installing"])
            self.assertEqual(managed_update.status(self.runtime), {"failed_version": VERSION})
