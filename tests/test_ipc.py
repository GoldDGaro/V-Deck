"""Two independent clients over real local sockets with the simulated Linux VPN host."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import socket
import stat
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import test_runtime_pipeline as pipeline
from vdeck import ipc
from vdeck.atomic import atomic_write_json
from vdeck.ipc import CoreClient, CoreServer


class LocalClients(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.case = pipeline.RuntimePipelineTests()
        await self.case.asyncSetUp()
        self.root = self.case.root
        self.service = self.case.service
        self.path = self.root / "core.sock"
        self.server = CoreServer(self.service, os.geteuid(), self.path)
        # Only the Darwin development host needs a simulated SO_PEERCRED.
        if not hasattr(socket, "SO_PEERCRED"):
            patcher = patch.object(ipc, "_peer_uid", return_value=os.geteuid())
            patcher.start()
            self.addCleanup(patcher.stop)
        await self.server.start()
        self.app = CoreClient(self.path)
        self.deck = CoreClient(self.path)

    async def asyncTearDown(self):
        await self.server.close()
        await self.case.asyncTearDown()

    async def profile(self):
        original = pipeline.FIXTURES / "wireguard.conf"
        checked = await self.app.call("validate_import", "auto", "/missing", str(original))
        self.assertEqual(checked["path"], str(original))
        self.assertEqual(checked["display_name"], "Wireguard")
        imported = await self.app.call("import_connection", checked["protocol"], checked["path"], "Берлин")
        self.assertTrue(imported["success"], imported)
        self.assertEqual(list(self.service.store.runtime.glob("incoming-*")), [])
        return imported["connection"]["id"]

    async def raw(self, data):
        reader, writer = await asyncio.open_unix_connection(str(self.path))
        try:
            writer.write(data)
            await writer.drain()
            return await asyncio.wait_for(ipc._receive(reader), 2)
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_library_and_decky_share_premium_account_and_one_shot_device_selection(self):
        sub = "a" * 32
        owner = "11111111-1111-1111-1111-111111111111"
        target = "22222222-2222-2222-2222-222222222222"
        atomic_write_json(
            self.service.premium._path(sub),
            {
                "id": sub,
                "installation_uuid": owner,
                "api_key": "synthetic-test-api-key",
                "locations": [],
            },
        )
        record = {
            "installation_uuid": target,
            "os_version": "Android 15",
            "source_type": "gateway_account",
            "server_country_code": "de",
        }

        def state(devices):
            return {
                "data": {
                    "active_device_count": len(devices),
                    "max_device_count": 1,
                    "issued_configs": devices,
                    "subscription_end_date": "2099-04-02T00:00:00Z",
                }
            }

        full = state([record])
        with patch.object(self.service.premium, "_request", new_callable=AsyncMock) as gateway:
            gateway.side_effect = [full, full, full, {"data": {}}, state([])]
            for forged in [target, "de", "../" + sub]:
                self.assertEqual(
                    (await self.deck.call("premium_revoke_device", sub, forged))["code"], "CORE_INVALID_REQUEST"
                )
            gateway.assert_not_called()
            listing = await self.app.call("premium_devices", sub)
            self.assertEqual(listing["subscription"]["active_device_count"], 1)
            self.assertNotIn(target, json.dumps(listing))
            self.assertNotIn("synthetic-test-api-key", json.dumps(listing))
            other = await self.deck.call("premium_devices", sub)
            result = await self.deck.call("premium_revoke_device", sub, listing["devices"][0]["token"])
            self.assertTrue(result["success"], result)
            self.assertEqual(result["devices"], [])
            replay = await self.app.call("premium_revoke_device", sub, other["devices"][0]["token"])
            self.assertEqual(replay["code"], "PREMIUM_DEVICE_CHANGED")
            self.assertEqual(
                (await self.app.call("premium_subscriptions"))["subscriptions"][0]["active_device_count"], 0
            )
            self.assertEqual(
                [m.args[0] for m in gateway.call_args_list], ["account_info"] * 3 + ["revoke_config", "account_info"]
            )

    async def test_library_and_decky_share_one_network_session(self):
        profile = await self.profile()
        settings = await self.app.call("update_settings", False, False, "ru", False, "errors")
        self.assertTrue(settings["success"])
        snapshot = await self.deck.call("get_snapshot")
        self.assertEqual(snapshot["settings"]["language"], "ru")
        self.assertEqual(snapshot["connections"][0]["display_name"], "Берлин")
        self.assertNotIn("PrivateKey", json.dumps(snapshot))
        await self.deck.call("favorite_connection", profile, True)
        self.assertTrue((await self.app.call("get_snapshot"))["connections"][0]["favorite"])
        # The manager serializes requests from both sockets, even when both
        # interfaces try to connect the same profile at the same instant.
        a, b = await asyncio.gather(self.app.call("connect", profile), self.deck.call("connect", profile))
        self.assertTrue(a["success"] and b["success"], (a, b))
        self.assertEqual(a["runtime"]["started_at"], b["runtime"]["started_at"])
        self.assertNotIn("process", a["runtime"])
        self.assertEqual([e["kind"] for e in self.service.store.history()].count("connected"), 1)
        del self.app
        self.assertEqual((await self.deck.call("get_snapshot"))["runtime"]["state"], "CONNECTED")
        self.assertTrue((await self.deck.call("disconnect"))["success"])
        again = CoreClient(self.path)
        self.assertEqual((await again.call("get_snapshot"))["runtime"]["state"], "DISCONNECTED")
        self.assertTrue((await self.deck.call("connect", profile))["success"])
        self.assertEqual((await again.call("get_snapshot"))["runtime"]["connection_id"], profile)
        self.assertTrue((await again.call("disconnect"))["success"])
        self.assertEqual((await self.deck.call("get_snapshot"))["runtime"]["state"], "DISCONNECTED")

    async def test_events_reconnect_on_restart_and_stop_on_client_close(self):
        events = asyncio.Queue()
        listener = asyncio.create_task(self.deck.listen(lambda name, data: events.put_nowait((name, data))))

        ready = asyncio.Event()

        class Subscriptions(set):
            def add(self, item):
                super().add(item)
                ready.set()

        self.server._listeners = Subscriptions()
        try:
            await asyncio.wait_for(ready.wait(), 2)
            profile = await self.profile()
            self.assertEqual(await asyncio.wait_for(events.get(), 2), ("state_changed", {}))
            await self.app.call("connect", profile)
            name, data = await asyncio.wait_for(events.get(), 2)
            self.assertEqual((name, data["kind"]), ("vpn_event", "connected"))
            self.assertNotIn(profile, json.dumps(data))
            await self.server.close()
            self.assertFalse(self.path.exists())
            self.assertEqual((await self.app.call("get_snapshot"))["code"], "CORE_UNAVAILABLE")
            ready.clear()
            await self.server.start()
            await asyncio.wait_for(ready.wait(), 4)
            self.assertTrue((await self.app.call("disconnect"))["success"])
            _, data = await asyncio.wait_for(events.get(), 2)
            self.assertEqual(data["kind"], "disconnected")
        finally:
            listener.cancel()
            await asyncio.gather(listener, return_exceptions=True)
        self.assertTrue(listener.cancelled())

    async def test_wire_rejects_unknown_methods_excess_args_invalid_types_and_paths(self):
        for name, args, sizes in [
            ("shutdown", [True], []),
            ("initialize", [], []),
            ("_accessible_import_path", ["/etc/passwd"], []),
            ("prepare_update", ["1", "sha"], []),
            ("download_update", ["1", "sha"], []),
            ("disconnect", [1], []),
            ("get_snapshot", [False], []),
            ("delete_connection", ["../../"], []),
            ("update_settings", [False, False, "ru", True, "nope"], []),
            ("validate_import", ["auto", "/etc/passwd"], [1]),
            ("validate_import", ["auto", ".ovpn", "/root/example.ovpn"], [1]),
            ("premium_import", [".vpn", "/root/private.vpn"], [1]),
            ("premium_select", ["f" * 32, "../"], []),
            ("import_connection", ["wireguard", ".conf"], []),
            ("import_connection", ["wireguard", ".conf"], [ipc.MAX_CONFIG_BYTES + 1]),
            ("validate_import", ["auto", ".ovpn"], [1] * (ipc.MAX_PARTS + 1)),
            ("get_snapshot", [], [1]),
            ([], {}, None),
        ]:
            with self.subTest(method=name, args=args):
                packet = ipc._packet({"method": name, "args": args, "sizes": sizes})
                result = await self.raw(packet)
                self.assertEqual(result["code"], "CORE_INVALID_REQUEST")
                self.assertNotIn("/root/", str(result))
        self.assertTrue((await self.app.call("get_snapshot"))["success"])

    async def test_malformed_frames_are_rejected_and_streams_are_bounded(self):
        for raw in (b"[]", b"{", b"[" * 1200 + b"]" * 1200, b"\xff"):
            packet = struct.pack("!I", len(raw)) + raw
            self.assertEqual((await self.raw(packet))["code"], "CORE_INVALID_REQUEST")
        self.assertEqual((await self.raw(struct.pack("!I", ipc.MAX_REQUEST + 1)))["code"], "CORE_INVALID_REQUEST")
        result = await self.raw(ipc._packet({"v": "vdeck/0", "method": "get_snapshot", "args": [], "sizes": []}))
        self.assertEqual(result["code"], "CORE_INCOMPATIBLE")

    async def test_socket_rejects_foreign_peers_and_unsafe_directory(self):
        info = self.path.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
        self.assertEqual(info.st_uid, os.geteuid())
        with patch.object(ipc, "_peer_uid", return_value=os.geteuid() + 10001):
            self.assertEqual((await self.app.call("get_snapshot"))["code"], "CORE_UNAVAILABLE")
            reader, writer = await asyncio.open_unix_connection(str(self.path))
            try:
                self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")
            finally:
                writer.close()
                await writer.wait_closed()
        with self.assertRaises(OSError):
            await CoreServer(self.service, os.geteuid(), self.path).start()
        self.assertTrue((await self.app.call("get_snapshot"))["success"])
        await self.server.close()
        self.root.chmod(0o770)
        with self.assertRaises(PermissionError):
            await self.server.start()

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid() == 0, "requires the isolated root Linux lab")
    async def test_linux_unprivileged_socket_access_is_per_uid_even_for_shared_group(self):
        import pwd

        owner = pwd.getpwnam("nobody")
        await self.server.close()
        self.root.chmod(0o711)
        self.server = CoreServer(self.service, owner.pw_uid, self.path)
        await self.server.start()
        self.assertEqual(self.path.stat().st_gid, owner.pw_gid)
        # Both processes can open the socket file via its group bits. Only
        # the actual configured user may receive a snapshot from the core.
        child = """
