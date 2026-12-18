"""Opt-in Linux integration test. Run as root in a disposable VM with iproute2, wg and ping."""

import asyncio
import ctypes
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock

from vdeck.ipc import CoreClient, CoreServer
from vdeck.models import Protocol
from vdeck.service import VDeckService


def isolate():
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.unshare(0x40000000) != 0:  # CLONE_NEWNET, never fall back to the host
        raise OSError(ctypes.get_errno(), "Cannot create network namespace")
    run("ip", "link", "set", "lo", "up")


def run(*args, data=None):
    return subprocess.run(args, input=data, text=True, check=True, stdout=subprocess.PIPE).stdout.strip()


def dns_reply(query):
    return (
        query[:2]
        + bytes.fromhex("81800001000100000000")
        + query[12:]
        + bytes.fromhex("c00c000100010000003c0004c0000201")
    )


def server(channel):
    import select

    isolate()
    channel.send(b"ready")
    channel.recv(1)
    run("ip", "addr", "add", "10.99.0.1/24", "dev", "peer0")
    run("ip", "link", "set", "peer0", "up")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as dns:
        dns.bind(("10.99.0.1", 53))
        channel.send(b"up")
        answering = True
        while True:
            readers, _, _ = select.select([channel, dns], [], [])
            if channel in readers:
                command = channel.recv(1)
                if not command:
                    return
                if command in (b"n", b"y"):
                    answering = command == b"y"
                else:
                    run("ip", "link", "set", "peer0", "down" if command == b"d" else "up")
                channel.send(b"ok")
            if dns in readers:
                query, addr = dns.recvfrom(512)
                if answering:
                    dns.sendto(dns_reply(query), addr)


class DirectDNS(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        self.transport.sendto(dns_reply(data), addr)


async def exercise(channel, root):
    service = VDeckService(root / "state", root, root / "legacy")
    # No host resolver or nft operations. Real bound packets, routes and kernel WG.
    service.binaries.command = lambda tool, *args: [tool, *args]
    service.dns.unmodified_servers = AsyncMock(return_value=["10.99.0.1"])
    service.firewall.disable = AsyncMock(return_value=False)
    manager = service.manager
    manager.recovery_delays = (0.25, 1)
    direct, _ = await asyncio.get_running_loop().create_datagram_endpoint(DirectDNS, local_addr=("127.0.0.1", 53))
    assert await service.inspector.dns_probe("lo", ["127.0.0.1"])
    profile = service.store.import_connection(Protocol.WIREGUARD, root / "lab.conf", "lab")
    path = root / "core.sock"
    core = CoreServer(service, os.geteuid(), path)
    await core.start()
    library, panel = CoreClient(path), CoreClient(path)
    assert (await library.call("connect", profile.id))["success"]
    del library
    visible = await panel.call("get_snapshot")
    assert visible["runtime"]["state"] == "CONNECTED" and visible["runtime"]["connection_id"] == profile.id
    print("LAB library connected and closed, same active session visible in Decky", flush=True)
    runtime = service.store.load_runtime()
    assert runtime.state == "CONNECTED"
    assert await service.inspector.dns_probe(runtime.interface, ["10.99.0.1"])
    print("LAB connected, handshake, route and DNS OK", flush=True)
    channel.send(b"n")
    assert channel.recv(2) == b"ok"
    health = await service.registry.get("wireguard").health(profile, runtime)
    assert health["probe_succeeded"] and not health["healthy"] and health["dns_error_code"] == "DNS_PROBE_FAILED"
    channel.send(b"y")
    assert channel.recv(2) == b"ok"
    assert await service.inspector.dns_probe(runtime.interface, ["10.99.0.1"])
    print("LAB DNS outage with working ICMP and subsequent DNS response OK", flush=True)
    channel.send(b"d")
    assert channel.recv(2) == b"ok"
    await manager.network_event()
    recovery = manager._recovery_task
    assert recovery and service.store.history()[-1]["kind"] == "lost"
    channel.send(b"u")
    assert channel.recv(2) == b"ok"
    await asyncio.wait_for(recovery, 45)
    assert service.store.load_runtime().state == "CONNECTED"
    assert service.store.history()[-1]["kind"] == "recovered"
    assert await service.inspector.dns_probe(runtime.interface, ["10.99.0.1"])
    print("LAB peer outage and automatic recovery OK", flush=True)
    assert (await panel.call("disconnect"))["success"]
    assert (await CoreClient(path).call("get_snapshot"))["runtime"]["state"] == "DISCONNECTED"
    await core.close()
    print("LAB panel disconnected the same tunnel, state visible in reopened app", flush=True)
    assert service.store.load_runtime().state == "DISCONNECTED"
    assert not await service.inspector.interface_exists(runtime.interface)
    assert "10.99.0." not in run("ip", "route", "show")
    assert await service.inspector.dns_probe("lo", ["127.0.0.1"])

    # Separate loopback service represents an ordinary non-VPN application.
    async def respond(reader, writer):
        writer.write(b"online")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    async with await asyncio.start_server(respond, "127.0.0.1", 0) as local:
        reader, writer = await asyncio.open_connection(*local.sockets[0].getsockname())
        assert await asyncio.wait_for(reader.read(), 3) == b"online"
        writer.close()
        await writer.wait_closed()
    direct.close()
    print("LAB disconnect, route cleanup, direct TCP and DNS OK", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    isolate()
    os.umask(0o077)
    parent, child = socket.socketpair()
    pid = os.fork()
    if not pid:
        parent.close()
        server(child)
        return
    child.close()
    parent.settimeout(10)
    try:
        assert parent.recv(5) == b"ready"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = run("wg", "genkey")
            public = run("wg", "pubkey", data=private)
            key = root / "key"
            key.write_text(run("wg", "genkey"))
            # UDP socket stays in the client namespace after moving the peer.
            run("ip", "link", "add", "peer0", "type", "wireguard")
            run(
                "wg",
                "set",
                "peer0",
                "private-key",
                str(key),
                "listen-port",
                "51820",
                "peer",
                public,
                "allowed-ips",
                "10.99.0.2/32",
            )
            peer = run("wg", "show", "peer0", "public-key")
            run("ip", "link", "set", "peer0", "netns", str(pid))
            parent.send(b"s")
            assert parent.recv(2) == b"up"
            (root / "lab.conf").write_text(f"""[Interface]
PrivateKey = {private}
Address = 10.99.0.2/32
[Peer]
PublicKey = {peer}
AllowedIPs = 10.99.0.1/32
Endpoint = 127.0.0.1:51820
""")
            asyncio.run(exercise(parent, root))
    finally:
        parent.close()
        os.waitpid(pid, 0)


if __name__ == "__main__":
    main()
