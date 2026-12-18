"""GitHub update selection, transport and staging without network access."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import logging
import os
import stat
import tempfile
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from vdeck import updates
from vdeck.errors import VDeckError

VERSION = "0.10.0"


def release(version=VERSION, data=b"installer", **fields):
    asset = {
        "name": f"V-Deck-v{version}.zip",
        "browser_download_url": "https://untrusted.invalid/ignored",
        "size": len(data),
        "state": "uploaded",
        "digest": f"sha256:{hashlib.sha256(data).hexdigest()}",
    }
    return {
        "tag_name": f"v{version}",
        "draft": False,
        "prerelease": False,
        "assets": [asset, signature_asset(asset)],
        **fields,
    }


def signature_asset(asset):
    return {"name": asset["name"] + ".sig", "state": "uploaded", "size": updates.SIGNATURE_SIZE}


def installer(*, plugin_name="V-Deck", flags=("root",), extra=None, **package):
    files = dict.fromkeys(sorted(updates.REQUIRED), b"fixture")
    files["V-Deck/plugin.json"] = json.dumps({"name": plugin_name, "flags": flags})
    files["V-Deck/package.json"] = json.dumps({"name": "v-deck", "version": VERSION, **package})
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, value in files.items():
            archive.writestr(name, value)
        if extra is not None:
            archive.writestr(extra, "extra")
    return output.getvalue()


class ReleaseSelectionTests(unittest.TestCase):
    def test_highest_semver_per_channel_even_when_github_marks_plain_version_as_preview(self):
        items = [
            release("1.0.0", draft=True),
            release("0.11.0", prerelease=True),
            release("0.12.0-rc.10"),
            release("0.12.0-rc.2"),
            release("0.12.0-rc.01"),
            release("0.10.0"),
            release("0.9.0"),
            release("1.0.0/../../other"),
        ]
        self.assertEqual(updates.select_release(items, "0.4.0", False).version, "0.10.0")
        preview = updates.select_release(items, "0.4.0", True)
        self.assertEqual(preview.version, "0.12.0-rc.10")
        self.assertTrue(preview.prerelease)
        self.assertIsNone(updates.select_release(items, "0.10.0", False))
        self.assertIsNone(updates.select_release(items, "0.12.0", True))
        self.assertEqual(updates.select_release([release()], "0.10.0-rc.10", True).version, VERSION)

    def test_incomplete_or_ambiguous_latest_installer_is_not_offered(self):
        asset = release()["assets"][0]
        for assets in (
            [],
            [asset, asset],
            [{**asset, "name": f"V-Deck-v{VERSION}-source.zip"}],
            [{**asset, "state": "starter"}],
            [{**asset, "size": updates.MAX_INSTALLER + 1}],
            [{**asset, "size": 0}],
            [{**asset, "digest": None}],
            [{**asset, "digest": "sha256:" + "b" * 63}],
            [{**asset, "digest": "sha256:" + "X" * 64}],
        ):
            with self.subTest(assets=assets), self.assertRaises(VDeckError) as error:
                updates.select_release([release("0.5.0"), release(assets=assets)], "0.4.0", True)
            self.assertEqual(error.exception.code, "UPDATE_INVALID")

    def test_only_github_asset_download_can_redirect_to_the_release_cdn(self):
        redirect = updates._AssetRedirect()
        url = f"{updates.DOWNLOADS}/v{VERSION}/V-Deck-v{VERSION}.zip"
        cdn = "https://release-assets.githubusercontent.com/asset"
        request = urllib.request.Request(url)  # noqa: S310 -- constructed locally, never sent
        self.assertEqual(redirect.redirect_request(request, None, 302, "", {}, cdn).full_url, cdn)
        for origin, target in (
            (updates.RELEASES, cdn),
            (cdn, cdn),
            (url, cdn.replace("https:", "http:")),
            (url, cdn.replace(".com/", ".com.attacker.invalid/")),
            (url, "file:///tmp/fixture"),
        ):
            with self.subTest(target=target), self.assertRaises(VDeckError):
                redirect.redirect_request(Mock(full_url=origin), None, 302, "", {}, target)


class Response(io.BytesIO):
    status = 200


class GitHubUpdateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="V-Deck test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.stage = self.runtime / "updates"
        self.opener = Mock()
        verifier = patch.object(updates, "verify_signature")
        verifier.start()
        self.addCleanup(verifier.stop)

    async def fetch(self, *responses, expected=None):
        self.opener.open.side_effect = responses
        with (
            patch.object(updates, "__version__", "0.4.0"),
            patch.object(updates, "host_tls_context"),
            patch("urllib.request.build_opener", return_value=self.opener),
        ):
            return await updates.fetch_update(
                logging.getLogger("update-test"), False, expected, self.runtime, self.root
            )

    async def prepare(self, data, *, received=None):
        metadata = json.dumps([release(data=data)]).encode()
        expected = (VERSION, hashlib.sha256(data).hexdigest())
        return await self.fetch(
            Response(metadata),
            Response(data if received is None else received),
            Response(bytes(updates.SIGNATURE_SIZE)),
            expected=expected,
        )

    async def test_check_only_reads_metadata_and_prepare_stages_a_private_verified_zip(self):
        data = installer()
        choice, path = await self.fetch(Response(json.dumps([release(data=data)]).encode()))
        self.assertIsNone(path)
        self.assertFalse(self.stage.exists())
        self.assertEqual(self.opener.open.call_count, 1)
        selected, staged = await self.prepare(data)
        self.assertEqual(selected, choice)
        self.assertEqual(staged.read_bytes(), data)
        self.assertEqual(staged.stat().st_mode & 0o077, 0)
        self.assertEqual(
            [call.args[0].full_url for call in self.opener.open.call_args_list],
            [
                updates.RELEASES,
                updates.RELEASES,
                f"{updates.DOWNLOADS}/v{VERSION}/V-Deck-v{VERSION}.zip",
                f"{updates.DOWNLOADS}/v{VERSION}/V-Deck-v{VERSION}.zip.sig",
            ],
        )

    async def test_changed_asset_rejected_before_download(self):
        with self.assertRaises(VDeckError) as error:
            await self.fetch(Response(json.dumps([release()]).encode()), expected=(VERSION, "f" * 64))
        self.assertEqual(error.exception.code, "UPDATE_CHANGED")
        self.assertEqual(self.opener.open.call_count, 1)
        self.assertFalse(self.stage.exists())

    async def test_bad_response_and_rate_limit_have_distinct_errors(self):
        for response, code in (
            (Response(b"not json"), "UPDATE_INVALID"),
            (Response(b"{}"), "UPDATE_INVALID"),
            (
                urllib.error.HTTPError(updates.RELEASES, 403, "", {"X-RateLimit-Remaining": "0"}, None),
                "UPDATE_RATE_LIMIT",
            ),
            (urllib.error.HTTPError(updates.RELEASES, 429, "", {}, None), "UPDATE_RATE_LIMIT"),
            (urllib.error.HTTPError(updates.RELEASES, 404, "", {}, None), "UPDATE_NETWORK"),
            (TimeoutError(), "UPDATE_NETWORK"),
        ):
            with self.subTest(response=response), self.assertRaises(VDeckError) as error:
                await self.fetch(response)
            self.assertEqual(error.exception.code, code)

    async def test_bad_size_and_checksum_leave_no_partial_or_final_file(self):
        data = installer()
        for received in (data[:-1], data + b"x", b"X" + data[1:]):
            with self.subTest(size=len(received)), self.assertRaises(VDeckError) as error:
                await self.prepare(data, received=received)
            self.assertEqual(error.exception.code, "UPDATE_INVALID")
            self.assertEqual(list(self.stage.iterdir()), [])

    async def test_metadata_and_uncompressed_content_have_separate_limits(self):
        with patch.object(updates, "MAX_METADATA", 8), self.assertRaises(VDeckError) as error:
            await self.fetch(Response(b"[]        "))
        self.assertEqual(error.exception.code, "UPDATE_INVALID")
        with patch.object(updates, "MAX_EXTRACTED", 8), self.assertRaises(VDeckError) as error:
            await self.prepare(installer())
        self.assertEqual(error.exception.code, "UPDATE_INVALID")
        self.assertEqual(list(self.stage.iterdir()), [])

    async def test_interrupted_download_cleans_up_temporary_file(self):
        data = installer()
        stream = Response(data)
        stream.read = Mock(side_effect=[data[:100], ConnectionResetError()])
        metadata = json.dumps([release(data=data)]).encode()
        with self.assertRaises(VDeckError) as error:
            await self.fetch(Response(metadata), stream, expected=(VERSION, hashlib.sha256(data).hexdigest()))
        self.assertEqual(error.exception.code, "UPDATE_NETWORK")
        self.assertEqual(list(self.stage.iterdir()), [])

    async def test_cleanup_after_reload_only_removes_update_files(self):
        await self.prepare(installer())
        (self.stage / ".vdeck-abcd1234.part").touch()
        unrelated = self.stage / "keep.zip"
        unrelated.touch()
        updates.clear_staged_updates(self.runtime, logging.getLogger("update-test"))
        self.assertEqual(list(self.stage.iterdir()), [unrelated])

    async def test_even_a_matching_digest_cannot_bypass_archive_checks(self):
        symlink = zipfile.ZipInfo("V-Deck/link")
        symlink.external_attr = stat.S_IFLNK << 16
        for data in (
            b"invalid zip",
            installer(plugin_name="Other"),
            installer(flags="nonroot"),
            installer(version="0.4.0"),
            installer(remote_binary=[{"url": "https://untrusted.invalid"}]),
            installer(extra="../other"),
            installer(extra="V-Deck/../other"),
            installer(extra="Other/plugin.json"),
            installer(extra="V-Deck/bin"),
            installer(extra=symlink),
            installer().replace(b"fixture", b"corrupt", 1),
        ):
            with self.subTest(digest=hashlib.sha256(data).hexdigest()):
                with self.assertRaises(VDeckError) as error:
                    await self.prepare(data)
                self.assertEqual(error.exception.code, "UPDATE_INVALID")
                self.assertEqual(list(self.stage.iterdir()), [])

    async def test_staging_directory_must_be_private_and_not_a_symlink(self):
        self.stage.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(VDeckError) as error:
            await self.prepare(installer())
        self.assertEqual(error.exception.code, "UPDATE_PERMISSIONS")
        self.assertEqual(error.exception.response()["storage_area"], "decky_cache")
        self.assertEqual(self.opener.open.call_count, 1)
        self.assertEqual(list(self.root.iterdir()), [self.runtime])

    async def test_unsafe_cache_owner_or_mode_rejected_before_payload_request(self):
        self.stage.mkdir(mode=0o700)
        with patch.object(os, "geteuid", return_value=os.geteuid() + 1), self.assertRaises(VDeckError) as error:
            await self.prepare(installer())
        self.assertEqual(error.exception.code, "UPDATE_PERMISSIONS")
        self.stage.chmod(0o750)
        with self.assertRaises(VDeckError) as error:
            await self.prepare(installer())
        self.assertEqual(error.exception.code, "UPDATE_PERMISSIONS")
        self.assertEqual(self.opener.open.call_count, 2)
        self.assertEqual(list(self.stage.iterdir()), [])

    async def test_insufficient_space_before_download_and_before_extraction(self):
        for free, area in (([0], "decky_cache"), ([2**30, 4 * updates.MIB - 1], "decky_plugin")):
            with (
                self.subTest(free=free),
                patch("vdeck.updates.shutil.disk_usage", side_effect=[Mock(free=size) for size in free]),
                self.assertRaises(VDeckError) as error,
            ):
                await self.prepare(installer())
            self.assertEqual(error.exception.code, "UPDATE_STORAGE")
            reply = error.exception.response()
            self.assertEqual(reply["storage_area"], area)
            self.assertEqual(reply["needed_mib"], 17)
            self.assertEqual(reply["free_mib"], free[-1] // updates.MIB)
            self.assertEqual(list(self.stage.iterdir()), [])

    async def test_space_threshold_is_byte_exact_and_rounding_is_only_for_display(self):
        required = updates.MIB + updates.RESERVE
        with patch("vdeck.updates.shutil.disk_usage", return_value=Mock(free=required)):
            updates._require_space(self.runtime, updates.MIB, "managed")
            with self.assertRaises(VDeckError) as error:
                updates._require_space(self.runtime, updates.MIB + 1, "managed")
        reply = error.exception.response()
        self.assertEqual((reply["needed_mib"], reply["free_mib"]), (18, 17))

    async def test_quota_permission_and_other_io_failures_are_distinct_and_private(self):
        for number, code in (
            (errno.ENOSPC, "UPDATE_STORAGE"),
            (errno.EDQUOT, "UPDATE_STORAGE"),
            (errno.EPERM, "UPDATE_PERMISSIONS"),
            (errno.EACCES, "UPDATE_PERMISSIONS"),
            (errno.EROFS, "UPDATE_PERMISSIONS"),
            (errno.EIO, "UPDATE_IO"),
        ):
            with (
                self.subTest(number=number),
                patch("vdeck.updates.os.fsync", side_effect=OSError(number, "private detail", str(self.root))),
                self.assertRaises(VDeckError) as error,
            ):
                await self.prepare(installer())
            reply = error.exception.response()
            self.assertEqual(reply["code"], code)
            self.assertEqual(reply["storage_area"], "decky_cache")
            self.assertNotIn("needed_mib", reply)
            self.assertNotIn("free_mib", reply)
            self.assertNotIn(str(self.root), json.dumps(reply))
            self.assertNotIn("private detail", json.dumps(reply))
            self.assertEqual(list(self.stage.iterdir()), [])

    async def test_plugin_probe_failure_does_not_blame_the_download_directory(self):
        with (
            patch("vdeck.updates.shutil.disk_usage", side_effect=[Mock(free=2**30), OSError(errno.EIO, "probe")]),
            self.assertRaises(VDeckError) as error,
        ):
            await self.prepare(installer())
        self.assertEqual(error.exception.code, "UPDATE_IO")
        self.assertEqual(error.exception.response()["storage_area"], "decky_plugin")
        self.assertEqual(list(self.stage.iterdir()), [])
