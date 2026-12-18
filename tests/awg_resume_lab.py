"""Disposable Linux VM only. Test a real AmneziaWG tunnel over a private veth pair.

Requires root, iproute2, ping, TUN, veth and the two executables. No external
network, account, resolver or host firewall. From the project root use

PYTHONPATH=py_modules:tests python3 tests/awg_resume_lab.py

Override --awg, --client and --peer for a different CPU or peer version.
"""

import argparse
import asyncio
import os
import select
import socket
import subprocess
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

from network_lab import dns_reply, isolate, run
from vdeck.ipc import CoreClient, CoreServer
from vdeck.models import Protocol
from vdeck.runner import OwnedProcess
from vdeck.service import VDeckService


def _server(channel, awg, peer, config):
    isolate()
    channel.sendall(b"r")
    if channel.recv(1) != b"s":
        return
    run("ip", "addr", "add", "192.0.2.1/30", "dev", "peerlink")
    run("ip", "link", "set", "peerlink", "up")
    # UAPI names share a filesystem across network namespaces.
    name = f"lab-{os.getpid()}"
    uapi = Path("/var/run/amneziawg") / f"{name}.sock"
    if uapi.exists() or uapi.is_symlink():
        raise RuntimeError("Peer UAPI name already in use")
    env = dict(os.environ, WG_PROCESS_FOREGROUND="1", WG_TUN_FD="", WG_UAPI_FD="", WG_TUN_NAME_FILE="")
    with subprocess.Popen([peer, "--foreground", name], env=env) as proc:
        try:
            deadline = time.monotonic() + 5
            while not uapi.is_socket():
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("AWG peer did not start")
                time.sleep(0.02)
            run(awg, "setconf", name, "/dev/stdin", data=config)
            run("ip", "addr", "add", "10.99.0.1/24", "dev", name)
            run("ip", "link", "set", name, "up")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as dns:
                dns.bind(("10.99.0.1", 53))
                channel.sendall(b"u")
                while proc.poll() is None:
                    readers, _, _ = select.select([channel, dns], [], [], 1)
                    if channel in readers:
                        return
                    if dns in readers:
                        query, addr = dns.recvfrom(512)
                        dns.sendto(dns_reply(query), addr)
                raise RuntimeError("AWG peer exited during test")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


@contextmanager
def isolated_peer(root, awg, peer, *, with_pid=False):
    """Call before asyncio.run. Generate ephemeral keys for both isolated endpoints."""
    if not __debug__ or os.geteuid():
        raise RuntimeError("Run as root with assertions enabled")
    if root.is_symlink() or not root.is_dir() or root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o077:
        raise RuntimeError("Use a private temporary directory")
    isolate()
    os.umask(0o077)
    private = run(awg, "genkey")
    server_key = run(awg, "genkey")
    common = f"""S1 = 20
S2 = 30
S3 = 40
S4 = 50
H1 = 111111
H2 = 222222
H3 = 333333
H4 = 444444
HeaderProtectionKey = {run(awg, "genkey")}
RandomTrailers = on
"""
    server = f"""[Interface]
PrivateKey = {server_key}
ListenPort = 51820
{common}
[Peer]
PublicKey = {run(awg, "pubkey", data=private)}
AllowedIPs = 10.99.0.2/32
"""
    config = f"""[Interface]
PrivateKey = {private}
Address = 10.99.0.2/32
Jc = 4
Jmin = 40
Jmax = 100
I1 = <b 0x01>
{common}
[Peer]
PublicKey = {run(awg, "pubkey", data=server_key)}
AllowedIPs = 10.99.0.1/32
Endpoint = 192.0.2.1:51820
PersistentKeepalive = 25
"""
    parent, child = socket.socketpair()
    pid = os.fork()
    if not pid:
        parent.close()
        try:
            _server(child, awg, peer, server)
        except BaseException:
            traceback.print_exc()
            os._exit(1)
        os._exit(0)
    child.close()
    parent.settimeout(10)
    try:
        assert parent.recv(1) == b"r"
        run("ip", "link", "add", "uplink", "type", "veth", "peer", "name", "peerlink")
        run("ip", "link", "set", "peerlink", "netns", str(pid))
        run("ip", "addr", "add", "192.0.2.2/30", "dev", "uplink")
        run("ip", "link", "set", "uplink", "up")
        parent.sendall(b"s")
        assert parent.recv(1) == b"u"
        yield (parent, private, config, pid) if with_pid else (parent, private, config)
    finally:
        parent.close()
        _, status = os.waitpid(pid, 0)
    assert status == 0, "AWG peer process failed"


def make_service(root, awg, client):
    service = VDeckService(root / "state", root, root / "legacy")
    tools = {"awg": str(awg), "amneziawg-go": str(client)}
    service.binaries.command = lambda tool, *args: [tools[tool], *args]
    service.dns.unmodified_servers = AsyncMock(return_value=["10.99.0.1"])
    service.firewall.disable = AsyncMock(return_value=False)
    return service


