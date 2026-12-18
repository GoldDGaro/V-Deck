"""Synthetic subscription/API flow through the existing AWG runtime pipeline."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import unittest
import zlib
from unittest.mock import AsyncMock, Mock, patch

import test_runtime_pipeline as pipeline
from test_first_release import native_vpn
from vdeck.atomic import atomic_write_json
from vdeck.errors import VDeckError
from vdeck.network import NetworkInspector
from vdeck.premium import PremiumManager


class PremiumTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.case = pipeline.RuntimePipelineTests()
        await self.case.asyncSetUp()
        self.service = self.case.service
        self.premium = self.service.premium
        self.source = self.case.root / "subscription.vpn"
        value = {
            "auth_data": {"api_key": "synthetic-subscription-secret"},
            "api_config": {"service_type": "premium", "service_protocol": "awg", "user_country_code": "RU"},
        }
        self.source.write_text("vpn://" + base64.urlsafe_b64encode(json.dumps(value).encode()).decode())
        self.api = AsyncMock(side_effect=self.response)
        self.premium._request = self.api

    async def asyncTearDown(self):
        await self.case.asyncTearDown()

    async def response(self, operation, value, country=""):
        if operation == "account_info":
            return {
                "data": {
                    "available_countries": [
                        {"server_country_code": code, "server_country_name": code, "available_protocols": ["awg"]}
                        for code in ("DE", "NL")
                    ],
                    "private_account_field": "must-not-leave-backend",
                }
            }
        text = (pipeline.FIXTURES / "awg31.conf").read_text()
        return {"data": {"config": native_vpn(text)}, "private_key": "A" * 43 + "="}

    async def imported(self):
        response = await self.service.premium_import(str(self.source))
        self.assertTrue(response["success"], response)
        self.assertNotIn("synthetic-subscription-secret", json.dumps(response))
        self.assertNotIn("private_account_field", json.dumps(response))
        return response["subscription"]["id"]

    async def selected(self):
        subscription = await self.imported()
        selected = await self.service.premium_select(subscription, "DE")
        self.assertTrue(selected["success"], selected)
        return subscription, selected["connection"]["id"]

    async def test_profile_only_delete_detaches_config_and_preserves_key(self):
        subscription, connection = await self.selected()
        self.assertTrue((await self.service.delete_connection(connection))["success"])
        record = self.premium._load(subscription)
        self.assertNotIn("vpn", record)
        self.assertNotIn("expires_at", record)
        self.assertIsNone(record["connection_id"])
        self.assertIsNone(record["country"])
        self.assertIn("api_key", record)
        self.assertEqual(self.service.store.list(), [])
        self.assertTrue((await self.service.premium_select(subscription, "NL"))["success"])

    async def test_forget_subscription_is_local_and_requires_disconnect(self):
        subscription, connection = await self.selected()
        await self.service.connect(connection)
        result = await self.service.premium_forget(subscription)
        self.assertEqual(result["code"], "PREMIUM_DISCONNECT_REQUIRED")
        await self.service.disconnect()
        self.api.reset_mock()
        self.assertTrue((await self.service.premium_forget(subscription))["success"])
        self.assertEqual(self.service.store.list(), [])
        self.assertEqual(self.premium.subscriptions(), [])
        self.assertIsNone(self.service.store.load_state().last_active_connection_id)
        self.api.assert_not_called()

    async def test_country_change_archives_latency_and_favorites_are_local(self):
        subscription, connection = await self.selected()
        profile = self.service.store.get(connection)
        profile.last_ping_ms = 31
        profile.last_ping_at = "2026-10-01T10:30:00+00:00"
        self.service.store.update_metadata(profile)
        self.api.reset_mock()
        response = await self.service.premium_favorite(subscription, "NL", True)
        self.assertEqual(response["subscription"]["favorites"], ["NL"])
        self.api.assert_not_called()
        self.assertTrue((await self.service.premium_select(subscription, "NL"))["success"])
        self.assertEqual(self.premium.subscriptions()[0]["latencies"]["DE"]["ms"], 31)
        self.assertIsNone(self.service.store.get(connection).last_ping_ms)

    async def test_subscription_locations_connect_disconnect(self):
        subscription, connection = await self.selected()
        for _ in range(2):
            started = await self.service.connect(connection)
            self.assertTrue(started["success"], started)
            self.assertEqual(started["runtime"]["state"], "CONNECTED")
            self.assertTrue((await self.service.disconnect())["success"])
            self.assertFalse(self.case.system.routes)
            self.assertFalse(self.case.system.tun)
        snapshot = await self.service.get_snapshot()
        self.assertEqual(len(snapshot["connections"]), 1)
        self.assertEqual(snapshot["connections"][0]["premium_id"], subscription)
        self.assertNotIn("synthetic-subscription-secret", json.dumps(snapshot))
        self.assertEqual(sum(call.args[0] == "config" for call in self.api.call_args_list), 1)

    async def test_switch_country_reuses_profile_and_device(self):
        subscription, connection = await self.selected()
        previous = self.premium._load(subscription)["installation_uuid"]
        result = await self.service.premium_select(subscription, "NL")
        self.assertTrue(result["success"], result)
        self.assertEqual(result["connection"]["id"], connection)
        self.assertEqual(result["connection"]["premium_country"], "NL")
        self.assertEqual(self.premium._load(subscription)["installation_uuid"], previous)
        self.assertEqual(len(self.service.store.list()), 1)

    async def test_premium_connects_with_backup_probe_without_new_config_issuance(self):
        _, connection = await self.selected()
        self.case.system.probe_rc = 1
        self.case.inspector.tcp_probe.side_effect = lambda interface, target: target == "8.8.8.8"
        result = await self.service.connect(connection)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["runtime"]["state"], "CONNECTED")
        self.assertEqual(sum(call.args[0] == "config" for call in self.api.call_args_list), 1)
        self.assertTrue((await self.service.disconnect())["success"])
        self.assertFalse(self.case.system.routes)
        self.assertFalse(self.case.system.tun)

    async def test_premium_dns_retry_and_exhaustion_keep_startup_strict_and_cleanup_complete(self):
        _, connection = await self.selected()
        inspector = self.case.inspector
        inspector.dns_probe = NetworkInspector.dns_probe.__get__(inspector)
        for ks in (False, True):
            state = self.service.store.load_state()
            state.kill_switch = ks
            self.service.store.save_state(state)
            for succeeds in (True, False):
                with self.subTest(ks=ks, succeeds=succeeds):

                    async def attempt(interface, server, number, succeeds=succeeds):
                        self.assertEqual((await inspector.route_to(server))[1], interface)
                        return succeeds and number == 2

                    with patch.object(inspector, "_dns_attempt", AsyncMock(side_effect=attempt)) as probe:
                        result = await self.service.connect(connection)
                    self.assertEqual(result["success"], succeeds, result)
                    if succeeds:
                        self.assertEqual(result["runtime"]["state"], "CONNECTED")
                    else:
                        self.assertEqual(result["code"], "DNS_PROBE_FAILED")
                    self.assertEqual({call.args[2] for call in probe.await_args_list}, {1, 2})
                    self.assertTrue((await self.service.disconnect())["success"])
                    self.assertFalse(self.case.system.routes)
                    self.assertFalse(self.case.system.tun)
                    self.assertFalse(self.case.system.tables)
                    self.assertTrue(self.case.system.live[99999])  # unrelated process
                    self.assertFalse(any(alive for pid, alive in self.case.system.live.items() if pid != 99999))
                    self.assertTrue((self.service.store.connection_dir(connection) / "config").exists())
        self.assertEqual(sum(call.args[0] == "config" for call in self.api.call_args_list), 1)

    async def test_connected_switch_rejected_without_api_mutation(self):
        subscription, connection = await self.selected()
        self.assertTrue((await self.service.connect(connection))["success"])
        self.api.reset_mock()
        result = await self.service.premium_select(subscription, "NL")
        self.assertEqual(result["code"], "PREMIUM_DISCONNECT_REQUIRED")
        self.api.assert_not_called()
        await self.service.disconnect()

    async def test_failed_api_preserves_profile_and_old_generation(self):
        subscription, connection = await self.selected()
        previous = self.premium._path(subscription).read_bytes()
        self.api.side_effect = VDeckError("PREMIUM_NETWORK_FAILED", "API unavailable")
        result = await self.service.premium_select(subscription, "NL")
        self.assertEqual(result["code"], "PREMIUM_NETWORK_FAILED")
        self.assertEqual(self.premium._path(subscription).read_bytes(), previous)
        self.assertEqual(self.service.store.get(connection).premium_country, "DE")

    async def test_reimport_deduplicates_and_retains_device_identity(self):
        subscription = await self.imported()
        first = self.premium._load(subscription)
        self.assertEqual(await self.imported(), subscription)
        self.assertEqual(self.premium._load(subscription)["installation_uuid"], first["installation_uuid"])
        self.assertEqual(len(self.premium.subscriptions()), 1)

    async def test_subscription_qt_size_prefix_is_hint_not_integrity_check(self):
        raw = base64.urlsafe_b64decode(self.source.read_text().removeprefix("vpn://"))
        for declared in (0, len(raw) - 7, len(raw) + 10, 0xFFFFFFFF):
            with self.subTest(declared=declared):
                packed = declared.to_bytes(4, "big") + zlib.compress(raw)
                self.source.write_text("vpn://" + base64.urlsafe_b64encode(packed).decode())
                await self.imported()

    async def test_invalid_country_does_not_request_config(self):
        subscription = await self.imported()
        self.api.reset_mock()
        result = await self.service.premium_select(subscription, "../other")
        self.assertEqual(result["code"], "PREMIUM_LOCATION_INVALID")
        self.api.assert_not_called()

    async def test_expired_generation_refreshes_on_connect(self):
        subscription, connection = await self.selected()
        value = self.premium._load(subscription)
        value["expires_at"] = "2000-01-01T00:00:00+00:00"
        atomic_write_json(self.premium._path(subscription), value)
        self.api.reset_mock()
        self.assertTrue((await self.service.connect(connection))["success"])
        self.api.assert_awaited_once()
        await self.service.disconnect()

    async def test_recovery_uses_cached_generation_with_kill_switch(self):
        subscription, connection = await self.selected()
        settings = self.service.store.load_state()
        settings.kill_switch = True
        self.service.store.save_state(settings)
        self.assertTrue((await self.service.connect(connection))["success"])
        value = self.premium._load(subscription)
        value["expires_at"] = "2000-01-01T00:00:00+00:00"
        atomic_write_json(self.premium._path(subscription), value)
        self.api.reset_mock()
        await self.service.manager._recover(connection)
        self.api.assert_not_called()
        self.assertEqual(self.service.store.load_runtime().state, "CONNECTED")
        await self.service.disconnect()
        self.assertFalse(self.case.system.tables.get("vdeck"))

    async def test_materialize_repairs_interrupted_derived_write(self):
        _, connection = await self.selected()
        directory = self.service.store.connection_dir(connection)
        (directory / "config").write_text("interrupted")
        (directory / "runtime-info.json").write_text("{}")
        self.assertTrue((await self.service.connect(connection))["success"])
        self.assertIn("[Interface]", (directory / "config").read_text())
        await self.service.disconnect()

    async def test_transport_logging_allowlists_fields_without_secrets(self):
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        self.service.logger.addHandler(handler)
        try:
            self.premium._log_attempts(
                "account_info",
                {
                    "attempts": [
                        {
                            "route": "direct",
                            "host": "gw.amnezia.org",
                            "stage": "TLS",
                            "code": "PREMIUM_TLS_TIMEOUT",
                            "elapsed_ms": 7001,
                            "tls_ms": 7000,
                            "written": False,
                            "body": "secret-payload",
                            "api_key": "secret-key",
                            "error": "secret-error",
                        },
                        {"host": "host\nsecret-key", "elapsed_ms": "secret-key", "stage": ["secret-key"]},
                    ]
                },
            )
        finally:
            self.service.logger.removeHandler(handler)
            handler.close()
        text = output.getvalue()
        self.assertIn("PREMIUM_TLS_TIMEOUT", text)
        self.assertIn("7000", text)
        self.assertNotIn("secret", text)

    async def test_helper_timeout_kills_process_and_reports_distinct_code(self):
        self.premium.binaries = Mock(path=lambda _: self.case.root / "premium-api")
        process = Mock(returncode=None, communicate=AsyncMock(side_effect=asyncio.TimeoutError), wait=AsyncMock())
        value = {
            "id": "a" * 32,
            "installation_uuid": "test",
            "service_type": "premium",
            "user_country_code": "RU",
            "api_key": "test-only",
        }
        with (
            patch("vdeck.premium.asyncio.create_subprocess_exec", AsyncMock(return_value=process)),
            self.assertRaises(VDeckError) as raised,
        ):
            await PremiumManager._request(self.premium, "account_info", value)
        self.assertEqual(raised.exception.code, "PREMIUM_HELPER_TIMEOUT")
        process.kill.assert_called_once()
        process.wait.assert_awaited_once()

    async def test_transport_failure_code_and_trace_survive_rpc(self):
        self.premium.binaries = Mock(path=lambda _: self.case.root / "premium-api")
        output = {
            "code": "PREMIUM_TLS_TIMEOUT",
            "attempts": [
                {
                    "route": "direct",
                    "host": "gw.amnezia.org",
                    "stage": "TLS",
                    "code": "PREMIUM_TLS_TIMEOUT",
                    "tls_ms": 7000,
                }
            ],
        }
        process = Mock(returncode=0, communicate=AsyncMock(return_value=(json.dumps(output).encode(), None)))
        del self.premium._request
        with patch("vdeck.premium.asyncio.create_subprocess_exec", AsyncMock(return_value=process)):
            response = await self.service.premium_import(str(self.source))
        self.assertEqual(response["code"], "PREMIUM_TLS_TIMEOUT")
        self.assertNotIn("synthetic-subscription-secret", json.dumps(response))

    def account(self, *devices, used=7, end="2099-09-15T00:00:00Z"):
        return {
            "data": {
                "active_device_count": used,
                "max_device_count": 7,
                "subscription_end_date": end,
                "issued_configs": [*devices, {"source_type": "native", "config": "not-public"}],
                "available_countries": [
                    {"server_country_code": "de", "server_country_name": "Germany", "available_protocols": ["awg"]}
                ],
            }
        }

    def other(self, **extra):
        return {
            "installation_uuid": "abcdefab-4444-4444-8888-010203040506",
            "os_version": "Android 15",
            "source_type": "gateway_account",
            "server_country_code": "de",
            "last_downloaded": "2026-03-01T11:00:00+03:00",
            "secret": "never-show-this",
            **extra,
        }

    async def test_account_uses_subscription_not_config_lifetime_and_legacy_is_unknown(self):
        sub, _ = await self.selected()
        old = (await self.service.premium_subscriptions())["subscriptions"][0]
        self.assertTrue(old["expires_at"])
        self.assertEqual(old["subscription_status"], "unknown")
        self.assertIsNone(old["subscription_end_date"])
        self.api.side_effect = [self.account(self.other(), end="2099-09-15T02:00:00.00000+02:00")]
        result = (await self.service.premium_locations(sub))["subscription"]
        self.assertEqual(result["subscription_status"], "active")
        self.assertEqual(result["subscription_end_date"], "2099-09-15T00:00:00+00:00")
        self.assertEqual(result["expires_at"], old["expires_at"])
        self.assertEqual((result["active_device_count"], result["max_device_count"]), (7, 7))
        self.assertFalse(result["account_stale"])
        self.api.reset_mock()
        self.assertEqual((await self.service.premium_subscriptions())["subscriptions"], [result])
        self.api.assert_not_called()
        self.api.side_effect = [VDeckError("PREMIUM_NETWORK_FAILED", "offline")]
        self.assertFalse((await self.service.premium_locations(sub))["success"])
        stale = self.premium.subscriptions()[0]
        self.assertTrue(stale["account_stale"])
        self.assertEqual(stale["subscription_end_date"], result["subscription_end_date"])

    async def test_expiration_unknown_counts_and_missing_countries_are_not_invented(self):
        sub = await self.imported()
        empty = self.account(used=False, end="not-a-date")
        empty["data"].update(available_countries=[], max_device_count=-1)
        self.api.side_effect = [self.account(used=0, end="2000-01-01"), empty, {"data": {}}]
        expired = (await self.service.premium_locations(sub))["subscription"]
        self.assertEqual(expired["subscription_status"], "expired")
        self.assertEqual(expired["active_device_count"], 0)
        result = (await self.service.premium_locations(sub))["subscription"]
        self.assertEqual(result["subscription_status"], "unknown")
        self.assertIsNone(result["subscription_end_date"])
        self.assertIsNone(result["max_device_count"])
        self.assertIsNone(result["active_device_count"])
        self.assertEqual(result["locations"], [])
        self.assertEqual((await self.service.premium_locations(sub))["code"], "PREMIUM_RESPONSE_INVALID")

    async def test_slots_full_before_config_import_then_revoke_one_and_retry_selection(self):
        sub = await self.imported()
        owner = self.premium._load(sub)["installation_uuid"]
        other = self.other()
        self.api.reset_mock()
        self.api.side_effect = [
            VDeckError("PREMIUM_DEVICE_LIMIT", "full"),
            self.account(other),
            self.account(other),
            {"data": {}},
            self.account(used=6),
        ]
        self.assertEqual((await self.service.premium_select(sub, "DE"))["code"], "PREMIUM_DEVICE_LIMIT")
        self.assertFalse(self.service.store.list())
        result = await self.service.premium_devices(sub)
        self.assertEqual(len(result["devices"]), 1)
        self.assertEqual(result["subscription"]["active_device_count"], 7)
        device = result["devices"][0]
        self.assertTrue(device["can_revoke"])
        self.assertFalse(device["current"])
        self.assertEqual(device["label"], "040506")
        self.assertEqual(device["last_downloaded"], "2026-03-01T08:00:00+00:00")
        stored = self.premium._path(sub).read_text()
        for secret in (other["installation_uuid"], "never-show-this", "issued_configs", "not-public", "Android 15"):
            self.assertNotIn(secret, stored)
        for secret in (
            owner,
            other["installation_uuid"],
            "synthetic-subscription-secret",
            "never-show-this",
            "not-public",
        ):
            self.assertNotIn(secret, json.dumps(result))
        token = device["token"]
        result = await self.service.premium_revoke_device(sub, token)
        self.assertEqual(result["devices"], [])
        self.assertEqual(result["subscription"]["active_device_count"], 6)
        self.assertEqual(self.premium._load(sub)["installation_uuid"], owner)
        self.assertEqual(
            [c.args[0] for c in self.api.call_args_list],
            ["config", "account_info", "account_info", "revoke_config", "account_info"],
        )
        target = self.api.call_args_list[3].args
        self.assertEqual((target[1]["installation_uuid"], target[2]), (other["installation_uuid"], "de"))
        self.assertEqual((await self.service.premium_revoke_device(sub, token))["code"], "PREMIUM_DEVICE_CHANGED")
        self.api.side_effect = self.response
        self.assertTrue((await self.service.premium_select(sub, "de"))["success"])

    async def test_current_installation_and_ambiguous_devices_cannot_be_removed(self):
        sub = await self.imported()
        this = self.other(installation_uuid=self.premium._load(sub)["installation_uuid"].upper())
        self.api.side_effect = [self.account(this, self.other(), self.other(server_country_code="es"))]
        devices = (await self.service.premium_devices(sub))["devices"]
        self.assertTrue(devices[0]["current"])
        self.api.reset_mock()
        for device in devices:
            self.assertFalse(device["can_revoke"])
            self.assertEqual(
                (await self.service.premium_revoke_device(sub, device["token"]))["code"], "PREMIUM_DEVICE_PROTECTED"
            )
        self.api.assert_not_called()

    async def test_recheck_rejects_device_changed_since_click(self):
        sub = await self.imported()
        for changed in ([], [self.other(server_country_code="us")], [self.other(last_downloaded="2099-05-05")]):
            self.api.reset_mock()
            self.api.side_effect = [self.account(self.other()), self.account(*changed)]
            device = (await self.service.premium_devices(sub))["devices"][0]
            failed = await self.service.premium_revoke_device(sub, device["token"])
            self.assertEqual(failed["code"], "PREMIUM_DEVICE_CHANGED")
            self.assertEqual([c.args[0] for c in self.api.call_args_list], ["account_info", "account_info"])

    async def test_no_repeat_or_false_success_on_uncertain_unlink(self):
        sub = await self.imported()
        listing = self.account(self.other())
        for steps in (
            [VDeckError("PREMIUM_HELPER_TIMEOUT", "timeout")],
            [{"data": {}}, VDeckError("PREMIUM_NETWORK_FAILED", "offline")],
            [{"data": {}}, listing],
            [{"data": {}}, self.account(self.other(source_type="unknown"))],
            [{"data": {}}, {"data": {"available_countries": listing["data"]["available_countries"]}}],
        ):
            self.api.reset_mock()
            self.api.side_effect = [listing, listing, *steps]
            token = (await self.service.premium_devices(sub))["devices"][0]["token"]
            failed = await self.service.premium_revoke_device(sub, token)
            self.assertEqual(failed["code"], "PREMIUM_REQUEST_UNCERTAIN")
            self.assertEqual((await self.service.premium_revoke_device(sub, token))["code"], "PREMIUM_DEVICE_CHANGED")
            self.assertEqual(sum(c.args[0] == "revoke_config" for c in self.api.call_args_list), 1)

    async def test_expired_tokens_and_cross_account_targets_never_touch_gateway(self):
        sub = await self.imported()
        self.api.side_effect = [self.account(self.other())]
        with patch("vdeck.premium_account.time.monotonic", return_value=100):
            token = (await self.service.premium_devices(sub))["devices"][0]["token"]
        self.api.reset_mock()
        self.assertEqual((await self.service.premium_revoke_device("a" * 32, token))["code"], "PREMIUM_DEVICE_CHANGED")
        with patch("vdeck.premium_account.time.monotonic", return_value=410):
            self.assertEqual((await self.service.premium_revoke_device(sub, token))["code"], "PREMIUM_DEVICE_CHANGED")
        self.api.assert_not_called()

    async def test_simultaneous_clients_revoke_once_and_vpn_lock_is_free(self):
        sub, connection = await self.selected()
        self.assertTrue((await self.service.connect(connection))["success"])
        self.api.side_effect = [self.account(self.other())]
        token = (await self.service.premium_devices(sub))["devices"][0]["token"]
        entered, proceed = asyncio.Event(), asyncio.Event()

        async def wait_for_api(op, value, country=""):
            if op == "revoke_config":
                entered.set()
                await proceed.wait()
                return {"data": {}}
            return self.account() if entered.is_set() else self.account(self.other())

        self.api.side_effect = wait_for_api
        first = asyncio.create_task(self.service.premium_revoke_device(sub, token))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            self.assertFalse(self.service.manager.lock.locked())
            self.assertEqual((await self.service.premium_revoke_device(sub, token))["code"], "OPERATION_IN_PROGRESS")
            self.assertEqual((await self.service.premium_forget(sub))["code"], "OPERATION_IN_PROGRESS")
            self.assertTrue((await self.service.disconnect())["success"])
        finally:
            proceed.set()
        self.assertTrue((await first)["success"])

    async def test_reimport_does_not_hold_vpn_lock_or_reset_parallel_changes(self):
        sub = await self.imported()
        original = self.premium._load(sub)

        async def change_during_read(*_):
            self.assertFalse(self.service.manager.lock.locked())
            self.assertTrue((await self.service.premium_favorite(sub, "DE", True))["success"])
            return self.account()

        self.api.side_effect = change_during_read
        result = await self.service.premium_import(str(self.source))
        self.assertTrue(result["success"], result)
        self.assertEqual(result["subscription"]["favorites"], ["DE"])
        self.assertEqual(original["installation_uuid"], self.premium._load(sub)["installation_uuid"])

    async def test_exact_gateway_payload_without_keys_in_rpc(self):
        sub = await self.imported()
        value = self.premium._load(sub)
        self.premium.binaries = Mock(path=lambda _: self.case.root / "premium-api")
        process = Mock(returncode=0, communicate=AsyncMock(return_value=(b'{"code":"OK","data":{}}', None)))
        with patch("vdeck.premium.asyncio.create_subprocess_exec", AsyncMock(return_value=process)):
            await PremiumManager._request(self.premium, "account_info", value)
            envelope = json.loads(process.communicate.await_args.args[0])
            payload = envelope["payload"]
            self.assertNotIn("service_protocol", payload)
            self.assertEqual(payload["cli_version"], payload["app_version"])
            target = self.other()["installation_uuid"]
            await PremiumManager._request(self.premium, "revoke_config", {**value, "installation_uuid": target}, "DE")
            envelope = json.loads(process.communicate.await_args.args[0])
            self.assertEqual(envelope["operation"], "revoke_config")
            self.assertEqual(
                set(envelope["payload"]),
                {
                    "os_version",
                    "app_version",
                    "cli_name",
                    "app_language",
                    "installation_uuid",
                    "user_country_code",
                    "server_country_code",
                    "service_type",
                    "auth_data",
                },
            )
            self.assertEqual(envelope["payload"]["installation_uuid"], target)
