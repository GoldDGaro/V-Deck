"""Cairo dashboard on a fixed Steam Deck canvas. No window toolkit or browser runtime."""

from __future__ import annotations

import ctypes as c
from math import pi
from pathlib import Path
from typing import Any

from . import __version__
from .library_model import PREMIUM_PAGES, PROTOCOLS, Library, age, premium_date

WIDTH, HEIGHT = 1280, 800
LEFT, LIST_WIDTH, TOP, STEP, VISIBLE = 56, 592, 158, 101, 5
WHITE, MUTED, CYAN = 0xF0F7FF, 0xA5BBD0, 0x6CD2FF
GREEN, AMBER, RED = 0x6AE8BD, 0xFFCE82, 0xFFA39E
DARK, LINE = 0x102339, 0x314960


def bind(lib: c.CDLL, name: str, result: Any, *args: Any) -> None:
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args


def _cairo() -> c.CDLL:
    lib = c.CDLL("libcairo.so.2")
    p, i, f, s = c.c_void_p, c.c_int, c.c_double, c.c_char_p
    bind(lib, "cairo_image_surface_create", p, i, i, i)
    bind(lib, "cairo_image_surface_get_data", p, p)
    bind(lib, "cairo_surface_status", i, p)
    bind(lib, "cairo_create", p, p)
    bind(lib, "cairo_status", i, p)
    for call in ("surface_flush", "surface_destroy", "destroy", "new_path", "fill", "stroke", "close_path"):
        bind(lib, "cairo_" + call, None, p)
    bind(lib, "cairo_arc", None, p, f, f, f, f, f)
    bind(lib, "cairo_set_source_rgba", None, p, f, f, f, f)
    bind(lib, "cairo_set_line_width", None, p, f)
    bind(lib, "cairo_line_to", None, p, f, f)
    bind(lib, "cairo_move_to", None, p, f, f)
    bind(lib, "cairo_select_font_face", None, p, s, i, i)
    bind(lib, "cairo_set_font_size", None, p, f)
    bind(lib, "cairo_text_extents", None, p, s, p)
    bind(lib, "cairo_show_text", None, p, s)
    return lib


