"""Exercise Decky's real entry point against the same service as the library."""

from __future__ import annotations

import asyncio
import importlib.util
import os
import socket
import sys
import unittest
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import test_runtime_pipeline as pipeline
from vdeck import ipc
from vdeck.core import managed_installation


class SharedDeckyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.case = pipeline.RuntimePipelineTests()
        await self.case.asyncSetUp()
        self.addAsyncCleanup(self.case.asyncTearDown)
        root = self.case.root
        self.socket = root / "core.sock"
        self.library = ipc.CoreClient(self.socket)
        self.core = ipc.CoreServer(self.case.service, os.geteuid(), self.socket)
        self.addAsyncCleanup(self.core.close)
        if not hasattr(socket, "SO_PEERCRED"):
            peer = patch.object(ipc, "_peer_uid", return_value=os.geteuid())
            peer.start()
            self.addCleanup(peer.stop)

        self.received = asyncio.Queue()

        async def receive(name, data):
            self.received.put_nowait((name, data))

        self.host = SimpleNamespace(DECKY_PLUGIN_DIR=str(root), logger=Mock(), emit=AsyncMock(side_effect=receive))
        spec = importlib.util.spec_from_file_location("test_vdeck_entrypoint", pipeline.PROJECT / "main.py")
        self.module = importlib.util.module_from_spec(spec)
        # Don't leak Decky's import or its plugin search path to other tests.
        with patch.dict(sys.modules, decky=self.host), patch.object(sys, "path", list(sys.path)):
            spec.loader.exec_module(self.module)

        self.marker = root / "managed-client"
        self.installation = root / "installation.json"
        self.module.managed_installation = partial(managed_installation, self.installation)
        self.module.os = SimpleNamespace(geteuid=Mock(return_value=1000))
        self.module.CoreClient = lambda: ipc.CoreClient(self.socket)
        self.module.claim_engine = Mock(side_effect=AssertionError("a managed client must not claim the engine"))
        self.module.VDeckService = Mock(side_effect=AssertionError("a managed client must not start a local VPN"))
        self.plugin = self.module.Plugin()
        self.addAsyncCleanup(self.unload)

    async def unload(self):
        if self.plugin._listener:
            await self.plugin._unload()

    async def test_unload_during_subscription_handshake(self):
        self.marker.touch()
        await self.core.start()
        for _ in range(6):
            await self.plugin._main()
            self.assertTrue((await self.plugin.get_snapshot())["success"])
            closing = asyncio.create_task(self.plugin._unload())
            done, _ = await asyncio.wait({closing}, timeout=1)
            if not done:
                closing.cancel()
                await asyncio.gather(closing, return_exceptions=True)
                self.fail("Decky unload blocked while subscribing")
            closing.result()

    async def test_missing_service_never_falls_back_to_local_engine(self):
        for marker, uid in [(self.marker, 0), (self.installation, 0), (None, 1000)]:
            with self.subTest(marker=marker, uid=uid):
                if marker:
                    marker.write_text('{"library":true, "decky":true}')
                self.module.os.geteuid.return_value = uid
                await self.plugin._main()
                result = await self.plugin.get_snapshot()
                self.assertTrue(result["managed"])
                self.assertFalse(result["success"])
                self.assertEqual(result["code"], "CORE_UNAVAILABLE")
                self.assertFalse(hasattr(self.plugin, "service"))
                self.assertIsNone(self.plugin._owner)
                self.assertEqual((await self.plugin.disconnect())["code"], "CORE_UNAVAILABLE")
                await self.plugin._uninstall()
                await self.plugin._unload()
                self.assertIsNone(self.plugin._listener)
                if marker:
                    marker.unlink()
        self.module.claim_engine.assert_not_called()
        self.module.VDeckService.assert_not_called()

    async def test_library_handoff_and_decky_reload_preserve_tunnel_and_events(self):
        subscribed = asyncio.Event()
        detached = asyncio.Event()

        class Subscribers(set):
            def add(self, item):
                super().add(item)
                subscribed.set()

            def discard(self, item):
                if item in self:
                    super().discard(item)
                    detached.set()

        self.core._listeners = Subscribers()
        self.marker.touch()
        await self.core.start()
        profile = await self.library.call("import_connection", "wireguard", str(pipeline.FIXTURES / "wireguard.conf"))
        self.assertTrue(profile["success"], profile)
        identity = profile["connection"]["id"]
        await self.plugin._main()
        await asyncio.wait_for(subscribed.wait(), 2)
        connected = await self.library.call("connect", identity)
        self.assertTrue(connected["success"], connected)
        name, data = await asyncio.wait_for(self.received.get(), 2)
        self.assertEqual((name, data["kind"]), ("vpn_event", "connected"))
        snapshot = await self.plugin.get_snapshot()
        self.assertTrue(snapshot["managed"])
        self.assertEqual(snapshot["runtime"]["state"], "CONNECTED")
        self.assertEqual(snapshot["runtime"]["connection_id"], identity)
        self.assertEqual(snapshot["runtime"]["started_at"], connected["runtime"]["started_at"])
        self.assertTrue((await self.plugin.disconnect())["success"])
        self.assertEqual((await self.library.call("get_snapshot"))["runtime"]["state"], "DISCONNECTED")
        self.assertTrue((await self.plugin.connect(identity))["success"])
        before = await self.library.call("get_snapshot")
        self.assertEqual(before["runtime"]["state"], "CONNECTED")
        await self.plugin._unload()
        await asyncio.wait_for(detached.wait(), 2)
        await self.plugin._uninstall()
        after = await self.library.call("get_snapshot")
        self.assertEqual(after["runtime"]["state"], "CONNECTED")
        self.assertEqual(after["runtime"]["started_at"], before["runtime"]["started_at"])
        self.assertEqual(after["events"], before["events"])
        self.assertEqual(after["connections"], before["connections"])
        self.assertFalse(self.plugin._events)
        self.assertIsNone(self.plugin._listener)

        self.received = asyncio.Queue()
        self.host.emit.reset_mock()
        subscribed.clear()
        await self.plugin._main()
        await asyncio.wait_for(subscribed.wait(), 2)
        self.assertEqual(len(self.core._listeners), 1)
        self.assertEqual((await self.plugin.get_snapshot())["runtime"]["connection_id"], identity)
        self.assertTrue((await self.library.call("disconnect"))["success"])
        name, data = await asyncio.wait_for(self.received.get(), 2)
        self.assertEqual((name, data["kind"]), ("vpn_event", "disconnected"))
        self.assertEqual((await self.plugin.get_snapshot())["runtime"]["state"], "DISCONNECTED")
        forwarded = [call for call in self.host.emit.await_args_list if call.args[0] == "vpn_event"]
        self.assertEqual(len(forwarded), 1)
        self.module.claim_engine.assert_not_called()
        self.module.VDeckService.assert_not_called()
