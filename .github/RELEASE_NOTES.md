# V-Deck 0.3.0 — Public preview

## Русский

VPN-менеджер для Decky Loader и Steam Deck Gaming Mode.

- Карточка VPN показывает проверку сети, попытки восстановления и последнюю причину сбоя. После неудачи можно повторить подключение.
- «Выбрать файл конфигурации» определяет протокол перед импортом. Для подписки Premium требуется отдельное подтверждение.
- Активный профиль появляется первым. Кнопка «Завершить отключение» повторяет восстановление сетевых настроек после сбоя.

- В карточке видны свежесть замера, трафик и Kill Switch. В диагностике появилась история, в настройках — уведомления Decky.
- Профили и страны можно добавить в избранное. В Premium можно отдельно удалить ключ с устройства или только профиль.
- Исправлены ложные ошибки отключённых профилей, потеря имени при подключении и проверка маршрутов к одному адресу.

Это предварительная версия. Совместимость со всеми серверами, длительная стабильность
и полная защита от DNS/IPv6-утечек не гарантируются. WireGuard/OpenVPN/Xray и последние
изменения пинга/DNS требуют дополнительной проверки на устройствах.

Для установки: **V-Deck-v0.3.0.zip** → Decky Settings → Developer → установка из ZIP.
Перед обновлением отключите VPN и сохраните исходные профили.
Docker и отдельные VPN-пакеты на Steam Deck не нужны.

[Установка и ограничения](https://github.com/GoldDGaro/V-Deck/blob/v0.3.0/README.md)

## English

The active profile appears first and shows the network check, recovery attempts and the last failure. You can retry recovery or finish a pending disconnect. The file picker detects the protocol before import and asks for confirmation before importing a Premium subscription.

Session latency, traffic counters, Kill Switch status, profile history and Decky notification preferences are available. Pin profiles and Premium countries, search locations and remove stored subscriptions locally. Fixed single-host routing checks, stale diagnostics and renames during connection.

Preview: universal compatibility, long-session stability and complete DNS/IPv6
leak protection are not guaranteed. WG/OpenVPN/Xray and the latest ping/DNS changes
need further device validation.

Install **V-Deck-v0.3.0.zip** through Decky's Developer ZIP installer. Disconnect
and keep original profiles before updating. No Docker or separate VPN packages required.

[Installation and limitations](https://github.com/GoldDGaro/V-Deck/blob/v0.3.0/README.md#english)

## Assets / Файлы

- `V-Deck-v0.3.0.zip`: installer / установщик.
- `V-Deck-v0.3.0-source.zip`: corresponding source, not an installer / исходники.
- `SHA256SUMS.txt`: checksums / контрольные суммы.

Original code: PolyForm Noncommercial 1.0.0. Third-party licenses remain separate.
V-Deck is not an official Amnezia application. Never publish subscriptions, private
keys, full configurations or raw logs.