class Canvas:
    def __init__(self) -> None:
        self.lib = _cairo()
        self.surface = self.lib.cairo_image_surface_create(0, WIDTH, HEIGHT)  # CAIRO_FORMAT_ARGB32
        self.ctx = self.lib.cairo_create(self.surface)
        if self.lib.cairo_surface_status(self.surface) or self.lib.cairo_status(self.ctx):
            self.close()
            raise RuntimeError("Cairo surface unavailable")
        self.extents = (c.c_double * 6)()
        self.targets: list[tuple[int, int, int, int, str, int]] = []

    def close(self) -> None:
        self.lib.cairo_destroy(self.ctx)
        self.lib.cairo_surface_destroy(self.surface)

    def source(self, color: int, alpha: float = 1) -> None:
        self.lib.cairo_set_source_rgba(
            self.ctx, (color >> 16) / 255, (color >> 8 & 255) / 255, (color & 255) / 255, alpha
        )

    def _paint(self, color: int, alpha: float, stroke: int) -> None:
        self.source(color, alpha)
        if stroke:
            self.lib.cairo_set_line_width(self.ctx, stroke)
            self.lib.cairo_stroke(self.ctx)
        else:
            self.lib.cairo_fill(self.ctx)

    def box(self, x: int, y: int, w: int, h: int, color: int, radius: int = 0, alpha: float = 1) -> None:
        r = radius
        for i, (cx, cy) in enumerate(((x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r))):
            self.lib.cairo_arc(self.ctx, cx, cy, r, (i - 1) * pi / 2, i * pi / 2)
        self.lib.cairo_close_path(self.ctx)
        self._paint(color, alpha, 0)

    def dot(self, x: int, y: int, r: int, color: int, alpha: float = 1, stroke: int = 0) -> None:
        self.lib.cairo_arc(self.ctx, x, y, r, 0, 2 * pi)
        self._paint(color, alpha, stroke)

    def line(self, points: list[tuple[int, int]], color: int, width: int, alpha: float = 1) -> None:
        self.lib.cairo_move_to(self.ctx, *points[0])
        for x, y in points[1:]:
            self.lib.cairo_line_to(self.ctx, x, y)
        self._paint(color, alpha, width)

    def _width(self, text: str) -> float:
        self.lib.cairo_text_extents(self.ctx, text.encode(), self.extents)
        return self.extents[4]

    def label(
        self,
        x: int,
        y: int,
        value: str,
        size: int,
        color: int = WHITE,
        *,
        bold: bool = False,
        align: str = "left",
        limit: int = 560,
    ) -> None:
        # Never let malformed filenames poison a Cairo context, or spill text over an action.
        text = "".join(ch if ch.isprintable() else " " for ch in value[:240])
        self.lib.cairo_select_font_face(self.ctx, b"sans-serif", 0, int(bold))
        self.lib.cairo_set_font_size(self.ctx, size)
        if self._width(text) > limit:
            lo, hi = 0, len(text)
            while lo + 1 < hi:
                mid = (lo + hi) // 2
                if self._width(text[:mid] + "…") <= limit:
                    lo = mid
                else:
                    hi = mid
            text = text[:lo] + "…"
        if align != "left":
            x -= round(self._width(text) / (2 if align == "center" else 1))
        self.source(color)
        self.lib.cairo_move_to(self.ctx, x, y)
        self.lib.cairo_show_text(self.ctx, text.encode())
        self.lib.cairo_new_path(self.ctx)

    def render(self, app: Library) -> int:
        t = app.tr
        self.targets.clear()
        self.box(0, 0, WIDTH, HEIGHT, 0x0D1B2B)
        self.box(0, 0, WIDTH, 92, 0x14283D)
        self.box(0, 91, WIDTH, 1, LINE)
        self.line([(76, 22), (97, 30), (96, 48), (89, 59), (76, 68), (63, 59), (56, 48), (55, 30), (76, 22)], CYAN, 3)
        self.line([(66, 38), (76, 53), (86, 38)], GREEN, 5)
        self.dot(66, 38, 3, WHITE)
        self.dot(86, 38, 3, WHITE)
        self.label(114, 56, "V-Deck", 31, bold=True)
        self.label(260, 55, __version__, 19, MUTED)
        available = bool(app.snapshot)
        self.dot(999, 47, 6, GREEN if available else AMBER)
        self.label(1018, 54, t("Служба активна", "Service online") if available else t("Нет связи", "Offline"), 21)
        self._list(app)
        self._status(app)
        self._footer(app)
        self.lib.cairo_surface_flush(self.surface)
        if self.lib.cairo_status(self.ctx):
            raise RuntimeError("Cannot draw V-Deck")
        return int(self.lib.cairo_image_surface_get_data(self.surface))

    def _list(self, app: Library) -> None:
        t = app.tr
        page = {
            "home": t("Мои подключения", "My connections"),
            "settings": t("Настройки", "Settings"),
            "updates": t("Обновления", "Updates"),
            "kill": "Kill Switch",
            "switch": t("Смена подключения", "Switch connection"),
            "files": t("Импорт", "Import")
            + "    ~/"
            + (str(app.folder.relative_to(Path.home())) if app.folder != Path.home() else ""),
            "import": t("Новый профиль", "New profile"),
            "premium": t("Подписки Premium", "Premium subscriptions"),
            "account": t("Управление подпиской", "Manage subscription"),
            "devices": t("Активные устройства", "Active devices"),
            "unlink": t("Подтвердите отвязку", "Confirm unlink"),
            "locations": t("Выберите страну", "Choose a country"),
            "country": t("Подтвердите страну", "Confirm location"),
            "diagnostics": t("Диагностика", "Diagnostics"),
        }[app.page]
        self.label(LEFT, 134, page, 25, bold=True, limit=460)
        rows = app.rows()
        if len(rows) > VISIBLE:
            self.label(LEFT + LIST_WIDTH, 134, f"{app.index + 1} / {len(rows)}", 20, MUTED, align="right")
        start = min(max(0, app.index - VISIBLE + 2), max(0, len(rows) - VISIBLE))
        for i, row in enumerate(rows[start : start + VISIBLE], start):
            y = TOP + (i - start) * STEP
            focus = i == app.index
            active = row.key == "profile:" + app.active
            self.targets.append((LEFT, y, LIST_WIDTH, STEP - 10, "accept", i))
            self.box(LEFT, y, LIST_WIDTH, STEP - 10, 0xE4F5FF if focus else 0x1C3249, 10)
            if active:
                self.box(LEFT + 8, y + 14, 5, STEP - 38, 0x138A70 if focus else GREEN, 2)
            name_color = DARK if focus else WHITE
            if row.key == "unlink":
                name_color = 0xA22430 if focus else RED
            desc_color = 0x385676 if focus else MUTED
            self.label(
                LEFT + 26,
                y + (39 if row.description else 54),
                row.title,
                24,
                name_color,
                bold=True,
                limit=375 if row.value else 530,
            )
            if row.description:
                self.label(LEFT + 26, y + 69, row.description, 19, desc_color, limit=393 if row.value else 530)
            if row.key == "progress":
                width = LIST_WIDTH - 52
                self.box(LEFT + 26, y + 78, width, 4, desc_color, 2, 0.25)
                if app.progress:
                    self.box(LEFT + 26, y + 78, width * app.progress // 100, 4, 0x095785 if focus else CYAN, 2)
            if row.value:
                self.label(
                    LEFT + LIST_WIDTH - 22,
                    y + 53,
                    row.value,
                    21,
                    0x095785 if focus else CYAN,
                    bold=True,
                    align="right",
                    limit=158,
                )

    def _subscription(self, app: Library) -> None:
        t, sub = app.tr, app.subscription
        self.box(678, TOP, 546, 495, 0x152B42, 14)
        self.box(678, TOP, 546, 84, CYAN, 14, 0.055)
        self.dot(731, 200, 20, CYAN, 0.15)
        self.line([(721, 194), (731, 208), (741, 194)], CYAN, 4)
        self.dot(721, 194, 2, WHITE)
        self.dot(741, 194, 2, WHITE)
        self.label(769, 210, "Amnezia Premium", 29, bold=True)
        if app.page == "unlink" and app.unlink_target:
            device = app.unlink_target
            self.label(710, 294, app.device_title(device), 26, bold=True, limit=480)
            self.label(710, 334, app.device_details(device), 21, MUTED, limit=480)
            self.box(710, 363, 482, 1, LINE)
            self.label(710, 415, t("Отвязать устройство?", "Unlink this device?"), 27, RED, bold=True)
            for i, line in enumerate(
                (
                    t("На нём может прерваться связь с VPN.", "Its VPN connection may stop."),
                    t("Если на устройстве остался ключ,", "If the device still has the key,"),
                    t("оно сможет занять место снова.", "it can use a slot again."),
                )
            ):
                self.label(710, 458 + 34 * i, line, 21, limit=482)
            self.box(710, 569, 482, 1, LINE)
            self.label(710, 617, t("Подписка сохранится.", "Your subscription will stay in place."), 21, MUTED)
            return

        checked = premium_date(sub.get("account_checked_at"), with_time=True)
        stale = sub.get("account_stale") or checked == "—"
        status, color = {
            "active": (t("Активна", "Active"), GREEN),
            "expired": (t("Истекла", "Expired"), RED),
        }.get(sub.get("subscription_status") or "", (t("Нет данных", "Unknown"), MUTED))
        used, total = sub.get("active_device_count"), sub.get("max_device_count")
        if type(used) is not int:
            used = -1
        if type(total) is not int:
            total = 0
        counts = used >= 0 and total > 0
        full = counts and used >= total
        amount_text = "—"
        if used >= 0 or total > 0:
            left = str(used) if used >= 0 else "—"
            right = str(total) if total > 0 else "—"
            amount_text = t(f"{left} из {right}", f"{left} of {right}")
        lines = [
            (t("Статус подписки", "Subscription status"), status, MUTED if stale else color),
            (t("Действительна до", "Valid until"), premium_date(sub.get("subscription_end_date")), WHITE),
            (t("Занято мест", "Device slots used"), amount_text, AMBER if full else CYAN),
        ]
        for i, (title, value, ink) in enumerate(lines):
            y = 295 + i * 64
            self.label(710, y, title, 21, MUTED, limit=292)
            self.label(1192, y, value, 22, ink, align="right", bold=True, limit=181)
            if i < 2:
                self.box(710, y + 23, 482, 1, LINE)
        if counts:
            self.box(710, 445, 482, 8, LINE, 4)
            if used:
                self.box(710, 445, max(8, min(482, 482 * used // total)), 8, AMBER if full else CYAN, 4)
            if total <= 20:
                for i in range(1, total):
                    self.box(708 + 482 * i // total, 445, 5, 8, 0x152B42)
        if app.devices is not None and used > len(app.devices):
            hint = t("Проверьте файлы в кабинете Amnezia.", "Check files in your Amnezia dashboard.")
        elif full:
            hint = t("Все места заняты.", "All device slots are in use.")
        else:
            hint = t("Устройства без сети тоже занимают место.", "Offline devices can still use a slot.")
        if stale:
            hint = t("Обновите данные подписки.", "Refresh subscription data.")
        self.label(710, 491, hint, 20, AMBER if full or stale else MUTED, limit=482)
        self.box(710, 531, 482, 1, LINE)
        self.label(710, 576, t("Проверено", "Last checked"), 21, MUTED)
        self.label(1192, 576, checked, 20, align="right")
        self.label(710, 622, t("Страна профиля", "Profile location"), 21, MUTED)
        region = next((loc["name"] for loc in sub.get("locations") or [] if loc["code"] == sub.get("country")), None)
        self.label(1192, 622, region or (sub.get("country") or "—").upper(), 20, bold=True, align="right", limit=216)

    def _status(self, app: Library) -> None:
        if app.page in PREMIUM_PAGES:
            self._subscription(app)
            return
        t = app.tr
        state = app.state
        runtime = app.runtime
        if app.busy and app.busy.method in {"connect", "disconnect", "retry_recovery"}:
            state = {"connect": "CONNECTING", "disconnect": "DISCONNECTING", "retry_recovery": "RECOVERING"}[
                app.busy.method
            ]
        if state == "CONNECTED" and runtime.get("checking_network"):
            state = "CHECKING"
        color, label = {
            "CONNECTED": (GREEN, t("Подключено", "Connected")),
            "DISCONNECTED": (MUTED, t("VPN выключен", "Disconnected")),
            "CONNECTING": (AMBER, t("Подключение…", "Connecting…")),
            "DISCONNECTING": (AMBER, t("Отключение…", "Disconnecting…")),
            "CHECKING": (AMBER, t("Проверка сети…", "Checking network…")),
            "RECOVERING": (AMBER, t("Восстановление", "Reconnecting")),
            "ERROR": (RED, t("Сбой VPN", "VPN error")),
        }.get(state, (AMBER, t("Статус неизвестен", "Status unknown")))
        self.box(678, TOP, 546, 495, 0x152B42, 14)
        self.box(678, TOP, 546, 215, color, 14, 0.035)
        center = 951
        for radius, alpha in ((99, 0.13), (80, 0.24), (61, 0.15)):
            self.dot(center, 266, radius, color, alpha, 1 if radius > 61 else 0)
        self.dot(center + 64, 218, 5, color)
        self.dot(center - 48, 330, 4, color, 0.7)
        self.line(
            [
                (951, 228),
                (985, 240),
                (982, 271),
                (971, 291),
                (951, 305),
                (931, 291),
                (920, 271),
                (917, 240),
                (951, 228),
            ],
            color,
            4,
        )
        if state == "CONNECTED":
            self.line([(933, 264), (947, 278), (971, 251)], color, 5)
        elif state in {"CONNECTING", "DISCONNECTING", "RECOVERING", "CHECKING"}:
            for x in (937, 951, 965):
                self.dot(x, 265, 4, color)
        elif state == "ERROR":
            self.line([(951, 246), (951, 268)], color, 5)
            self.dot(951, 279, 3, color)
        else:
            self.line([(935, 265), (967, 265)], color, 4)
        self.label(center, 416, label, 34, color, bold=True, align="center", limit=508)
        profile = app.profiles.get(app.active, {})
        if app.page == "updates" and app.update_step == "installing":
            desc = t("Служба перезапускается", "Service is restarting")
        elif app.unavailable:
            desc = t("Проверьте службу V-Deck", "Check the V-Deck service")
        elif not app.snapshot:
            desc = t("Читаем состояние…", "Reading status…")
        elif state == "RECOVERING":
            desc = (
                t("Попытка", "Attempt") + f"  {runtime.get('recovery_attempt', 0)} / {runtime.get('recovery_limit', 0)}"
            )
        elif app.refreshing:
            desc = t("Обновляем состояние VPN", "Refreshing VPN status")
        elif profile:
            desc = profile["display_name"] + "   " + (profile.get("premium_country") or "").upper()
        elif state == "CONNECTING":
            desc = app.selected.title
        else:
            desc = (
                t("Выберите профиль VPN", "Choose a VPN profile")
                if app.profiles
                else t("Добавьте профиль VPN", "Add a VPN profile")
            )
        self.label(center, 453, desc, 23, WHITE, align="center", limit=495)
        self.box(706, 478, 490, 1, LINE)
        if state == "CONNECTED":
            live = runtime.get("ping_ms")
            elapsed = age(runtime.get("started_at"))
            ping = f"{live} " + t("мс", "ms") if live is not None else "—"
            duration = f"{elapsed // 3600:02}:{elapsed // 60 % 60:02}:{elapsed % 60:02}" if elapsed is not None else "—"
            stats = [
                (t("Сессия", "Session"), duration),
                (t("Пинг", "Ping"), ping),
                (t("Получено", "Received"), amount(runtime.get("rx_bytes"), app)),
                (t("Отправлено", "Sent"), amount(runtime.get("tx_bytes"), app)),
            ]
            for i, (title, value) in enumerate(stats):
                x = 758 + i * 128
                self.label(x, 516, title, 17, MUTED, align="center", limit=126)
                self.label(x, 550, value, 20, bold=True, align="center", limit=124)
        elif state == "ERROR":
            self.label(center, 522, app.reason(runtime.get("error_code") or ""), 19, RED, align="center", limit=510)
            self.label(center, 552, runtime.get("error_code") or "", 17, MUTED, align="center", limit=510)
        else:
            protocol = PROTOCOLS.get(profile.get("protocol", ""), "")
            self.label(
                center,
                523,
                protocol or t("Единое управление VPN", "Shared VPN controls") if app.snapshot else "",
                22,
                align="center",
            )
            self.label(
                center,
                555,
                t("Закрытие приложения не отключает VPN.", "Closing the app keeps the VPN running.")
                if app.snapshot
                else "",
                18,
                MUTED,
                align="center",
            )
        self.box(706, 580, 490, 1, LINE)
        self.label(710, 623, "Kill Switch", 21, MUTED)
        active = runtime.get("firewall_active")
        value = (
            t("Активен", "Active")
            if active
            else t("Настроен", "Configured")
            if app.settings.get("kill_switch")
            else t("Выкл.", "Off")
        )
        self.label(
            1192,
            623,
            value if app.snapshot and not app.refreshing else "—",
            21,
            GREEN if active else WHITE,
            align="right",
        )

    def _footer(self, app: Library) -> None:
        t = app.tr
        launch_setting = app.page == "settings" and app.selected.key.startswith("launch_")
        hint = {
            "switch": t(
                "Текущий VPN отключится. Сетевая игра может потерять связь.",
                "The current VPN will disconnect. Online games may lose connection.",
            ),
            "kill": t(
                "При потере VPN трафик блокируется. Ручное отключение открывает прямой доступ.",
                "VPN loss blocks traffic. Manual disconnection restores direct access.",
            ),
            "files": t(
                "Выберите конфигурацию VPN или ключ Amnezia Premium.",
                "Choose a VPN configuration or Amnezia Premium key.",
            ),
            "country": t(
                "Новая конфигурация может занять место в подписке Amnezia.",
                "Requesting a new configuration may use a slot in your Amnezia plan.",
            ),
            "account": t(
                "Данные подписки обновляются по запросу.",
                "Refresh your account to get the latest details.",
            ),
            "devices": t(
                "Под названием — конец кода из «Поддержки» Amnezia, страна и дата обновления профиля.",
                "The second line shows the end of the Amnezia support tag, country and last profile update.",
            ),
            "unlink": t(
                "Проверьте устройство и его метку перед отвязкой.",
                "Check the device and its support tag before unlinking.",
            ),
            "import": t("Подтвердите импорт выбранного файла.", "Confirm the import of the selected file."),
            "locations": t("Для смены страны отключите VPN.", "Disconnect before switching locations."),
            "settings": t(
                "Настройки VPN общие для приложения и плагина.", "VPN settings are shared with the Decky plugin."
            ),
            "home": t(
                "Выберите конфигурацию или ключ Amnezia Premium.", "Select a configuration or an Amnezia Premium key."
            )
            if not app.profiles
            else t("При выходе из приложения VPN продолжит работать.", "Closing the app keeps your VPN running."),
        }.get(
            app.page,
            t("При выходе из приложения VPN продолжит работать.", "The VPN stays connected when you close the app."),
        )
        if app.busy:
            hint = {
                "check_update": t("Проверяем GitHub…", "Checking GitHub…"),
                "prepare_update": t("Подготовка к установке…", "Preparing installation…"),
                "cancel_update": t("Отменяем загрузку…", "Cancelling download…"),
                "premium_locations": t("Обновляем данные Amnezia…", "Refreshing Amnezia account…"),
                "premium_devices": t("Запрашиваем список устройств…", "Getting active devices…"),
                "premium_revoke_device": t("Проверяем отвязку устройства…", "Checking device removal…"),
            }.get(app.busy.method, t("Выполняем запрос…", "Working…"))
        elif app.page == "updates":
            hint = self._update_hint(app)
        elif app.editing:
            hint = t(
                "Откройте клавиатуру Steam + X. Нажмите Enter для сохранения.",
                "Open the keyboard with Steam + X. Press Enter to save.",
            )
        elif app.page == "import" and app.validation.get("protocol"):
            hint = PROTOCOLS.get(app.validation["protocol"], "VPN") + "    /    " + Path(app.path).name
        elif launch_setting:
            hint = t(
                "Меняйте выбор с помощью ← → или A. Настройка применится при следующем запуске.",
                "Use ← → or A to change this setting. It applies at the next launch.",
            )
        elif app.unavailable:
            hint = t(
                "Служба недоступна. Проверьте установку V-Deck.", "Service unavailable. Check your V-Deck installation."
            )
        self.label(LEFT, 697, app.notice or hint, 21, RED if app.warning else MUTED, limit=1165)
        self.box(0, 727, WIDTH, 73, 0x15283C)
        self.box(0, 727, WIDTH, 1, LINE)
        self.line([(56, 760), (64, 752), (72, 760)], MUTED, 2)
        self.line([(56, 768), (64, 776), (72, 768)], MUTED, 2)
        self.label(88, 772, t("Навигация", "Navigate"), 20, MUTED)
        if app.page == "home":
            if app.selected.key.startswith("profile:"):
                self._hint(335, "X", t("Диагностика", "Diagnostics"), "diagnostics")
            self._hint(590, "Y", t("Настройки", "Settings"), "settings")
        close = app.page == "home" or (app.page == "updates" and app.update_step in {"installing", "reopen"})
        self._hint(853, "B", t("Закрыть", "Close") if close else t("Назад", "Back"), "back")
        self._hint(1056, "A", t("Изменить", "Change") if launch_setting else t("Выбрать", "Select"), "accept")

    @staticmethod
    def _update_hint(app: Library) -> str:
        t = app.tr
        if app.update_step == "installing":
            return t(
                "Установка продолжится после закрытия приложения.", "Installation continues after closing the app."
            )
        if app.update_step == "reopen":
            return t("Версия службы изменилась. Откройте V-Deck заново.", "Service version changed. Reopen V-Deck.")
        if app.unavailable:
            return t("Служба V-Deck недоступна.", "V-Deck service unavailable.")
        if app.update_step == "confirm" and app.confirmed_session and app.confirmed_session[0]:
            return t(
                "VPN отключится. Трафик пойдёт напрямую, сетевая игра может потерять связь.",
                "VPN will disconnect. Traffic will go directly over the network. Online games may lose connection.",
            )
        if app.update_step in {"confirm", "ready"}:
            return t(
                "Служба V-Deck и установленная панель Decky перезапустятся.",
                "The V-Deck service and the Decky panel, if installed, will restart.",
            )
        if app.update_step == "downloading":
            return t("Загрузка с GitHub. VPN останется в текущем состоянии.", "Downloading from GitHub. VPN unchanged.")
        return t(
            "Обновление затронет все установленные компоненты V-Deck.",
            "Updates apply to all installed V-Deck components.",
        )

    def _hint(self, x: int, letter: str, label: str, action: str) -> None:
        self.dot(x, 764, 16, WHITE)
        self.label(x, 771, letter, 19, DARK, bold=True, align="center")
        self.label(x + 28, 771, label, 20)
        self.targets.append((x - 20, 735, 174, 60, action, -1))


def amount(value: int | None, app: Library) -> str:
    if value is None:
        return "—"
    quantity = float(value)
    units = ("Б", "КБ", "МБ", "ГБ", "ТБ") if app.language == "ru" else ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if quantity < 1024 or unit == units[-1]:
            return f"{quantity:.0f} {unit}" if quantity >= 10 or unit == units[0] else f"{quantity:.1f} {unit}"
        quantity /= 1024
    return "—"
