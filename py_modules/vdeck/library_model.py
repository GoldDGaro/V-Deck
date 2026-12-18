"""Steam Library client state. The only source of VPN state is the shared service."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__
from .i18n import resolve_language
from .library_preferences import ANIMATIONS, LaunchPreferences
from .release_version import version_key

Data = dict[str, Any]
PROTOCOLS = {"wireguard": "WireGuard", "amneziawg": "AmneziaWG", "openvpn": "OpenVPN", "xray": "Xray"}
FORMATS = {".conf", ".ovpn", ".vpn", ".json", ".txt", ".vless"}
TRANSITIONS = {"CONNECTING", "DISCONNECTING"}
PREMIUM_PAGES = {"account", "locations", "country", "devices", "unlink"}


def premium_date(value: Any, *, with_time: bool = False) -> str:
    """Date-only values are calendar days. Show timestamps in the user's time zone."""
    if not isinstance(value, str) or not value:
        return "—"
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if len(value) == 10:
            return stamp.strftime("%d.%m.%Y")
        return stamp.astimezone().strftime("%d.%m.%Y %H:%M" if with_time else "%d.%m.%Y")
    except (ValueError, OverflowError, OSError):
        return "—"


@dataclass(frozen=True)
class Request:
    method: str
    args: tuple[Any, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class Row:
    key: str
    title: str
    description: str = ""
    value: str = ""


@dataclass(frozen=True)
class Release:
    version: str
    sha256: str
    size: int
    prerelease: bool

    @classmethod
    def read(cls, reply: Data, previews: bool) -> Release | None:
        version, digest, size = reply.get("version"), reply.get("sha256"), reply.get("size")
        if (
            not isinstance(version, str)
            or not version_key(version)
            or not isinstance(digest, str)
            or not re.fullmatch("[a-f0-9]{64}", digest)
            or type(size) is not int
            or size <= 0
            or (reply.get("prerelease") and not previews)
        ):
            return None
        return cls(version, digest, size, bool(reply.get("prerelease")))


class Library:
    """Navigation and commands independent of the graphics and transport libraries."""

    def __init__(self) -> None:
        self.language = resolve_language("automatic")
        self.launch = LaunchPreferences.load()
        self.snapshot: Data = {}
        self.runtime: Data = {}
        self.settings: Data = {}
        self.profiles: dict[str, Data] = {}
        self.page = "home"
        self.index = 0
        self.home_focus = ""
        self.after_refresh = ""
        self.switch_to = ""
        self.switch_from = ""
        self.notice = ""
        self.warning = False
        self.busy: Request | None = None
        self.closing = False
        self.folder = Path.home()
        self.files: list[Path] = []
        self.file_rows: list[Row] = []
        self.path = ""
        self.validation: Data = {}
        self.credentials: dict[str, str] = {}
        self.editing = ""
        self.draft = ""
        self.subscriptions: dict[str, Data] = {}
        self.subscription: Data = {}
        self.country: Data = {}
        self.devices: list[Data] | None = None
        self.unlink_target: Data | None = None
        self.diagnostics: Data = {}
        self.diagnostic_id = ""
        self.unavailable = False
        self.refreshing = False
        self.release: Release | None = None
        self.update_step = "idle"
        self.received = 0
        self.confirmed_session: tuple[str, str] | None = None
        self.updated_from = ""
        self.failed_version = ""

    def tr(self, ru: str, en: str) -> str:
        return ru if self.language == "ru" else en

    @property
    def active(self) -> str:
        return self.runtime.get("connection_id") or self.settings.get("active_connection_id") or ""

    @property
    def state(self) -> str:
        return "CHECKING" if self.refreshing else self.runtime.get("state", "UNKNOWN")

    def message(self, text: str, *, warning: bool = False) -> None:
        self.notice = text
        self.warning = warning

    def reason(self, code: str, details: Data | None = None) -> str:
        t = self.tr
        if code == "CORE_UNAVAILABLE":
            return t("Нет связи со службой V-Deck. Повторите позже.", "Cannot reach V-Deck service. Try again later.")
        if code.startswith(("CONFIG_", "AMNEZIA_", "XRAY_CONFIG", "IMPORT_")):
            return t("Проверьте формат и доступность файла VPN.", "Check the format and location of the VPN file.")
        if code == "UPDATE_STORAGE":
            # The Library app is always installed by the shared Setup.
            warning = t(
                "Мало места в системном разделе /var. Игры хранятся отдельно.",
                "Low space on system partition /var. Games use separate storage.",
            )
            if details:
                needed, free = details.get("needed_mib"), details.get("free_mib")
                if type(needed) is int and type(free) is int and 0 <= free < needed <= 9999:
                    warning += t(
                        f" Нужно {needed} МиБ, свободно {free} МиБ.",
                        f" Requires {needed} MiB, {free} MiB free.",
                    )
            return warning
        if code.startswith("UPDATE_"):
            return {
                "UPDATE_NETWORK": t("Проверьте доступ к GitHub.", "Check access to GitHub."),
                "UPDATE_RATE_LIMIT": t("GitHub ограничил запросы. Повторите позже.", "GitHub limit. Try again later."),
                "UPDATE_SIGNATURE": t("Не удалось подтвердить подпись.", "Could not verify the release signature."),
                "UPDATE_INVALID": t("Файл не прошёл проверку.", "Package verification failed."),
                "UPDATE_CHANGED": t("Проверьте обновления ещё раз.", "Check for updates again."),
                "UPDATE_SESSION_CHANGED": t("Сеанс VPN изменился. Повторите.", "VPN session changed. Try again."),
                "UPDATE_PERMISSIONS": t(
                    "Запись в папку обновлений недоступна. Проверьте права доступа.",
                    "Cannot write to the update folder. Check folder permissions.",
                ),
                "UPDATE_IO": t(
                    "Ошибка чтения или записи обновления. Повторите попытку.",
                    "Could not read or write the update. Try again.",
                ),
                "UPDATE_BUSY": t("Обновление уже выполняется.", "Update already in progress."),
                "UPDATE_CANCELLED": t("Загрузка отменена.", "Download cancelled."),
                "UPDATE_DISCONNECT_FAILED": t("Не удалось отключить VPN.", "Could not disconnect VPN."),
                "UPDATE_VPN_ACTIVE": t("Сначала завершите отключение VPN.", "Finish disconnecting the VPN first."),
                "UPDATE_INSTALL_FAILED": t("Не удалось запустить установку.", "Failed to start installation."),
            }.get(code, t("Ошибка обновления. Повторите позже.", "Update failed. Try again later."))
        if code == "PREMIUM_DISCONNECT_REQUIRED":
            return t("Сначала отключите VPN.", "Disconnect the VPN first.")
        if code == "PREMIUM_DEVICE_LIMIT":
            return t(
                "Достигнут лимит. Откройте «Активные устройства» и освободите место.",
                "Device limit reached. Open Active devices to free a slot.",
            )
        if code in {"PREMIUM_DEVICE_CHANGED", "PREMIUM_DEVICE_PROTECTED"}:
            return t("Устройство недоступно. Обновите список.", "Device unavailable. Refresh the list.")
        if code == "PREMIUM_DEVICES_UNAVAILABLE":
            return t("Список устройств недоступен. Повторите позже.", "Device list unavailable. Try again later.")
        if code == "PREMIUM_SUBSCRIPTION_INVALID":
            return t("Выберите файл с ключом подписки Premium.", "Choose a Premium subscription key file.")
        if code == "PREMIUM_NO_AWG_LOCATIONS":
            return t("Нет доступных стран для AmneziaWG.", "No AmneziaWG locations available.")
        if code == "PREMIUM_REQUEST_UNCERTAIN":
            return t("Не удалось подтвердить результат. Обновите данные.", "Result unknown. Refresh your account.")
        if code == "PREMIUM_SUBSCRIPTION_EXPIRED":
            return t("Срок подписки Premium истёк.", "Your Premium subscription has expired.")
        if code.startswith("PREMIUM_"):
            return t("Проверьте подписку Premium и доступ к сети.", "Check your Premium subscription and network.")
        if code in {"CREDENTIALS_REQUIRED", "PASSPHRASE_REQUIRED", "PASSPHRASE_INVALID", "OPENVPN_AUTH_FAILED"}:
            return t("Проверьте данные входа VPN.", "Check your VPN credentials.")
        if code == "CLEANUP_PENDING":
            return t("Завершите отключение VPN.", "Finish disconnecting the VPN.")
        if code == "RECOVERY_EXHAUSTED":
            return t("Проверьте Wi-Fi и повторите подключение.", "Check Wi-Fi and retry the connection.")
        if code == "HANDSHAKE_TIMEOUT":
            return t("Сервер VPN не отвечает.", "The VPN server did not respond.")
        if code.startswith("DNS_"):
            return t("Сбой DNS. Проверьте сеть.", "DNS failed. Check your network.")
        return t("Не удалось выполнить действие. Проверьте сеть.", "Action failed. Check your network and try again.")

    def go(self, page: str, focus: str = "") -> None:
        if self.page == "home" and page != "home":
            self.home_focus = self.selected.key
        if page != "unlink":
            self.unlink_target = None
        if page not in {"devices", "unlink"}:
            self.devices = None
        if page not in {"country", "devices", "unlink"}:
            self.country = {}
        self.message("")
        self.page = page
        self.select(focus or (self.home_focus if page == "home" else ""))
        if page != "import":
            self.credentials.clear()
            self.draft = self.editing = ""

    def select(self, key: str) -> None:
        self.index = next((i for i, row in enumerate(self.rows()) if row.key == key), 0)

    @property
    def selected(self) -> Row:
        rows = self.rows()
        self.index = min(self.index, len(rows) - 1)
        return rows[self.index]

    def _profile(self, profile: Data) -> Row:
        t = self.tr
        profile_id = profile["id"]
        detail = PROTOCOLS.get(profile["protocol"], "VPN")
        if profile.get("premium_country"):
            detail += "   /   " + profile["premium_country"].upper()
        if profile.get("favorite"):
            detail += t("   ·   Избранное", "   ·   Favorite")
        action = t("Подключить", "Connect")
        if self.active and self.active != profile_id and self.state in {"CONNECTED", "RECOVERING"}:
            action = t("Сменить", "Switch")
        if self.state in TRANSITIONS or self.refreshing:
            action = t("Подождите", "Please wait")
        elif profile_id == self.active and self.state == "ERROR":
            action = (
                t("Повторить", "Retry")
                if self.runtime.get("error_code") == "RECOVERY_EXHAUSTED"
                else t("Сбросить", "Reset")
            )
        elif profile_id == self.active and self.state in {"CONNECTED", "RECOVERING"}:
            action = t("Отключить", "Disconnect")
        return Row("profile:" + profile_id, profile["display_name"], detail, action)

    def rows(self) -> list[Row]:
        t = self.tr
        if self.page == "updates":
            return self._update_rows()
        if not self.snapshot and self.page != "settings":
            return [
                Row("refresh", t("Повторить", "Retry") if self.unavailable else t("Загрузка…", "Loading…")),
                Row("settings", t("Настройки", "Settings"), t("Заставка и звук", "Startup animation and sound"), "›"),
            ]
        if self.page == "home":
            rows = [self._profile(p) for p in sorted(self.profiles.values(), key=lambda p: not p.get("favorite"))]
            if self.state == "ERROR":
                if self.runtime.get("error_code") == "RECOVERY_EXHAUSTED":
                    rows.insert(
                        0,
                        Row(
                            "stop",
                            t("Отключить VPN", "Disconnect VPN"),
                            t("Остановить восстановление", "Stop recovery"),
                        ),
                    )
                elif self.runtime.get("can_reset_error") or self.runtime.get("cleanup_items"):
                    label = (
                        t("Сбросить ошибку", "Clear error")
                        if self.runtime.get("can_reset_error")
                        else t("Завершить отключение", "Finish disconnecting")
                    )
                    rows.insert(0, Row("cleanup", label, t("Выключить VPN", "Turn off VPN")))
            return [
                *rows,
                Row("add", t("Добавить VPN", "Add VPN"), t("Файл или ключ Premium", "File or Premium key"), "+"),
                Row(
                    "premium", "Amnezia Premium", t("Страны, подписка и устройства", "Locations, plan and devices"), "›"
                ),
                Row("settings", t("Настройки", "Settings"), "V-Deck", "›"),
            ]
        if self.page == "settings":

            def toggle(key: str, title: str, detail: str) -> Row:
                value = t("Вкл.", "On") if self.settings.get(key) else t("Выкл.", "Off")
                return Row(key, title, detail, value)

            animations = {"prism": t("Призма", "Prism"), "eclipse": t("Затмение", "Eclipse"), "off": t("Выкл.", "Off")}
            launch_rows = [
                Row(
                    "launch_animation",
                    t("Заставка", "Startup animation"),
                    t("При запуске из библиотеки Steam", "When opening from the Steam Library"),
                    animations[self.launch.animation],
                ),
                Row(
                    "launch_sound",
                    t("Звук заставки", "Startup sound"),
                    t("Только при показе заставки", "Only when the animation plays"),
                    t("Вкл.", "On") if self.launch.sound else t("Выкл.", "Off"),
                ),
            ]
            if not self.snapshot:
                return launch_rows
            lang = {"ru": "Русский", "en": "English", "automatic": t("Авто", "Auto")}
            return [
                toggle(
                    "auto_connect", t("Автоподключение", "Auto-connect"), t("При запуске системы", "On system startup")
                ),
                toggle("kill_switch", "Kill Switch", t("Защита при обрыве VPN", "Block traffic on VPN loss")),
                Row("language", t("Язык", "Language"), "", lang.get(self.settings.get("language", ""), "")),
                *launch_rows,
                Row("updates", t("Обновления", "Updates"), "GitHub", "›"),
            ]
        if self.page == "files":
            return self.file_rows or [
                Row("back", t("Здесь нет файлов VPN", "No VPN files here"), t("Вернуться", "Go back"))
            ]
        if self.page == "import":
            if self.validation.get("code") == "PREMIUM_IMPORT_REQUIRED":
                return [
                    Row("back", t("Отмена", "Cancel")),
                    Row(
                        "authorize",
                        t("Добавить подписку", "Add subscription"),
                        t("Передать ключ Amnezia", "Send key to Amnezia"),
                    ),
                ]
            fields = []
            if self.validation.get("requires_username_password"):
                fields.extend([("username", t("Имя пользователя", "Username")), ("password", t("Пароль", "Password"))])
            if self.validation.get("requires_key_passphrase"):
                fields.append(("passphrase", t("Пароль ключа", "Key passphrase")))
            result = []
            for key, title in fields:
                text = self.draft if self.editing == key else self.credentials.get(key, "")
                visible = text if key == "username" else "•" * min(len(text), 16)
                result.append(
                    Row(key, title, visible or t("Ввести", "Enter"), "Steam + X" if self.editing == key else "›")
                )
            return [
                *result,
                Row("save", t("Сохранить профиль", "Save profile"), self.validation.get("display_name", "")),
            ]
        if self.page == "premium" or self.page in PREMIUM_PAGES:
            return self._premium_rows()
        if self.page == "switch":
            name = self.profiles.get(self.switch_to, {}).get("display_name", "")
            return [
                Row("back", t("Отмена", "Cancel")),
                Row("confirm_switch", t("Сменить профиль", "Switch profile"), name),
            ]
        if self.page == "kill":
            return [
                Row("back", t("Отмена", "Cancel")),
                Row("enable", t("Включить Kill Switch", "Enable Kill Switch")),
            ]
        if self.page == "diagnostics":
            names = {
                "tunnel": t("Туннель", "Tunnel"),
                "internet": t("Интернет через VPN", "VPN internet"),
                "routing": t("Маршруты", "Routing"),
                "traffic": t("Трафик", "Traffic"),
            }
            return [
                Row(
                    "inspect",
                    t("Запустить проверку", "Run diagnostics"),
                    self.diagnostic_id and self.profiles.get(self.diagnostic_id, {}).get("display_name", ""),
                ),
                *[
                    Row(
                        "inspect:" + name,
                        names.get(name, name.upper()),
                        check.get("detail", ""),
                        check.get("status", ""),
                    )
                    for name, check in self.diagnostics.get("checks", {}).items()
                ],
            ]
        raise ValueError(self.page)

    def _premium_rows(self) -> list[Row]:
        t = self.tr
        if self.page == "premium":
            return [
                Row("sub:" + sub["id"], f"Amnezia Premium {i}", (sub.get("country") or "").upper(), "›")
                for i, sub in enumerate(self.subscriptions.values(), 1)
            ] + [Row("add", t("Добавить VPN", "Add VPN"), t("Выберите файл .vpn", "Choose a .vpn file"), "+")]
        devices = Row(
            "devices",
            t("Активные устройства", "Active devices"),
            t("Открыть список и освободить место", "View devices and free a slot"),
            "›",
        )
        locations = self.subscription.get("locations") or []
        if self.page == "account":
            region = (self.subscription.get("country") or "").upper()
            count = len(locations)
            status = (
                t(f"Доступно стран — {count}", f"Available locations — {count}")
                if count
                else t("Нет доступных стран для AmneziaWG", "No AmneziaWG locations available")
            )
            return [
                Row("locations", t("Выбрать страну", "Choose country"), status, region or "›"),
                devices,
                Row(
                    "load", t("Обновить данные", "Refresh account"), t("Подписка и список стран", "Plan and locations")
                ),
                Row(
                    "add",
                    t("Добавить подписку", "Add subscription"),
                    t("Выберите файл .vpn", "Choose a .vpn file"),
                    "+",
                ),
            ]
        if self.page == "locations":
            return [
                Row(
                    "region:" + loc["code"],
                    loc["name"] or loc["code"],
                    loc["code"].upper(),
                    t("Выбрано", "Selected") if loc["code"] == self.subscription.get("country") else "›",
                )
                for loc in locations
            ] + [Row("load", t("Обновить список стран", "Refresh locations"))]
        if self.page == "country":
            return [
                Row("back", t("Отмена", "Cancel")),
                Row(
                    "choose",
                    t("Получить конфигурацию", "Get configuration"),
                    self.country["name"] or self.country["code"],
                ),
                devices,
            ]
        if self.page == "devices":
            rows = [Row("refresh_devices", t("Обновить список", "Refresh devices"), "Amnezia Premium")]
            if self.devices == []:
                rows.append(Row("back", t("Активных устройств нет", "No active devices"), t("Вернуться", "Go back")))
            for i, device in enumerate(self.devices or []):
                value = "›" if self._can_unlink(device) else t("Защищено", "Protected")
                if device.get("current"):
                    value = t("Этот Deck", "This Deck")
                rows.append(
                    Row(
                        f"device:{i}",
                        self.device_title(device),
                        self.device_details(device),
                        value,
                    )
                )
            return rows
        if self.page == "unlink" and self.unlink_target:
            return [
                Row("back", t("Отмена", "Cancel"), t("Оставить устройство", "Keep this device")),
                Row("unlink", t("Отвязать устройство", "Unlink device"), self.device_title(self.unlink_target)),
            ]
        raise ValueError(self.page)

    def device_title(self, device: Data) -> str:
        return device.get("os_version") or self.tr("Устройство", "Device")

    @staticmethod
    def device_details(device: Data) -> str:
        return "   ·   ".join(
            filter(
                None,
                [
                    device.get("label"),
                    (device.get("country") or "").upper(),
                    premium_date(device.get("last_downloaded"), with_time=True),
                ],
            )
        )

    @staticmethod
    def _can_unlink(device: Data) -> bool:
        return (
            device.get("current") is False
            and device.get("can_revoke") is True
            and isinstance(device.get("token"), str)
            and bool(re.fullmatch("[a-f0-9]{32}", device["token"]))
        )

    def _activate_premium(self, key: str) -> None:
        if key.startswith("sub:"):
            self.subscription = self.subscriptions[key[4:]]
            self.go("account")
        elif key == "locations":
            self.go("locations", "region:" + (self.subscription.get("country") or ""))
        elif key == "load":
            self.request("premium_locations", self.subscription["id"])
        elif key.startswith("region:"):
            self.country = self.subscription["locations"][self.index]
            self.go("country")
        elif key == "choose":
            self.request("premium_select", self.subscription["id"], self.country["code"])
        elif key in {"devices", "refresh_devices"}:
            self.devices = None
            self.go("devices")
            self.request("premium_devices", self.subscription["id"])
        elif key.startswith("device:") and self.devices:
            device = self.devices[self.index - 1]
            if not self._can_unlink(device):
                self.message(self.tr("Это устройство защищено от отвязки.", "This device cannot be unlinked."))
                return
            self.unlink_target = device.copy()
            self.go("unlink")
        elif key == "unlink" and self.unlink_target:
            # Consume the explicit selection before dispatch, even if the RPC fails.
            device = self.unlink_target
            valid = self._can_unlink(device) and device in (self.devices or [])
            self.devices = None
            self.go("devices")
            if valid:
                self.request("premium_revoke_device", self.subscription["id"], device["token"])
            else:
                self.message(self.reason("PREMIUM_DEVICE_CHANGED"), warning=True)

    def _apply_premium(self, request: Request, reply: Data) -> None:
        method, t = request.method, self.tr
        if method in {"premium_locations", "premium_devices", "premium_revoke_device", "premium_select"} and (
            not request.args or request.args[0] != self.subscription.get("id")
        ):
            return
        if not reply.get("success"):
            code = reply.get("code", "")
            if method in {"premium_locations", "premium_devices", "premium_revoke_device"} or (
                method == "premium_select"
                and code in {"PREMIUM_DEVICE_LIMIT", "PREMIUM_REQUEST_UNCERTAIN", "PREMIUM_SUBSCRIPTION_EXPIRED"}
            ):
                self.subscription["account_stale"] = True
                if code == "PREMIUM_SUBSCRIPTION_EXPIRED" and self.subscription.get("subscription_status") != "expired":
                    self.subscription.update(subscription_status="expired", subscription_end_date=None)
            if method in {"premium_devices", "premium_revoke_device"}:
                self.devices = None
                self.go("devices")
            if method == "premium_revoke_device" and code in {"PREMIUM_REQUEST_UNCERTAIN", "CORE_UNAVAILABLE"}:
                self.message(
                    t(
                        "Результат отвязки неизвестен. Обновите список перед повторной попыткой.",
                        "Unlink result unknown. Refresh the device list before trying again.",
                    ),
                    warning=True,
                )
                return
            if method == "premium_select" and code == "PREMIUM_DEVICE_LIMIT":
                self.select("devices")
            self.message(self.reason(code), warning=True)
            return
        if method == "premium_select":
            self.after_refresh = "profile:" + reply["connection"]["id"]
            self.go("home", self.after_refresh)
            return
        if method == "premium_subscriptions":
            self.subscriptions = {s["id"]: s for s in reply["subscriptions"]}
            if len(self.subscriptions) == 1:
                self.subscription = next(iter(self.subscriptions.values()))
                self.go("account")
            else:
                self.go("premium")
            return
        sub = reply.get("subscription")
        if (
            not isinstance(sub, dict)
            or not sub.get("id")
            or (method != "premium_import" and sub.get("id") != self.subscription.get("id"))
        ):
            self.message(self.reason("PREMIUM_RESPONSE_INVALID"), warning=True)
            return
        self.subscription = self.subscriptions[sub["id"]] = sub
        if method == "premium_import":
            self.go("account")
        elif method == "premium_locations":
            self.go(self.page, "load" if self.page == "account" else "")
            self.message(t("Данные обновлены.", "Account refreshed."))
        elif method in {"premium_devices", "premium_revoke_device"}:
            devices = reply.get("devices")
            self.devices = devices if isinstance(devices, list) else None
            if self.devices is None:
                self.message(self.reason("PREMIUM_DEVICES_UNAVAILABLE"), warning=True)
            elif method == "premium_revoke_device":
                if self.country:
                    if self.country["code"] in {loc["code"] for loc in sub.get("locations") or []}:
                        self.go("country")
                    else:
                        self.go("locations")
                self.message(t("Устройство отвязано.", "Device unlinked."))

    def _update_rows(self) -> list[Row]:
        t = self.tr
        step, release = self.update_step, self.release
        if step in {"installing", "reopen"}:
            title = (
                t("Установка обновления…", "Installing update…")
                if step == "installing"
                else t("Запустите V-Deck заново", "Reopen V-Deck")
            )
            return [Row("close", t("Закрыть приложение", "Close app"), title)]
        if not self.snapshot:
            return [Row("refresh", t("Повторить", "Retry"))]
        rows = []
        if release:
            version = "V-Deck " + release.version
            if step == "confirm":
                disconnect = bool(self.confirmed_session and self.confirmed_session[0])
                return [
                    Row("back", t("Отмена", "Cancel")),
                    Row(
                        "prepare_update",
                        t("Отключить VPN и установить", "Disconnect VPN and install")
                        if disconnect
                        else t("Подтвердить установку", "Confirm installation"),
                        version,
                    ),
                ]
            units = t("МБ", "MB")
            size = f"{release.size / 1048576:.1f} {units}"
            if step == "downloading":
                title = t("Проверка файла…", "Verifying…") if self.received == release.size else version
                return [
                    Row("progress", title, f"{self.received / 1048576:.1f} / {size}", f"{self.progress}%"),
                    Row("cancel_update", t("Отменить загрузку", "Cancel download")),
                ]
            if step == "ready":
                rows.append(Row("install", t("Установить", "Install"), version))
            else:
                rows.append(Row("download_update", t("Скачать", "Download"), version, size))
        details = t(f"Установлена {__version__}", f"Installed {__version__}")
        if self.failed_version:
            details = t(f"Не установлена {self.failed_version}", f"Could not install {self.failed_version}")
        elif self.updated_from:
            details = t(f"Обновлено с {self.updated_from}", f"Updated from {self.updated_from}")
        rows.append(Row("check_update", t("Проверить обновления", "Check for updates"), details, "GitHub"))
        enabled = self.settings.get("update_prereleases")
        rows.append(
            Row(
                "update_prereleases",
                t("Предварительные версии", "Pre-releases"),
                t("Включая тестовые сборки", "Include test builds"),
                t("Вкл.", "On") if enabled else t("Выкл.", "Off"),
            )
        )
        return rows

    @property
    def progress(self) -> int:
        return self.received * 100 // self.release.size if self.release else 0

    def update_progress(self, event: Data) -> bool:
        received = event.get("received")
        if (
            self.page != "updates"
            or self.update_step != "downloading"
            or not self.release
            or event.get("sha256") != self.release.sha256
            or event.get("size") != self.release.size
            or type(received) is not int
            or not self.received < received <= self.release.size
        ):
            return False
        self.received = received
        return True

    def _update_session(self) -> tuple[str, str] | None:
        if self.runtime.get("checking_network"):
            return None
        if self.state == "CONNECTED" and self.runtime.get("connection_id") and self.runtime.get("started_at"):
            return self.active, self.runtime["started_at"]
        if (
            self.state == "DISCONNECTED"
            and not self.active
            and self.settings.get("desired_state") == "OFF"
            and not any(self.runtime.get(k) for k in ("firewall_active", "ipv6_guard", "interface", "cleanup_items"))
            and self.runtime.get("error_code") != "CLEANUP_PENDING"
        ):
            return "", ""
        return None

    def discard_confirmation(self) -> None:
        if self.page in {"unlink", "devices"} and not self.busy:
            self.go("devices")
            self.devices = None
            self.message(self.tr("Обновите список устройств.", "Refresh the device list."))
        if self.update_step == "confirm":
            self.update_step = "ready"
            self.confirmed_session = None
            self.select("install")

    def _activate_update(self, key: str) -> None:
        if key == "close":
            self.closing = True
        elif key == "update_prereleases":
            self.request("set_update_prereleases", not self.settings.get(key))
        elif key in {"check_update", "cancel_update"}:
            self.request(key)
        elif self.release:
            target = (self.release.version, self.release.sha256)
            if key == "download_update":
                self.received = 0
                self.update_step = "downloading"
                self.request(key, *target)
            elif key == "install":
                self.confirmed_session = self._update_session()
                if self.confirmed_session is None:
                    self.message(self.reason("UPDATE_VPN_ACTIVE"), warning=True)
                    return
                self.message("")
                self.update_step = "confirm"
                self.select("back")
            elif key == "prepare_update":
                session = self.confirmed_session
                self.discard_confirmation()
                if session is None or session != self._update_session():
                    self.message(self.reason("UPDATE_SESSION_CHANGED"), warning=True)
                    return
                self.request(key, *target, *session)

    def _apply_update(self, request: Request, reply: Data) -> None:
        method, t = request.method, self.tr
        if method == "download_update" and (
            not self.release
            or request.args != (self.release.version, self.release.sha256)
            or self.update_step != "downloading"
        ):
            return
        if not reply.get("success"):
            code = reply.get("code", "")
            if method == "download_update":
                self.update_step = "available"
            if code in {"UPDATE_INVALID", "UPDATE_CHANGED", "UPDATE_SIGNATURE"}:
                self.release = None
                self.update_step = "idle"
            if code == "UPDATE_BUSY" and method != "get_update_status":
                self.request("get_update_status")
            if method == "prepare_update" and code == "CORE_UNAVAILABLE":
                # The service may restart before it can acknowledge the handoff.
                self.update_step = "installing"
                self.index = 0
                return
            if method != "get_update_status" or self.update_step != "installing":
                self.message(self.reason(code, reply), warning=code != "UPDATE_CANCELLED")
            return
        if method == "cancel_update":
            self.request("get_update_status")
            return
        if method == "get_update_status":
            self.updated_from = reply.get("updated_from", "")
            self.failed_version = reply.get("failed_version", "")
        if reply.get("installing"):
            self.update_step = "installing"
            self.message("")
            self.index = 0
            return
        if method == "prepare_update":
            self.message(self.reason("UPDATE_INSTALL_FAILED"), warning=True)
            return
        release = Release.read(reply, bool(self.settings.get("update_prereleases")))
        if not release or (method == "download_update" and release != self.release):
            self.release = None
            self.update_step = "idle"
            if reply.get("version") or method == "download_update":
                self.message(self.reason("UPDATE_INVALID"), warning=True)
            elif method == "check_update":
                self.message(t("Обновлений нет.", "No updates available."))
            elif self.failed_version:
                self.message(t("Обновление не установлено.", "Update was not installed."), warning=True)
            return
        if method == "check_update" and not (self.update_step == "ready" and self.release == release):
            self.update_step = "available"
        elif reply.get("downloading"):
            if self.release != release:
                self.received = 0
            self.update_step = "downloading"
        else:
            self.update_step = "ready"
        self.release = release
        self.update_progress(reply)
        if self.update_step != "downloading":
            self.index = 0

    def request(self, method: str, *args: Any) -> None:
        self.message("")
        self.busy = Request(method, args)

    def apply(self, request: Request, reply: Data) -> None:
        method = request.method
        if self.busy == request:
            self.busy = None
        if method == "get_snapshot":
            self._refresh(reply)
            return
        if method in {"check_update", "get_update_status", "download_update", "cancel_update", "prepare_update"}:
            if self.page == "updates" and self.update_step != "reopen":
                self._apply_update(request, reply)
            return
        if method.startswith("premium_"):
            self._apply_premium(request, reply)
            return
        if method == "validate_import" and (reply.get("success") or reply.get("code") == "PREMIUM_IMPORT_REQUIRED"):
            self.validation = reply
            self.go("import")
        elif not reply.get("success"):
            self.message(self.reason(reply.get("code", "")), warning=True)
        elif method == "import_connection":
            self.after_refresh = "profile:" + reply["connection"]["id"]
            self.go("home", self.after_refresh)
        elif method == "get_diagnostics":
            self.diagnostics = reply["diagnostics"]
            self.go("diagnostics")
        elif method == "update_settings":
            self.settings = reply["settings"]
            self.language = reply["resolved_language"]
            if self.page == "kill":
                self.go("settings", "kill_switch")
        elif method == "set_update_prereleases":
            self.settings["update_prereleases"] = request.args[0]
            self.release = None
            self.update_step = "idle"
            self.select("update_prereleases")

    def _refresh(self, reply: Data) -> None:
        self.refreshing = False
        key = self.after_refresh or self.selected.key
        self.after_refresh = ""
        if not reply.get("success"):
            self.unavailable = True
            if self.page not in {"settings", "updates"}:
                self.go("home")
            self.discard_confirmation()
            self.snapshot = self.runtime = self.settings = {}
            self.profiles = {}
            self.select(key)
            return
        self.unavailable = False
        self.snapshot = reply
        self.runtime = reply["runtime"]
        self.settings = reply["settings"]
        self.language = reply["resolved_language"]
        self.profiles = {p["id"]: p for p in reply["connections"]}
        if reply.get("version", __version__) != __version__:
            # A successful update can have been initiated in Decky, too.
            self.update_step = "reopen"
            self.go("updates")
            return
        if self.update_step == "confirm" and self.confirmed_session != self._update_session():
            self.discard_confirmation()
            self.message(self.reason("UPDATE_SESSION_CHANGED"), warning=True)
            return
        if (
            self.release
            and self.release.prerelease
            and not self.settings.get("update_prereleases")
            and self.update_step not in {"installing", "reopen"}
        ):
            self.release = None
            self.update_step = "idle"
            self.confirmed_session = None
        if self.page == "switch" and (self.active != self.switch_from or self.switch_to not in self.profiles):
            self.go("home")
            return
        if key == "refresh" and self.page == "home":
            key = "profile:" + (self.active or self.settings.get("last_active_connection_id") or "")
        self.select(key)

    def _browse(self, directory: Path, focus: Path | None = None) -> None:
        t = self.tr
        try:
            if directory.is_symlink() or not directory.resolve().is_relative_to(Path.home().resolve()):
                raise OSError()
            entries = [
                child
                for child in directory.iterdir()
                if not child.name.startswith(".")
                and not child.is_symlink()
                and (child.is_dir() or (child.is_file() and child.suffix.lower() in FORMATS))
            ]
            self.files = sorted(
                entries, key=lambda f: (not f.is_dir(), f.name not in {"Downloads", "Загрузки"}, f.name.lower())
            )
        except OSError:
            self.message(t("Нет доступа к папке.", "Cannot open folder."), warning=True)
            return
        self.file_rows = [
            Row("file:" + str(i), f.name, t("Папка", "Folder") if f.is_dir() else f.suffix.upper(), "›")
            for i, f in enumerate(self.files)
        ]
        self.folder = directory
        self.go("files")
        if focus in self.files:
            self.index = self.files.index(focus)

    def back(self) -> None:
        if self.page == "home":
            self.closing = True
        elif self.page == "updates":
            if self.update_step in {"installing", "reopen"}:
                self.closing = True
            elif self.update_step == "confirm":
                self.discard_confirmation()
            else:
                self.go("settings", "updates")
        elif self.editing:
            self.draft = self.editing = ""
        elif self.page == "files" and self.folder != Path.home():
            self._browse(self.folder.parent, self.folder)
        elif self.page == "account":
            if len(self.subscriptions) > 1:
                self.go("premium", "sub:" + self.subscription["id"])
            else:
                self.go("home")
        elif self.page == "locations":
            self.go("account", "locations")
        elif self.page == "country":
            self.go("locations", "region:" + self.country["code"])
        elif self.page == "devices":
            self.go("country" if self.country else "account", "devices")
        elif self.page == "unlink":
            devices = self.devices or []
            focus = f"device:{devices.index(self.unlink_target)}" if self.unlink_target in devices else ""
            self.go("devices", focus)
        elif self.page == "kill":
            self.go("settings", "kill_switch")
        elif self.page == "import":
            self.go("files")
        else:
            self.go("home")

    def input(self, key: str, value: str = "") -> None:
        if self.busy:
            if key == "back" and self.page == "home":
                self.closing = True
            return
        if key == "back":
            self.back()
        elif self.refreshing and not self.editing:
            return
        elif self.editing:
            if key == "delete":
                self.draft = self.draft[:-1]
            elif key == "text" and value.isprintable():
                self.draft = (self.draft + value)[:512]
            elif key == "accept":
                self.credentials[self.editing] = self.draft
                self.draft = self.editing = ""
        elif key in {"prev", "next", "accept"} and self.page == "settings" and self.selected.key.startswith("launch_"):
            self._change_launch(self.selected.key, -1 if key == "prev" else 1)
        elif key in {"up", "down", "prev", "next", "page_up", "page_down"}:
            count = len(self.rows())
            step = count if self.page == "settings" else 5
            change = {"up": -1, "down": 1, "prev": -step, "next": step, "page_up": -5, "page_down": 5}[key]
            self.index = max(0, min(count - 1, self.index + change))
            self.message("")
        elif key == "accept":
            self._activate(self.selected.key)
        elif self.page == "home":
            if key == "settings":
                self.go("settings")
            elif key == "diagnostics" and self.selected.key.startswith("profile:"):
                self.diagnostic_id = self.selected.key[8:]
                self.request("get_diagnostics", self.diagnostic_id)

    def _change_launch(self, key: str, step: int) -> None:
        if key == "launch_animation":
            index = (ANIMATIONS.index(self.launch.animation) + step) % len(ANIMATIONS)
            updated = replace(self.launch, animation=ANIMATIONS[index])
        else:
            updated = replace(self.launch, sound=not self.launch.sound)
        try:
            updated.save()
        except OSError:
            self.message(self.tr("Не удалось сохранить настройку.", "Could not save preference."), warning=True)
            return
        self.launch = updated
        self.message("")

    def _settings(self, key: str) -> None:
        settings = self.settings.copy()
        if key == "kill_switch" and not settings.get("kill_switch_warning_seen") and not settings.get("kill_switch"):
            self.go("kill")
            return
        if key == "enable":
            settings.update(kill_switch=True, kill_switch_warning_seen=True)
        elif key == "language":
            settings[key] = {"automatic": "ru", "ru": "en", "en": "automatic"}[settings[key]]
        else:
            settings[key] = not settings[key]
        self.request(
            "update_settings",
            settings["auto_connect"],
            settings["kill_switch"],
            settings["language"],
            settings["kill_switch_warning_seen"],
            settings.get("notifications", "errors"),
        )

    def _activate(self, key: str) -> None:
        t = self.tr
        if key == "back":
            self.back()
        elif key == "refresh":
            self.request("get_snapshot")
        elif key.startswith("profile:"):
            profile = key[8:]
            if self.state in TRANSITIONS:
                self.message(t("Дождитесь завершения операции.", "Wait for the current operation."))
            elif self.profiles[profile].get("import_error"):
                self.message(t("Импортируйте профиль повторно.", "Import this profile again."), warning=True)
            elif self.state == "ERROR" and self.active == profile:
                if self.runtime.get("error_code") == "RECOVERY_EXHAUSTED":
                    self.request("retry_recovery", profile)
                else:
                    self.request("disconnect", True)
            elif self.state == "DISCONNECTED":
                self.request("connect", profile)
            elif self.active == profile:
                self.request("disconnect")
            elif self.active and self.state in {"CONNECTED", "RECOVERING"}:
                self.switch_from = self.active
                self.switch_to = profile
                self.go("switch")
            else:
                self.message(t("Сначала отключите текущий VPN.", "Disconnect the current VPN first."), warning=True)
        elif key == "confirm_switch":
            target = self.switch_to
            self.go("home", "profile:" + target)
            if (
                self.active == self.switch_from
                and target in self.profiles
                and self.state in {"CONNECTED", "RECOVERING"}
            ):
                self.request("connect", target)
        elif key == "stop":
            self.request("disconnect")
        elif key == "cleanup":
            self.request("disconnect", True)
        elif key == "add":
            self._browse(Path.home())
        elif key == "premium":
            self.request("premium_subscriptions")
        elif key == "settings":
            self.go("settings")
        elif key == "updates":
            self.go("updates")
            self.request("get_update_status")
        elif self.page == "updates":
            self._activate_update(key)
        elif key in {"auto_connect", "kill_switch", "language", "enable"}:
            self._settings(key)
        elif key.startswith("file:"):
            path = self.files[self.index]
            if path.is_dir():
                self._browse(path)
            else:
                self.path = str(path)
                self.request("validate_import", "auto", self.path)
        elif key in {"username", "password", "passphrase"}:
            self.editing = key
            self.draft = self.credentials.get(key, "")
        elif key == "save":
            user = self.credentials.get("username", "")
            if (self.validation.get("requires_username_password") and not user) or (
                self.validation.get("requires_key_passphrase") and not self.credentials.get("passphrase")
            ):
                self.message(t("Заполните данные входа.", "Enter the required credentials."), warning=True)
                return
            self.request(
                "import_connection",
                self.validation["protocol"],
                self.path,
                self.validation["display_name"],
                user,
                self.credentials.get("password", ""),
                self.credentials.get("passphrase", ""),
            )
        elif key == "authorize":
            self.request("premium_import", self.path)
        elif self.page == "premium" or self.page in PREMIUM_PAGES:
            self._activate_premium(key)
        elif key.startswith("inspect"):
            self.request("get_diagnostics", self.diagnostic_id)


def poll_interval(visible: bool, model: Library) -> float:
    if not visible:
        return float("inf")
    if model.page == "updates" and model.update_step in {"installing", "downloading"}:
        return 1.5
    if not model.snapshot or model.state in TRANSITIONS or model.state == "RECOVERING":
        return 1.5
    return 4.0


def age(stamp: str | None) -> int | None:
    if not stamp:
        return None
    try:
        return max(0, int(time.time() - datetime.fromisoformat(stamp).timestamp()))
    except (ValueError, OSError, OverflowError):
        return None
