"""Offline checks on the installer's private, link-free copy of desktop-owned data."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from uuid import UUID

from .errors import VDeckError
from .models import ConnectionMetadata, PersistentState, Protocol
from .parsers import ParsedConfig, parse_amnezia_vpn, parse_openvpn, parse_wireguard_text
from .security import ensure_regular_file
from .xray_config import normalize_xray


def _require(valid: bool) -> None:
    if not valid:
        raise ValueError("Invalid stored profile")


def _record(path: Path) -> dict[str, Any]:
    value = json.loads(ensure_regular_file(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Invalid stored record")
    return value


def _wireguard(text: str, protocol: Protocol, info: dict[str, Any]) -> ParsedConfig:
    # V-Deck strips interface-only settings before saving the setconf input.
    # Reconstruct them in memory, then check both parts against the import parser.
    fields = "Address = " + ", ".join(info["interface_addresses"]) + "\n"
    if info["dns_servers"]:
        fields += "DNS = " + ", ".join(info["dns_servers"]) + "\n"
    if info.get("mtu") is not None:
        _require(type(info["mtu"]) is int)
        fields += f"MTU = {info['mtu']}\n"
    header = re.search(r"(?im)^[ \t]*\[\s*interface\s*\][ \t]*\n", text)
    if not header:
        raise ValueError("Missing interface")
    return parse_wireguard_text(text[: header.end()] + fields + text[header.end() :], protocol)


def _connection(directory: Path) -> None:
    meta = ConnectionMetadata.from_dict(_record(directory / "metadata.json"))
    _require(directory.name == meta.id == str(UUID(meta.id)))
    _require(isinstance(meta.display_name, str) and 0 < len(meta.display_name) <= 120)
    _require(isinstance(meta.created_at, str) and isinstance(meta.updated_at, str))
    _require(meta.last_used_at is None or isinstance(meta.last_used_at, str))
    protocol = Protocol(meta.protocol)
    if meta.premium_id is not None:
        _require(protocol == Protocol.AMNEZIAWG and bool(re.fullmatch("[0-9a-f]{32}", meta.premium_id)))
    config = directory / "config"
    if meta.import_error and not config.exists():
        # Failed historical imports are metadata-only placeholders.
        return
    text = ensure_regular_file(config).read_text(encoding="utf-8")
    info = _record(directory / "runtime-info.json")
    if protocol == Protocol.OPENVPN:
        parsed = parse_openvpn(config)
    elif protocol == Protocol.XRAY:
        # Only the normalized outbound survives import. DNS is stored separately.
        doc = json.loads(text)
        outbound, endpoints, dns = normalize_xray(json.dumps({**doc, "dns": {"servers": info["dns_servers"]}}))
        _require(doc == {"outbounds": [outbound]})
        _require(info["endpoints"] == endpoints and info["dns_servers"] == dns)
        _require(info["interface_addresses"] == ["198.18.0.1/32", "fdfe:dcba:9876::1/128"])
        _require(info["allowed_ips"] == ["0.0.0.0/0", "::/0"] and info["mtu"] == 1500)
        return
    else:
        parsed = _wireguard(text, protocol, info)
    _require(parsed.runtime_config == text)
    for field in ("interface_addresses", "dns_servers", "mtu", "allowed_ips", "endpoints"):
        _require(info.get(field) == getattr(parsed, field))


def _subscription(path: Path) -> None:
    record = _record(path)
    key = record["api_key"]
    _require(isinstance(key, str) and 8 <= len(key) <= 4096)
    _require(path.stem == record["id"] == hashlib.sha256(key.encode()).hexdigest()[:32])
    _require(str(UUID(record["installation_uuid"])) == record["installation_uuid"])
    _require(isinstance(record["service_type"], str) and isinstance(record["user_country_code"], str))
    if record.get("connection_id") is not None:
        _require(str(UUID(record["connection_id"])) == record["connection_id"])
    if record.get("vpn") is not None:
        parse_amnezia_vpn(record["vpn"])


def validate_profiles(profiles: Path) -> None:
    """Check staged data only. Never make a request, start a tunnel or log file contents."""
    try:
        settings = profiles / "state/state.json"
        if settings.exists():
            state = PersistentState.from_dict(_record(settings))
            _require(state.desired_state == "OFF" and state.active_connection_id is None)
            _require(state.language in ("automatic", "ru", "en") and state.notifications in ("all", "errors", "off"))
            _require(all(type(x) is bool for x in (state.kill_switch, state.auto_connect, state.update_prereleases)))
            if state.last_active_connection_id is not None:
                _require(str(UUID(state.last_active_connection_id)) == state.last_active_connection_id)
        configs = profiles / "configs"
        if configs.exists():
            for child in configs.iterdir():
                if child.is_dir() and not child.name.startswith("."):
                    _connection(child)
        for path in (profiles / "premium").glob("*.json"):
            _subscription(path)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, VDeckError):
        # JSON and parser errors can contain private paths and credential material.
        raise ValueError("Invalid legacy VPN data") from None
