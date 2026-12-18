"""Exercise migration checks against actual V-Deck storage, without network I/O."""

import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from test_parsers import FIXTURES, native_vpn
from test_xray import sample
from vdeck.legacy_validation import validate_profiles
from vdeck.models import PersistentState, Protocol
from vdeck.premium import PremiumManager
from vdeck.storage import VDeckStore


class LegacyValidationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "profiles"
        self.store = VDeckStore(self.root)

    def test_settings_only_and_active_state(self):
        self.store.state_path.write_text('{"language":"ru","desired_state":"OFF"}')
        validate_profiles(self.root)
        self.store.state_path.write_text('{"desired_state":"ON"}')
        with self.assertRaises(ValueError):
            validate_profiles(self.root)

    def test_wireguard_can_use_system_dns_but_must_have_an_address(self):
        original = (FIXTURES / "wireguard.conf").read_text()
        source = self.base / "nodns.conf"
        source.write_text(original.replace("DNS = 1.1.1.1", "MTU = 1380"))
        profile = self.store.import_connection(Protocol.WIREGUARD, source)
        path = self.store.connection_dir(profile.id) / "runtime-info.json"
        info = json.loads(path.read_bytes())
        self.assertEqual(info["dns_servers"], [])
        for language, notifications in (("automatic", "errors"), ("en", "all"), ("ru", "off")):
            self.store.save_state(PersistentState(language=language, notifications=notifications))
            validate_profiles(self.root)
        path.write_text(json.dumps({**info, "interface_addresses": []}))
        with self.assertRaises(ValueError):
            validate_profiles(self.root)

    def test_read_only_mixed_protocols(self):
        self.store.import_connection(Protocol.WIREGUARD, FIXTURES / "wireguard.conf")
        self.store.import_connection(Protocol.AMNEZIAWG, FIXTURES / "awg_legacy.conf")
        self.store.import_connection(Protocol.OPENVPN, FIXTURES / "openvpn_inline.ovpn")
        source = self.base / "reality.json"
        source.write_text(json.dumps({**sample(), "dns": {"servers": ["9.9.9.9"]}}))
        self.store.import_connection(Protocol.XRAY, source)
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        validate_profiles(self.root)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_invalid_uuid_network_tampering_and_hooks(self):
        profile = self.store.import_connection(Protocol.AMNEZIAWG, FIXTURES / "awg31.conf")
        directory = self.store.connection_dir(profile.id)
        self.assertNotIn("Address =", (directory / "config").read_text())
        validate_profiles(self.root)
        for file, fields in (
            ("metadata.json", {"id": "../other"}),
            ("metadata.json", {"premium_id": "../other"}),
            ("runtime-info.json", {"interface_addresses": ["bad-address"]}),
            ("runtime-info.json", {"mtu": 100000}),
            ("runtime-info.json", {"allowed_ips": ["192.0.2.0/24"]}),
            ("runtime-info.json", {"endpoints": ["changed.invalid:123"]}),
        ):
            path = directory / file
            original = path.read_bytes()
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                path.write_text(json.dumps({**json.loads(original), **fields}))
                validate_profiles(self.root)
            path.write_bytes(original)
        config = directory / "config"
        config.write_text(config.read_text() + "PostUp = forbidden\n")
        with self.assertRaises(ValueError):
            validate_profiles(self.root)

    def test_openvpn_rejects_external_auth_path_and_hooks(self):
        profile = self.store.import_connection(Protocol.OPENVPN, FIXTURES / "openvpn_inline.ovpn")
        config = self.store.connection_dir(profile.id) / "config"
        original = config.read_text()
        for directive in ("auth-user-pass /outside", "up forbidden", "ca ../outside"):
            config.write_text(original + directive + "\n")
            with self.subTest(directive=directive), self.assertRaises(ValueError):
                validate_profiles(self.root)

    async def test_premium_validation_uses_local_data_only(self):
        premium = PremiumManager(self.store, Mock())
        source = self.base / "subscription.vpn"
        export = {
            "auth_data": {"api_key": "synthetic-secret"},
            "api_config": {"service_type": "premium", "user_country_code": "RU"},
        }
        source.write_text("vpn://" + base64.urlsafe_b64encode(json.dumps(export).encode()).decode())
        country = {"server_country_code": "DE", "server_country_name": "Germany", "available_protocols": ["awg"]}
        vpn = native_vpn((FIXTURES / "awg31.conf").read_text())
        premium._request = AsyncMock(
            side_effect=[
                {"data": {"available_countries": [country]}},
                {"data": {"config": vpn}, "private_key": "A" * 43 + "="},
            ]
        )
        subscription = await premium.import_subscription(source)
        validate_profiles(self.root)
        await premium.select(subscription["id"], "DE")
        validate_profiles(self.root)
        path = premium._path(subscription["id"])
        path.write_text(json.dumps({**json.loads(path.read_bytes()), "vpn": "synthetic-secret"}))
        with self.assertRaisesRegex(ValueError, "^Invalid legacy VPN data$"):
            validate_profiles(self.root)
        self.assertEqual(premium._request.await_count, 2)
