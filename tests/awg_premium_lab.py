"""Opt-in Linux Premium lab, run as root in a disposable VM with TUN, veth, ip and ping.

PYTHONPATH=py_modules:tests python3 tests/awg_premium_lab.py --awg /lab/awg --client /lab/new --peer /lab/old

The subscription gateway is synthetic. Two network namespaces run real AWG processes.
The two location codes deliberately use the same local peer with different keepalives.
"""

import argparse
import asyncio
import base64
import json
import os
import tempfile
from pathlib import Path

from awg_resume_lab import isolated_peer, make_service
from test_parsers import native_vpn
from vdeck.ipc import CoreClient, CoreServer

API_KEY = "synthetic-premium-lab-key"
KEEPALIVE = {"DE": "25", "NL": "17"}


async def exercise(root, awg, client, private, config):
    service = make_service(root, awg, client)
    issued = []
    template = config.replace(private, "$WIREGUARD_CLIENT_PRIVATE_KEY")
    assert "$WIREGUARD_CLIENT_PRIVATE_KEY" in template and "PersistentKeepalive = 25" in template

    async def gateway(operation, value, country=""):
        assert value["api_key"] == API_KEY
        if operation == "account_info":
            countries = [
                {"server_country_code": code, "server_country_name": code, "available_protocols": ["awg"]}
                for code in KEEPALIVE
            ]
            return {"data": {"available_countries": countries}}
        assert operation == "config"
        issued.append(country)
        profile = template.replace("PersistentKeepalive = 25", f"PersistentKeepalive = {KEEPALIVE[country]}")
        return {"data": {"config": native_vpn(profile)}, "private_key": private}

    service.premium._request = gateway
    source = root / "subscription.vpn"
    document = {
        "auth_data": {"api_key": API_KEY},
        "api_config": {"service_type": "premium", "service_protocol": "awg", "user_country_code": "RU"},
    }
    source.write_text("vpn://" + base64.urlsafe_b64encode(json.dumps(document).encode()).decode())
    path = root / "premium.sock"
    server = CoreServer(service, os.geteuid(), path)
    library, panel = CoreClient(path), CoreClient(path)

    async def call(ui, method, *args):
        reply = await ui.call(method, *args)
        assert reply["success"], (method, reply.get("code"))
        encoded = json.dumps(reply)
        assert API_KEY not in encoded and private not in encoded
        return reply

    async def check_tunnel(country):
        connected = await call(library, "connect", connection)
        assert connected["runtime"]["state"] == "CONNECTED"
        snapshot = await call(panel, "get_snapshot")
        assert snapshot["runtime"]["connection_id"] == connection
        (profile,) = snapshot["connections"]
        assert profile["premium_id"] == subscription and profile["premium_country"] == country
        interface = snapshot["runtime"]["interface"]
        # Read the setting from the running daemon, not just from the derived profile.
        result = await service.runner.run([awg, "show", interface, "persistent-keepalive"], bundled=True)
        assert result.stdout.strip().split("\t")[-1] == KEEPALIVE[country]
        assert await service.inspector.dns_probe(interface, ["10.99.0.1"])
        blocked = await panel.call("premium_select", subscription, "NL" if country == "DE" else "DE")
        assert not blocked["success"] and blocked["code"] == "PREMIUM_DISCONNECT_REQUIRED"
        await call(panel, "disconnect")
        assert not await service.inspector.interface_exists(interface)
        cleared = service.store.load_runtime()
        assert cleared.state == "DISCONNECTED" and not cleared.owned_routes and not cleared.process

    await server.start()
    try:
        imported = (await call(library, "premium_import", str(source)))["subscription"]
        source.unlink()
        subscription = imported["id"]
        assert [item["code"] for item in imported["locations"]] == list(KEEPALIVE)
        connection = (await call(panel, "premium_select", subscription, "DE"))["connection"]["id"]
        await check_tunnel("DE")
        await check_tunnel("DE")
        assert issued == ["DE"]
        print("PREMIUM synthetic subscription, AWG handshake, tunneled DNS and cached reconnect OK", flush=True)
        changed = await call(panel, "premium_select", subscription, "NL")
        assert changed["connection"]["id"] == connection
        await check_tunnel("NL")
        assert issued == ["DE", "NL"]
        await call(library, "premium_forget", subscription)
        assert not service.store.list() and not service.premium.subscriptions()
        for log in service.store.logs.glob("*.log"):
            text = log.read_text()
            assert private not in text and API_KEY not in text
        print("PREMIUM location change, live AWG settings, disconnect and profile removal OK", flush=True)
    finally:
        await server.close()
        await service.shutdown(uninstall=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--awg", default="bin/awg")
    parser.add_argument("--client", default="bin/amneziawg-go")
    parser.add_argument("--peer", help="Peer amneziawg-go binary (defaults to the client)")
    args = parser.parse_args()
    if not __debug__ or os.geteuid() != 0:
        raise RuntimeError("Run as root in a disposable Linux VM with assertions enabled")
    os.umask(0o077)
    awg, client, peer = (str(Path(p).resolve(strict=True)) for p in (args.awg, args.client, args.peer or args.client))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with isolated_peer(root, awg, peer) as (_, private, config):
            asyncio.run(exercise(root, awg, client, private, config))


if __name__ == "__main__":
    main()
