"""Steam Library client state. The only source of VPN state is the shared service."""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .i18n import resolve_language
from .library_preferences import ANIMATIONS, LaunchPreferences

Data = dict[str, Any]
PROTOCOLS = {"wireguard": "WireGuard", "amneziawg": "AmneziaWG", "openvpn": "OpenVPN", "xray": "Xray"}
FORMATS = {".conf", ".ovpn", ".vpn", ".json", ".txt", ".vless"}
TRANSITIONS = {"CONNECTING", "DISCONNECTING"}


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
        self.diagnostics: Data = {}
        self.diagnostic_id = ""
        self.unavailable = False
        self.refreshing = False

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

    def reason(self, code: str) -> str:
        t = self.tr
        if code.startswith(("CONFIG_", "AMNEZIA_", "XRAY_CONFIG", "IMPORT_")):
            return t("Проверьте формат и доступность файла VPN.", "Check the format and location of the VPN file.")
        if code.startswith("UPDATE_"):
            return t("Проверьте доступ к GitHub.", "Check access to GitHub.")
        if code == "PREMIUM_DISCONNECT_REQUIRED":
            return t("Сначала отключите VPN.", "Disconnect the VPN first.")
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
                Row("premium", t("Страны Premium", "Premium locations"), "Amnezia Premium", "›"),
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
                toggle("update_prereleases", t("Предварительные версии", "Pre-releases"), "GitHub"),
                Row("check", t("Проверить обновления", "Check for updates"), "GitHub", "›"),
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
        if self.page == "premium":
            return [
                Row("sub:" + sub["id"], f"Amnezia Premium {i}", (sub.get("country") or "").upper(), "›")
                for i, sub in enumerate(self.subscriptions.values(), 1)
            ] + [Row("add", t("Добавить VPN", "Add VPN"), t("Выберите файл .vpn", "Choose a .vpn file"), "+")]
        if self.page == "locations":
            return [
                Row("region:" + loc["code"], loc["name"] or loc["code"], loc["code"].upper(), "›")
                for loc in self.subscription.get("locations", [])
            ] + [Row("load", t("Обновить список стран", "Refresh locations"))]
        if self.page == "country":
            return [
                Row("back", t("Отмена", "Cancel")),
                Row("choose", t("Получить конфигурацию", "Get configuration"), self.country["name"]),
            ]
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
        if method == "validate_import" and (reply.get("success") or reply.get("code") == "PREMIUM_IMPORT_REQUIRED"):
            self.validation = reply
            self.go("import")
        elif not reply.get("success"):
            self.message(self.reason(reply.get("code", "")), warning=True)
        elif method in {"import_connection", "premium_select"}:
            self.after_refresh = "profile:" + reply["connection"]["id"]
            self.go("home", self.after_refresh)
        elif method in {"premium_import", "premium_locations"}:
            self.subscription = reply["subscription"]
            self.go("locations")
        elif method == "premium_subscriptions":
            self.subscriptions = {s["id"]: s for s in reply["subscriptions"]}
            self.go("premium")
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
        elif method == "check_update":
            version = reply.get("version")
            self.message(
                self.tr(
                    f"Доступна {version}. Запустите установщик V-Deck.",
                    f"{version} available. Run the V-Deck installer.",
                )
                if version
                else self.tr("Обновлений нет.", "No updates available.")
            )

    def _refresh(self, reply: Data) -> None:
        self.refreshing = False
        key = self.after_refresh or self.selected.key
        self.after_refresh = ""
        if not reply.get("success"):
            self.unavailable = True
            if self.page != "settings":
                self.go("home")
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
        elif self.editing:
            self.draft = self.editing = ""
        elif self.page == "files" and self.folder != Path.home():
            self._browse(self.folder.parent, self.folder)
        elif self.page == "country":
            self.go("locations", "region:" + self.country["code"])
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
        elif key == "update_prereleases":
            self.request("set_update_prereleases", not self.settings.get(key))
        elif key == "check":
            self.request("check_update")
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
        elif key.startswith("sub:"):
            self.subscription = self.subscriptions[key[4:]]
            self.go("locations")
        elif key == "load":
            self.request("premium_locations", self.subscription["id"])
        elif key.startswith("region:"):
            self.country = self.subscription["locations"][self.index]
            self.go("country")
        elif key == "choose":
            self.request("premium_select", self.subscription["id"], self.country["code"])
        elif key.startswith("inspect"):
            self.request("get_diagnostics", self.diagnostic_id)


def poll_interval(visible: bool, model: Library) -> float:
    if not visible:
        return float("inf")
    if not model.snapshot or model.state in TRANSITIONS or model.state == "RECOVERING":
        return 1.5
    return 4.0


def age(stamp: str | None) -> int | None:
    from datetime import datetime

    if not stamp:
        return None
    try:
        return max(0, int(time.time() - datetime.fromisoformat(stamp).timestamp()))
    except (ValueError, OSError, OverflowError):
        return None