import socket, struct, sys
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(3)
    client.connect(sys.argv[1])
    try:
        body = sys.argv[2].encode()
        client.sendall(struct.pack('!I',len(body))+body)
        print('accepted' if client.recv(4) else 'rejected')
    except ConnectionError:
        print('rejected')
"""
        request = json.dumps({"v": ipc.VERSION, "method": "get_snapshot", "args": [], "sizes": []})
        for uid, expected in [(owner.pw_uid, b"accepted"), (owner.pw_uid + 1, b"rejected")]:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                child,
                str(self.path),
                request,
                user=uid,
                group=owner.pw_gid,
                extra_groups=[],
                stdout=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(stdout.strip(), expected)

    async def test_root_client_will_not_read_user_paths_in_managed_mode(self):
        with patch.object(ipc.os, "geteuid", return_value=0), patch.object(ipc, "pack_import") as read:
            result = await CoreClient().call("validate_import", "auto", "/tmp/profile.conf")
            self.assertEqual(result["code"], "CORE_INCOMPATIBLE")
            read.assert_not_called()

    async def test_client_source_is_not_a_server_path_and_staging_is_private(self):
        original = self.service.validate_import

        async def validate(protocol, path):
            source = Path(path)
            self.assertEqual(source.parent.parent, self.service.store.runtime)
            self.assertEqual(source.name, "profile.conf")
            self.assertEqual(stat.S_IMODE(source.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(source.parent.stat().st_mode), 0o700)
            return await original(protocol, path)

        source = self.root / "private-city.conf"
        source.write_bytes((pipeline.FIXTURES / "wireguard.conf").read_bytes())
        with patch.object(self.service, "validate_import", side_effect=validate):
            result = await self.deck.call("validate_import", "auto", str(source))
        self.assertEqual(result["path"], str(source))
        self.assertEqual(result["display_name"], "Private City")
        self.assertEqual(list(self.service.store.runtime.glob("incoming-*")), [])
        source.write_bytes(b"bad")
        self.assertFalse((await self.app.call("validate_import", "auto", str(source)))["success"])
        self.assertEqual(list(self.service.store.runtime.glob("incoming-*")), [])

    async def test_client_rejects_unsafe_or_unbounded_inputs(self):
        path = self.root / "a.conf"
        path.symlink_to(pipeline.FIXTURES / "wireguard.conf")
        self.assertFalse((await self.app.call("validate_import", "auto", str(path)))["success"])
        path.unlink()
        os.mkfifo(path)
        self.assertFalse((await self.app.call("validate_import", "auto", str(path)))["success"])
        path.unlink()
        path.touch()
        self.assertEqual((await self.app.call("validate_import", "auto", str(path)))["code"], "CONFIG_EMPTY")
        with path.open("wb") as stream:
            stream.truncate(ipc.MAX_CONFIG_BYTES + 1)
        self.assertEqual((await self.app.call("validate_import", "auto", str(path)))["code"], "CONFIG_TOO_LARGE")

    async def test_openvpn_material_is_sent_by_value_and_revalidated_in_service(self):
        source = self.root / "london.ovpn"
        folder = self.root / "local"
        folder.mkdir()
        (folder / "ca.crt").write_bytes(b"local material")
        source.write_text("client\nremote example.invalid 443\nca local/ca.crt\n")
        imported = await self.deck.call("import_connection", "openvpn", str(source))
        self.assertTrue(imported["success"], imported)
        self.assertEqual(imported["connection"]["display_name"], "London")
        profile = self.service.store.connection_dir(imported["connection"]["id"])
        self.assertEqual((profile / "files/asset-1").read_bytes(), b"local material")
        self.assertIn("ca files/asset-1", (profile / "config").read_text())
        for raw in (b"ca /etc/passwd", b"ca ../profile", b"ca profile.ovpn", b"ca asset-1\nca asset-1"):
            packet = ipc._packet({"method": "validate_import", "args": ["auto", ".ovpn"], "sizes": [len(raw), 1]})
            self.assertEqual((await self.raw(packet + raw + b"X"))["code"], "CONFIG_UNSAFE_PATH")
        self.assertEqual(list(self.service.store.runtime.glob("incoming-*")), [])

    async def test_premium_subscription_shared_without_api_key(self):
        path = self.root / "my.vpn"
        secret = "synthetic-subscription-secret"
        data = {
            "auth_data": {"api_key": secret},
            "api_config": {"service_type": "premium", "service_protocol": "awg", "user_country_code": "RU"},
        }
        path.write_text("vpn://" + base64.urlsafe_b64encode(json.dumps(data).encode()).decode())
        account = {
            "data": {
                "available_countries": [
                    {"server_country_code": "de", "server_country_name": "Berlin", "available_protocols": ["awg"]},
                ]
            }
        }
        self.service.premium._request = AsyncMock(return_value=account)
        added = await self.app.call("premium_import", str(path), "")
        self.assertTrue(added["success"], added)
        subscription = added["subscription"]["id"]
        result = await self.deck.call("premium_favorite", subscription, "de", True)
        self.assertTrue(result["success"], result)
        visible = await self.app.call("premium_subscriptions")
        self.assertEqual(visible["subscriptions"][0]["favorites"], ["de"])
        self.assertNotIn(secret, json.dumps([added, result, visible]))
        self.assertEqual(list(self.service.store.runtime.glob("incoming-*")), [])

    async def test_export_delivers_report_to_desktop_without_root_owned_destination(self):
        profile = await self.profile()
        report = self.service.store.reports / "diagnostics.json"
        report.write_text('{"public":"ok"}')
        with (
            patch.object(self.service.diagnostics, "export", return_value=report),
            patch.object(Path, "home", return_value=self.root),
        ):
            result = await self.deck.call("export_diagnostics", profile, "3.3.1")
        destination = Path(result["path"])
        self.assertFalse(report.exists())
        self.assertEqual(destination.parent, self.root / "Downloads")
        self.assertEqual(destination.read_text(), '{"public":"ok"}')
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)
