"""Allowlisted Premium account data and short-lived device selections."""

from __future__ import annotations

import re
import secrets
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .errors import VDeckError
from .storage import utc_now

_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_COUNTRY = re.compile(r"[A-Za-z0-9_-]{2,32}")
_MAX_DEVICES = 256
_TOKEN_TTL = 300


def _date(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})?)?",
        raw,
    ):
        return None
    try:
        # Python 3.10 requires either three or six fractional digits.
        normalized = re.sub(r"\.([0-9]+)", lambda m: "." + m[1][:6].ljust(6, "0"), raw)
        return datetime.fromisoformat(normalized.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _timestamp(raw: Any) -> str | None:
    parsed = _date(raw)
    if not parsed:
        return None
    return str(raw) if len(raw) == 10 else parsed.isoformat()


def _count(data: dict[str, Any], key: str) -> int | None:
    count = data.get(key)
    minimum = 1 if key == "max_device_count" else 0
    return count if type(count) is int and minimum <= count <= 100000 else None


def _status(data: dict[str, Any]) -> str:
    end = _date(data.get("subscription_end_date"))
    if end is not None:
        return "active" if end > datetime.now(timezone.utc) else "expired"
    return "expired" if data.get("expired_by_server") is True else "unknown"


def renewal_status(value: dict[str, Any]) -> str:
    # The gateway uses an advisory renewal hint, never a source of UI status.
    if _status(value) == "expired":
        return "expired"
    end = _date(value.get("subscription_end_date"))
    return "expire_soon" if end and end <= datetime.now(timezone.utc) + timedelta(days=30) else "active"


def store_summary(value: dict[str, Any], data: dict[str, Any]) -> None:
    """Never store issued_configs or copy the whole account response to disk."""
    value.update(
        subscription_end_date=_timestamp(data.get("subscription_end_date")),
        active_device_count=_count(data, "active_device_count"),
        max_device_count=_count(data, "max_device_count"),
        account_checked_at=utc_now(),
        account_stale=False,
    )
    value.pop("expired_by_server", None)


def summary(value: dict[str, Any]) -> dict[str, Any]:
    checked = _date(value.get("account_checked_at"))
    stale = not checked or not timedelta(0) <= datetime.now(timezone.utc) - checked < timedelta(hours=24)
    return {
        "subscription_status": _status(value),
        "subscription_end_date": _timestamp(value.get("subscription_end_date")),
        "active_device_count": _count(value, "active_device_count"),
        "max_device_count": _count(value, "max_device_count"),
        "account_checked_at": checked.isoformat() if checked else None,
        "account_stale": stale or value.get("account_stale") is True,
    }


def _invalid_list() -> VDeckError:
    return VDeckError("PREMIUM_DEVICES_UNAVAILABLE", "Device list unavailable or incomplete")


def _changed() -> VDeckError:
    return VDeckError("PREMIUM_DEVICE_CHANGED", "Refresh the list and confirm the device again")


@dataclass(frozen=True)
class Device:
    installation: str
    country: str
    os_version: str
    downloaded: str | None
    current: bool
    eligible: bool


def parse_devices(data: dict[str, Any], owner: str) -> list[Device]:
    configs = data.get("issued_configs")
    if (
        not isinstance(configs, list)
        or len(configs) > _MAX_DEVICES
        or not isinstance(owner, str)
        or not _ID.fullmatch(owner)
        or not owner.strip("0-")
    ):
        raise _invalid_list()
    rows = []
    for item in configs:
        if not isinstance(item, dict) or not isinstance(item.get("source_type"), str):
            raise _invalid_list()
        # Separately issued files use a different target and revoke operation.
        if item["source_type"] != "gateway_account":
            continue
        installation = item.get("installation_uuid")
        if not isinstance(installation, str) or not _ID.fullmatch(installation) or not installation.strip("0-"):
            raise _invalid_list()
        rows.append((installation.lower(), item))
    counts = Counter(uid[-6:] for uid, _ in rows)
    result = []
    for uid, item in rows:
        country = item.get("server_country_code")
        if not isinstance(country, str) or not _COUNTRY.fullmatch(country):
            country = ""
        system = item.get("os_version")
        if not isinstance(system, str) or not re.fullmatch(r"[\w .()+/-]{1,48}", system) or _ID.search(system):
            system = ""
        current = uid == owner.lower()
        result.append(
            Device(
                uid,
                country,
                system.strip(),
                _timestamp(item.get("last_downloaded")),
                current,
                not current and bool(country) and counts[uid[-6:]] == 1,
            )
        )
    return result


class DeviceSelections:
    """RPC gets opaque handles, never provider UUIDs or caller-chosen revoke targets."""

    def __init__(self) -> None:
        self._tokens: dict[str, tuple[float, str, Device]] = {}

    def _prune(self) -> None:
        now = time.monotonic()
        self._tokens = {k: v for k, v in self._tokens.items() if now < v[0]}

    def discard(self, subscription: str, installation: str | None = None) -> None:
        self._tokens = {
            k: v
            for k, v in self._tokens.items()
            if v[1] != subscription or (installation is not None and v[2].installation != installation)
        }

    def present(self, subscription: str, devices: list[Device]) -> list[dict[str, Any]]:
        self._prune()
        result = []
        for device in devices:
            token = secrets.token_hex(16)
            self._tokens[token] = (time.monotonic() + _TOKEN_TTL, subscription, device)
            result.append(
                dict(
                    token=token,
                    os_version=device.os_version,
                    country=device.country,
                    current=device.current,
                    can_revoke=device.eligible,
                    last_downloaded=device.downloaded,
                    label=device.installation[-6:].upper(),
                )
            )
        while len(self._tokens) > 2 * _MAX_DEVICES:
            del self._tokens[next(iter(self._tokens))]
        return result

    def consume(self, subscription: str, token: str) -> Device:
        self._prune()
        entry = self._tokens.get(token)
        if not entry or entry[1] != subscription:
            raise _changed()
        selected = entry[2]
        if selected.current or not selected.eligible:
            del self._tokens[token]
            raise VDeckError("PREMIUM_DEVICE_PROTECTED", "This device cannot be unlinked here")
        self.discard(subscription, selected.installation)
        return selected

    @staticmethod
    def confirm(selected: Device, refreshed: list[Device]) -> None:
        if not selected.eligible or selected.current or selected not in refreshed:
            raise _changed()
