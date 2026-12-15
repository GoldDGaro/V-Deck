from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from vdeck.backends.registry import BackendRegistry
from vdeck.errors import VDeckError
from vdeck.logging_utils import ErrorHistory
from vdeck.manager import VPNManager
from vdeck.models import ConnectionState, DesiredState, Protocol
from vdeck.network import interface_name
from vdeck.storage import VDeckStore

FIXTURES = Path(__file__).parent / "fixtures"


class FakeInspector:
    def __init__(self):
        self.resolve_calls = 0
        self.addresses = ["203.0.113.10"]

    async def resolve_endpoint(self, endpoint):
        self.resolve_calls += 1
        return list(self.addresses)

    async def interface_exists(self, interface):
        return False

    async def system_dns_servers(self):
        return ["192.0.2.53"]


class FakeBackend:
    protocol_id = "wireguard"

    def __init__(self, store):
        self.store = store
        self.inspector = FakeInspector()
        self.context = SimpleNamespace(inspector=self.inspector, dns=SimpleNamespace(cleanup=AsyncMock()))
        self.fail_start = False
        self.failures_remaining = 0
        self.connected = False
        self.health_result = None
        self.starts = 0
        self.stops = 0

    async def start(self, metadata, runtime):
        self.starts += 1
        await self.resolve_endpoint_cache(metadata, runtime)
        if self.fail_start or self.failures_remaining > 0:
            self.failures_remaining = max(0, self.failures_remaining - 1)
            raise VDeckError("SYNTHETIC_FAILURE", "Synthetic start failure")
        self.connected = True
        runtime.interface = "vdeck-fake"
        self.store.save_runtime(runtime)
        return {"connected": True, "tunnel": True}

    async def stop(self, metadata, runtime):
        self.stops += 1
        self.connected = False
        runtime.interface = None
        runtime.process = {}
        runtime.owned_routes = []
        self.store.save_runtime(runtime)

    async def cleanup(self, metadata, runtime):
        await self.stop(metadata, runtime)

    async def status(self, metadata, runtime):
        return {"connected": self.connected, "tunnel": self.connected}

    async def health(self, metadata, runtime):
        return self.health_result or await self.status(metadata, runtime)

    async def verify_connected(self, metadata, runtime):
        return await self.status(metadata, runtime)

    async def resolve_endpoint_cache(self, metadata, runtime, *, force=False):
        endpoints = self.store.parsed_runtime_info(metadata.id).get("endpoints", [])
        if force or not all(runtime.endpoint_cache.get(str(endpoint)) for endpoint in endpoints):
            resolved = {}
            for endpoint in endpoints:
                resolved[str(endpoint)] = await self.inspector.resolve_endpoint(str(endpoint))
            runtime.endpoint_cache = resolved
            self.store.save_runtime(runtime)
        return runtime.endpoint_cache

    def endpoint_addresses(self, runtime):
        return [address for values in runtime.endpoint_cache.values() for address in values]

    async def diagnostics(self, metadata, runtime):
        return await self.status(metadata, runtime)