async def exercise(root, awg, client, config):
    service = make_service(root, awg, client)
    # Exhaust the retry budget in one attempt so we can also test a late
    # network-return event. The production connection and probe timeouts apply.
    service.manager.recovery_delays = (0,)
    profile = root / "resume.conf"
    profile.write_text(config)
    path = root / "core.sock"
    core = CoreServer(service, os.geteuid(), path)
    library, panel = CoreClient(path), CoreClient(path)

    async def snapshot(ui):
        result = await ui.call("get_snapshot")
        assert result["success"], result.get("code")
        return result["runtime"]

    async def wake(ui):
        # Emulate CLOCK_BOOTTIME advancing while CLOCK_MONOTONIC is stopped.
        # Drive the same pending-event consumer as the background worker.
        gap = service.monitor._suspended_at_last_check + 300
        with patch("vdeck.monitor._suspended_seconds", return_value=gap):
            assert (await snapshot(ui))["checking_network"]
            assert await service.monitor.process_changes()

    async def finish_recovery():
        task = service.manager._recovery_task
        assert task
        await asyncio.wait_for(task, 40)

    await core.start()
    try:
        imported = await library.call("import_connection", Protocol.AMNEZIAWG.value, str(profile), "Resume")
        assert imported["success"], imported.get("code")
        connection = imported["connection"]["id"]
        reply = await library.call("connect", connection)
        assert reply["success"], reply.get("code")
        initial = service.store.load_runtime()
        original = OwnedProcess.from_dict(initial.process)
        assert service.runner.is_alive(original)
        assert await service.inspector.dns_probe(initial.interface, ["10.99.0.1"])

        # A short handshake can succeed while full-sized data packets exceed
        # the uplink MTU. Exercise the selected inner MTU in both directions.
        link = run("ip", "-o", "link", "show", "dev", initial.interface).split()
        mtu = int(link[link.index("mtu") + 1])
        assert mtu == 1500 - 80 - 50, mtu
        run("ping", "-c", "1", "-W", "3", "-s", str(mtu - 28), "10.99.0.1")
        print("AWG_MTU full-length echo over S4=50 OK", flush=True)

        await wake(panel)
        after_wake = await snapshot(library)
        assert after_wake["state"] == "CONNECTED" and not after_wake["checking_network"]
        assert service.runner.is_alive(original) and service.manager._recovery_task is None
        print("AWG_RESUME simulated wake with a healthy tunnel kept the same process", flush=True)

        # The client and its TUN stay alive while the real underlying link goes away.
        run("ip", "link", "set", "uplink", "down")
        assert (await service.inspector.route_to("192.0.2.1"))[1] is None
        await wake(library)
        await finish_recovery()
        offline = await snapshot(panel)
        assert offline["state"] == "ERROR" and offline["error_code"] == "RECOVERY_EXHAUSTED"
        assert offline["recovery_error_code"] == "ENDPOINT_ROUTE_INVALID", offline["recovery_error_code"]
        assert not service.runner.is_alive(original)
        print("AWG_RESUME missing uplink on wake detected, offline status reported", flush=True)

        run("ip", "link", "set", "uplink", "up")
        # Inject only the notification normally produced by nmcli.
        service.monitor._request_check()
        assert await service.monitor.process_changes()
        await finish_recovery()
        for ui in (library, panel):
            restored = await snapshot(ui)
            assert restored["state"] == "CONNECTED" and restored["connection_id"] == connection
            assert not restored["checking_network"] and not restored["error_code"]
        runtime = service.store.load_runtime()
        replacement = OwnedProcess.from_dict(runtime.process)
        assert service.runner.is_alive(replacement) and replacement.pid != original.pid
        status = await service.registry.get("amneziawg").health(service.store.get(connection), runtime)
        assert status["latest_handshake"] and status["probe_succeeded"] and status["healthy"]
        assert status["rx_bytes"] and status["tx_bytes"]
        assert [event["kind"] for event in service.store.history()][-4:] == ["lost", "retry", "exhausted", "recovered"]
        print("AWG_RESUME automatic recovery, new handshake, traffic, DNS and both clients OK", flush=True)

        assert (await panel.call("disconnect"))["success"]
        await wake(library)
        assert (await snapshot(library))["state"] == "DISCONNECTED"
        assert not service.runner.is_alive(replacement)
        assert not await service.inspector.interface_exists(runtime.interface)
        assert not (Path("/var/run/amneziawg") / f"{runtime.interface}.sock").exists()
        assert not run("ip", "-4", "route", "show", "proto", "186")
        print("AWG_RESUME manual OFF survives wake, process, UAPI and routes cleaned up", flush=True)
    finally:
        await core.close()
        await service.shutdown(uninstall=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--awg", default="bin/awg")
    parser.add_argument("--client", default="bin/amneziawg-go")
    parser.add_argument("--peer", help="Peer amneziawg-go binary (defaults to the client)")
    args = parser.parse_args()
    awg, client, peer = (str(Path(p).resolve(strict=True)) for p in (args.awg, args.client, args.peer or args.client))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with isolated_peer(root, awg, peer) as (_, _, config):
            asyncio.run(exercise(root, awg, client, config))


if __name__ == "__main__":
    main()