class FakeFirewall:
    def __init__(self):
        self.enabled = False
        self.enable_calls = 0
        self.disable_calls = 0
        self.rules = []

    async def enable(self, interface, addresses, recovery_dns_addresses=None):
        self.enabled = True
        self.enable_calls += 1
        self.rules.append((interface, list(addresses), list(recovery_dns_addresses or [])))

    async def disable(self):
        self.enabled = False
        self.disable_calls += 1

    async def active(self):
        return self.enabled


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = VDeckStore(Path(self.temp.name) / "store")
        self.first = self.store.import_connection(Protocol.WIREGUARD, FIXTURES / "wireguard.conf", "A")
        self.second = self.store.import_connection(Protocol.WIREGUARD, FIXTURES / "wireguard.conf", "B")
        self.backend = FakeBackend(self.store)
        self.firewall = FakeFirewall()
        self.manager = VPNManager(
            self.store,
            BackendRegistry([self.backend]),
            self.firewall,
            ErrorHistory(self.store.state_dir / "errors.json"),
            recovery_delays=(0, 0),
        )

    async def asyncTearDown(self):
        if self.manager._recovery_task:
            self.manager._recovery_task.cancel()
            await asyncio.gather(self.manager._recovery_task, return_exceptions=True)
        self.temp.cleanup()

    async def test_delayed_start_does_not_revert_rename_or_favorite(self):
        original = self.backend.start
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed(metadata, runtime):
            entered.set()
            await release.wait()
            return await original(metadata, runtime)

        self.backend.start = delayed
        task = asyncio.create_task(self.manager.start(self.first.id))
        await asyncio.wait_for(entered.wait(), 1)
        self.store.rename(self.first.id, "Renamed")
        metadata = self.store.get(self.first.id)
        metadata.favorite = True
        self.store.update_metadata(metadata)
        release.set()
        result = await task
        self.assertEqual(result["connection"]["display_name"], "Renamed")
        self.assertTrue(self.store.get(self.first.id).favorite)

    async def test_history_bounded_and_cleared_with_profile(self):
        for _ in range(105):
            self.store.event(self.first.id, "failed", "private text 192.0.2.1")
        history = self.manager.snapshot()["events"]
        self.assertEqual(len(history), 100)
        self.assertTrue(all(e["code"] is None for e in history))
        await self.manager.delete(self.first.id)
        self.assertEqual(self.store.history(), [])

    async def test_event_listener_receives_committed_sanitized_events_in_order(self):
        observed = []

        def receive(event):
            observed.append((event, self.store.history()[-1]))

        self.store.on_event = receive
        self.store.event(None, "failed")
        self.store.event(self.first.id, "failed", "PrivateKey=secret")
        await self.manager.start(self.first.id)
        await self.manager.stop()
        self.assertEqual([event["kind"] for event, _ in observed], ["failed", "connected", "disconnected"])
        self.assertIsNone(observed[0][0]["code"])
        self.assertEqual(len({event["id"] for event, _ in observed}), 3)
        for event, committed in observed:
            self.assertEqual(event, committed)

    async def test_broken_event_listener_cannot_interrupt_connection(self):
        def broken(event):
            raise RuntimeError("panel unavailable")

        self.store.on_event = broken
        await self.manager.start(self.first.id)
        self.assertTrue(self.backend.connected)
        self.assertEqual(self.store.history()[-1]["kind"], "connected")

    async def test_clean_failure_can_be_acknowledged_without_network_side_effects(self):
        self.backend.fail_start = True
        with self.assertRaises(VDeckError):
            await self.manager.start(self.first.id)
        journal = self.store.runtime / "dns-ownership.json"
        self.assertTrue(self.manager.snapshot()["runtime"]["can_reset_error"])
        for raw in ("invalid", "[]", '{"backend":"resolved"}'):
            journal.write_text(raw)
            snapshot = self.manager.snapshot()["runtime"]
            self.assertEqual(snapshot["cleanup_items"], ["dns"])
            self.assertFalse(snapshot["can_reset_error"])
        journal.write_text("{}")
        snapshot = self.manager.snapshot()["runtime"]
        self.assertEqual(snapshot["cleanup_items"], [])
        self.assertTrue(snapshot["can_reset_error"])
        effects = self.backend.stops, self.firewall.disable_calls
        await self.manager.stop(pending_cleanup_only=True)
        self.assertEqual((self.backend.stops, self.firewall.disable_calls), effects)
        snapshot = self.manager.snapshot()["runtime"]
        self.assertEqual(snapshot["state"], "DISCONNECTED")
        self.assertIsNone(snapshot["connection_id"])
        self.assertIsNone(snapshot["error_code"])
        self.assertFalse(snapshot["can_reset_error"])
        self.assertEqual([event["kind"] for event in self.store.history()], ["failed"])

    async def test_failed_rollback_without_visible_resources_still_requires_verification(self):
        self.backend.fail_start = True
        self.backend.cleanup = AsyncMock(side_effect=VDeckError("VERIFY_FAILED", "cleanup uncertain"))
        with self.assertRaisesRegex(VDeckError, "Synthetic start failure"):
            await self.manager.start(self.first.id)
        snapshot = self.manager.snapshot()["runtime"]
        self.assertFalse(snapshot["can_reset_error"])
        self.assertEqual(snapshot["cleanup_items"], ["verify"])
        await self.manager.stop(pending_cleanup_only=True)
        self.assertEqual(self.backend.stops, 1)
        self.assertEqual(self.store.load_runtime().state, "DISCONNECTED")

    async def test_update_disconnect_requires_exact_session_under_lock(self):
        await self.manager.start(self.first.id)
        session = (self.first.id, self.store.load_runtime().started_at)
        async with self.manager.lock:
            requested = asyncio.create_task(self.manager.stop(expected_session=session))
            await asyncio.sleep(0)
            current = self.store.load_runtime()
            current.started_at = "new-session"
            self.store.save_runtime(current)
        revision = self.manager.network_revision
        with self.assertRaises(VDeckError) as changed:
            await requested
        self.assertEqual(changed.exception.code, "UPDATE_SESSION_CHANGED")
        with self.assertRaises(VDeckError):
            await self.manager.stop(expected_session=(self.second.id, "new-session"))
        self.assertEqual(self.manager.network_revision, revision)
        self.assertTrue(self.backend.connected)
        await self.manager.stop(expected_session=(self.first.id, "new-session"))
        self.assertEqual(self.manager.network_revision, revision + 1)
        self.assertFalse(self.backend.connected)
        self.assertEqual(self.store.load_state().desired_state, "OFF")

    async def test_stale_update_and_cleanup_clicks_cannot_cancel_recovery(self):
        self.enable_boot_autoconnect()
        self.manager.recovery_delays = (60,)
        await self.manager.initialize()
        revision = self.manager.network_revision
        with self.assertRaises(VDeckError) as changed:
            await self.manager.stop(expected_session=(self.first.id, "old-session"))
        self.assertEqual(changed.exception.code, "UPDATE_SESSION_CHANGED")
        await self.manager.stop(pending_cleanup_only=True)
        await asyncio.sleep(0)
        self.assertEqual(self.manager.network_revision, revision)
        self.assertFalse(self.manager._recovery_task.done())
        self.assertEqual(self.store.load_runtime().state, "RECOVERING")
        self.assertEqual(self.store.load_state().desired_state, "ON")

    async def test_pending_cleanup_never_disconnects_new_session(self):
        await self.manager.start(self.first.id)
        runtime = self.store.load_runtime()
        state = self.store.load_state()
        runtime.state = "ERROR"
        state.desired_state = "OFF"
        self.store.save_state(state)
        self.store.save_runtime(runtime)
        self.assertIn("interface", self.manager.snapshot()["runtime"]["cleanup_items"])
        await self.manager.stop(pending_cleanup_only=True)
        self.assertEqual(self.store.load_runtime().state, "DISCONNECTED")
        await self.manager.start(self.second.id)
        await self.manager.stop(pending_cleanup_only=True)
        self.assertEqual(self.store.load_runtime().connection_id, self.second.id)
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")

    async def test_connect_and_manual_off_desired_state(self):
        await self.manager.start(self.first.id)
        self.assertEqual(self.store.load_runtime().state, ConnectionState.CONNECTED.value)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.ON.value)
        await self.manager.stop(manual=True)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.OFF.value)
        self.assertEqual(self.store.load_runtime().state, ConnectionState.DISCONNECTED.value)

    async def test_internal_restart_and_endpoint_cache_are_not_exposed_in_snapshot(self):
        self.store.current_boot_id = lambda: "boot-a"
        await self.manager.start(self.first.id)
        runtime = self.manager.snapshot()["runtime"]
        self.assertNotIn("boot_id", runtime)
        self.assertNotIn("endpoint_cache", runtime)

    async def test_single_active_switch(self):
        await self.manager.start(self.first.id)
        await self.manager.start(self.second.id)
        self.assertEqual(self.store.load_runtime().connection_id, self.second.id)
        self.assertGreaterEqual(self.backend.stops, 1)

    async def test_failed_switch_does_not_restore_a_and_removes_kill_switch(self):
        state = self.store.load_state()
        state.kill_switch = True
        self.store.save_state(state)
        await self.manager.start(self.first.id)
        self.assertTrue(self.firewall.enabled)
        self.backend.fail_start = True
        with self.assertRaises(VDeckError):
            await self.manager.start(self.second.id)
        self.assertFalse(self.firewall.enabled)
        self.assertIsNone(self.store.load_state().active_connection_id)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.OFF.value)

    async def test_initial_failure_never_leaves_firewall(self):
        state = self.store.load_state()
        state.kill_switch = True
        self.store.save_state(state)
        self.backend.fail_start = True
        with self.assertRaises(VDeckError):
            await self.manager.start(self.first.id)
        self.assertFalse(self.firewall.enabled)
        self.assertEqual(self.store.load_runtime().state, ConnectionState.ERROR.value)

    async def test_unexpected_loss_recovers(self):
        await self.manager.start(self.first.id)
        self.backend.connected = False
        await self.manager.health_check()
        self.assertIsNotNone(self.manager._recovery_task)
        await self.manager._recovery_task
        self.assertEqual(self.store.load_runtime().state, ConnectionState.CONNECTED.value)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.ON.value)

    async def test_dead_wireguard_probe_starts_recovery(self):
        await self.manager.start(self.first.id)
        self.backend.health_result = {
            "connected": True,
            "healthy": False,
            "handshake_fresh": False,
            "probe_succeeded": False,
        }
        await self.manager.health_check()
        self.assertIsNotNone(self.manager._recovery_task)
        await self.manager._recovery_task
        self.assertGreaterEqual(self.backend.starts, 2)
        self.assertEqual([e["kind"] for e in self.store.history()], ["connected", "lost", "recovered"])

    async def test_idle_wireguard_with_successful_probe_does_not_recover(self):
        await self.manager.start(self.first.id)
        self.backend.health_result = {
            "connected": True,
            "healthy": True,
            "handshake_fresh": False,
            "probe_succeeded": True,
        }
        await self.manager.health_check()
        self.assertIsNone(self.manager._recovery_task)
        self.assertEqual(self.backend.starts, 1)

    async def test_recovery_exhaustion_preserves_desired_on_and_kill_switch(self):
        state = self.store.load_state()
        state.kill_switch = True
        self.store.save_state(state)
        await self.manager.start(self.first.id)
        self.backend.connected = False
        self.backend.fail_start = True
        await self.manager.health_check()
        await self.manager._recovery_task
        self.assertEqual(self.store.load_runtime().state, ConnectionState.ERROR.value)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.ON.value)
        self.assertTrue(self.firewall.enabled)
        self.assertFalse(self.manager.snapshot()["runtime"]["can_reset_error"])
        await self.manager.stop(pending_cleanup_only=True)
        self.assertEqual(self.store.load_runtime().error_code, "RECOVERY_EXHAUSTED")
        self.assertTrue(self.firewall.enabled)
        await self.manager.stop(manual=True)
        self.assertFalse(self.firewall.enabled)

    async def test_late_failure_from_old_network_does_not_restart_healthy_session(self):
        await self.manager.start(self.first.id)
        started = asyncio.Event()
        release = asyncio.Event()

        async def old_network(*args):
            started.set()
            await release.wait()
            return {"healthy": False}

        self.backend.health = old_network
        stale = asyncio.create_task(self.manager.health_check())
        await started.wait()
        self.backend.health = AsyncMock(return_value={"healthy": True})
        await self.manager.network_event()
        release.set()
        await stale
        self.assertIsNone(self.manager._recovery_task)
        self.assertEqual(self.manager.snapshot()["runtime"]["state"], "CONNECTED")

    async def test_network_check_is_visible_only_while_the_current_session_is_being_checked(self):
        await self.manager.start(self.first.id)
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_health(*args):
            started.set()
            await release.wait()
            return {"healthy": False}

        self.backend.health = slow_health
        check = asyncio.create_task(self.manager.network_event())
        await started.wait()
        self.assertTrue(self.manager.snapshot()["runtime"]["checking_network"])
        await self.manager.stop(manual=True)
        self.assertFalse(self.manager.snapshot()["runtime"]["checking_network"])
        release.set()
        await check
        self.assertIsNone(self.manager._recovery_task)

    async def test_retry_after_exhaustion_uses_existing_recovery_and_ignores_stale_clicks(self):
        self.enable_boot_autoconnect()
        self.backend.fail_start = True
        await self.manager.initialize()
        await self.manager._recovery_task
        runtime = self.manager.snapshot()["runtime"]
        self.assertEqual(runtime["error_code"], "RECOVERY_EXHAUSTED")
        self.assertEqual(runtime["recovery_error_code"], "SYNTHETIC_FAILURE")
        self.assertEqual((runtime["recovery_attempt"], runtime["recovery_limit"]), (2, 2))
        exhausted_task = self.manager._recovery_task
        await self.manager.retry_recovery(self.second.id)
        self.assertIs(self.manager._recovery_task, exhausted_task)
        self.backend.fail_start = False
        await self.manager.retry_recovery(self.first.id)
        retry = self.manager._recovery_task
        self.assertIsNot(retry, exhausted_task)
        await self.manager.network_event()
        await self.manager.retry_recovery(self.first.id)
        self.assertIs(retry, self.manager._recovery_task)
        await retry
        runtime = self.manager.snapshot()["runtime"]
        self.assertEqual(runtime["state"], "CONNECTED")
        self.assertIsNone(runtime["recovery_error_code"])
        await self.manager.stop(manual=True)
        await self.manager.retry_recovery(self.first.id)
        self.assertIs(retry, self.manager._recovery_task)
        self.assertEqual(self.manager.snapshot()["runtime"]["state"], "DISCONNECTED")

    async def test_delete_active_stops_first(self):
        await self.manager.start(self.first.id)
        await self.manager.delete(self.first.id)
        self.assertEqual([item.id for item in self.store.list()], [self.second.id])
        self.assertEqual(self.store.load_runtime().state, ConnectionState.DISCONNECTED.value)

    async def test_auto_connect_respects_manual_off(self):
        state = self.store.load_state()
        state.auto_connect = True
        state.last_active_connection_id = self.first.id
        state.desired_state = DesiredState.OFF.value
        self.store.save_state(state)
        await self.manager.initialize()
        self.assertEqual(self.backend.starts, 0)

    async def test_unexpected_same_boot_restart_recovers_with_auto_connect_off(self):
        self.store.current_boot_id = lambda: "boot-a"
        await self.manager.start(self.first.id)
        state = self.store.load_state()
        state.auto_connect = False
        self.store.save_state(state)
        restarted = VPNManager(
            self.store,
            BackendRegistry([self.backend]),
            self.firewall,
            ErrorHistory(self.store.state_dir / "errors.json"),
            recovery_delays=(0,),
        )
        self.manager = restarted
        await restarted.initialize()
        self.assertIsNotNone(restarted._recovery_task)
        await restarted._recovery_task
        self.assertEqual(self.store.load_runtime().state, ConnectionState.CONNECTED.value)
        self.assertEqual(self.store.load_state().active_connection_id, self.first.id)
        self.assertEqual(self.backend.starts, 2)

    async def test_cold_boot_with_auto_connect_off_does_not_recover(self):
        self.store.current_boot_id = lambda: "boot-a"
        await self.manager.start(self.first.id)
        self.store.current_boot_id = lambda: "boot-b"
        restarted = VPNManager(
            self.store,
            BackendRegistry([self.backend]),
            self.firewall,
            ErrorHistory(self.store.state_dir / "errors.json"),
            recovery_delays=(0,),
        )
        self.manager = restarted
        await restarted.initialize()
        self.assertIsNone(restarted._recovery_task)
        self.assertEqual(self.backend.starts, 1)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.OFF.value)
        self.assertIsNone(self.store.load_state().active_connection_id)
        self.assertEqual(self.store.load_state().last_active_connection_id, self.first.id)

    async def test_cold_boot_without_runtime_clears_stale_active_intent(self):
        state = self.store.load_state()
        state.desired_state = "ON"
        state.active_connection_id = state.last_active_connection_id = self.first.id
        self.store.save_state(state)
        await self.manager.initialize()
        self.assertIsNone(self.manager._recovery_task)
        self.assertEqual(self.store.load_state().desired_state, "OFF")
        self.assertIsNone(self.store.load_state().active_connection_id)
        self.assertEqual(self.store.load_state().last_active_connection_id, self.first.id)

    async def test_manual_off_before_reboot_wins_over_auto_connect(self):
        self.store.current_boot_id = lambda: "boot-a"
        state = self.store.load_state()
        state.auto_connect = True
        self.store.save_state(state)
        await self.manager.start(self.first.id)
        await self.manager.stop(manual=True)
        starts = self.backend.starts
        self.store.current_boot_id = lambda: "boot-b"
        await self.manager.initialize()
        self.assertEqual(self.backend.starts, starts)
        self.assertEqual(self.store.load_state().desired_state, DesiredState.OFF.value)

    async def test_kill_switch_recovery_uses_cached_hostname_address(self):
        state = self.store.load_state()
        state.kill_switch = True
        self.store.save_state(state)
        await self.manager.start(self.first.id)
        self.assertEqual(self.backend.inspector.resolve_calls, 1)
        self.backend.health_result = {"connected": True, "healthy": False}
        await self.manager.health_check()
        await self.manager._recovery_task
        self.assertEqual(self.backend.inspector.resolve_calls, 1)
        self.assertEqual(self.firewall.rules[-1][1], ["203.0.113.10"])
        self.assertEqual(self.firewall.rules[-1][2], [])

    async def test_failed_cached_endpoint_refreshes_through_specific_dns(self):
        state = self.store.load_state()
        state.kill_switch = True
        self.store.save_state(state)
        await self.manager.start(self.first.id)
        self.backend.inspector.addresses = ["203.0.113.11"]
        self.backend.failures_remaining = 1
        self.backend.health_result = {"connected": True, "healthy": False}
        await self.manager.health_check()
        await self.manager._recovery_task
        self.assertEqual(self.backend.inspector.resolve_calls, 2)
        self.assertIn((interface_name(self.first.id), ["203.0.113.10"], ["192.0.2.53"]), self.firewall.rules)
        self.assertEqual(self.firewall.rules[-1][1], ["203.0.113.11"])
        self.assertEqual(self.firewall.rules[-1][2], [])

    async def test_startup_removes_stale_owned_firewall_with_clean_runtime(self):
        self.firewall.enabled = True
        await self.manager.initialize()
        self.assertFalse(self.firewall.enabled)

    def enable_boot_autoconnect(self):
        state = self.store.load_state()
        state.auto_connect = True
        state.desired_state = DesiredState.ON.value
        state.last_active_connection_id = self.first.id
        self.store.save_state(state)

    async def test_cold_boot_retries_missing_route_without_turning_desired_off(self):
        self.enable_boot_autoconnect()
        original = self.backend.start
        calls = 0

        async def start(metadata, runtime):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise VDeckError("ENDPOINT_ROUTE_INVALID", "Network is unreachable")
            return await original(metadata, runtime)

        self.backend.start = start
        await self.manager.initialize()
        self.assertIsNotNone(self.manager._recovery_task)
        await self.manager._recovery_task
        self.assertEqual(calls, 2)
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")
        self.assertEqual(self.store.load_state().desired_state, "ON")

    async def test_cold_boot_exhaustion_retries_on_network_event_even_without_prior_handshake(self):
        self.enable_boot_autoconnect()
        self.backend.fail_start = True
        await self.manager.initialize()
        await self.manager._recovery_task
        self.assertFalse(self.store.load_runtime().established_once)
        self.assertEqual(self.store.load_runtime().error_code, "RECOVERY_EXHAUSTED")
        self.backend.fail_start = False
        await self.manager.network_event()
        await self.manager._recovery_task
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")

    async def test_manual_off_cancels_cold_boot_retry_and_network_events_cannot_revive_it(self):
        self.enable_boot_autoconnect()
        self.manager.recovery_delays = (60,)
        await self.manager.initialize()
        await asyncio.sleep(0)
        task = self.manager._recovery_task
        await self.manager.stop(manual=True)
        await asyncio.gather(task, return_exceptions=True)
        await self.manager.network_event()
        self.assertEqual(self.backend.starts, 0)
        self.assertEqual(self.store.load_state().desired_state, "OFF")
        self.assertEqual(self.store.load_runtime().state, "DISCONNECTED")

    async def test_manual_profile_switch_cancels_pending_cold_boot(self):
        self.enable_boot_autoconnect()
        self.manager.recovery_delays = (60,)
        await self.manager.initialize()
        await asyncio.sleep(0)
        await self.manager.start(self.second.id)
        self.assertEqual(self.store.load_runtime().connection_id, self.second.id)
        self.assertEqual(self.store.load_runtime().state, "CONNECTED")

    async def test_recovery_does_not_allow_an_unowned_preexisting_tunnel(self):
        self.enable_boot_autoconnect()
        state = self.store.load_state()
        state.kill_switch = True
        self.store.save_state(state)
        await self.manager.initialize()
        self.backend.inspector.interface_exists = AsyncMock(return_value=True)
        await self.manager._recovery_task
        self.assertEqual(self.backend.starts, 0)
        self.assertFalse(self.firewall.rules)


class RegistryTests(unittest.TestCase):
    def test_duplicate_and_unknown_backends(self):
        fake = SimpleNamespace(protocol_id="wireguard")
        registry = BackendRegistry([fake])
        with self.assertRaises(VDeckError):
            registry.register(fake)
        with self.assertRaises(VDeckError):
            registry.get("future-protocol")


if __name__ == "__main__":
    unittest.main()
