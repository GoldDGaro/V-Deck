# Changelog

## 0.3.0 — локальная сборка для проверки

- Переработаны карточки Gaming Mode, добавлены избранные профили и страны, настройки уведомлений Decky и локальная история подключений.
- Панель показывает возраст пинга, время сеанса, трафик и состояние Kill Switch. После сна данные проверяются заново. Фоновый замер больше не запускает полную диагностику.
- Разделены удаление профиля и удаление локальной подписки Premium. Перед запросом конфигурации нужно подтвердить страну.
- Исправлены потеря имени при долгом подключении, ложные ошибки отключённых профилей и проверка маршрутов /32 и /128.
- Добавлены список оставшихся ресурсов V-Deck, повторная очистка и изолированный сетевой тест WireGuard.

## 0.2.1-beta.1 — локальная бета

- После сна и смены Wi-Fi панель показывает проверку, ход восстановления и последнюю причину сбоя. Можно повторить попытку или завершить прерванное отключение.
- Импорт определяет тип конфигурации из файла. Для подписки Premium предусмотрено отдельное подтверждение.
- Панель разделена на экраны, а обработка сетевых событий и фоновые проверки выполняются отдельным монитором.

## 0.2.0 — 2026-09-24, public preview

- Add Amnezia Premium subscription import and country selection.
- Add experimental Xray VLESS Reality client JSON and URI import.
- Add daily logs with a three-calendar-day retention window.
- Improve connection lifecycle, IPv4/IPv6 routing, MTU selection and cleanup.
- Improve tunnel latency display, DNS checks and transient-error handling.
- Update bundled-client support, build checks and installation instructions.

This remains a preview; see [README](README.md). Compatibility with every
server, network and protocol combination is not guaranteed.

## 0.1.0-preview.2 — 2026-09-07

- Improve configuration import and error reporting.
- Improve VPN process handling, system-command environment and network cleanup.
- Improve auto-connect and recovery after network changes.
- Add manual external IPv4 checks and update RU/EN instructions.
- Correct interface layout and translations.

## 0.1.0 — 2026-08-31

- Initial preview with AmneziaWG, WireGuard and OpenVPN profiles.
- Add one-active-VPN management, auto-connect, recovery and optional Kill Switch.
- Add RU/EN interface, diagnostics and bundled Linux x86_64 clients.

## Русский

### 0.2.0

- Импорт подписки Amnezia Premium и выбор страны.
- Экспериментальный импорт Xray VLESS Reality из JSON и ссылки в файле.
- Дневные логи с хранением за три календарных дня.
- Улучшения подключения, маршрутизации IPv4/IPv6, MTU и очистки сетевых ресурсов.
- Исправления отображения пинга, DNS-проверок и обработки временных ошибок.
- Обновление сборки и инструкций пользователя.

### 0.1.0-preview.2

Улучшения импорта, управления процессами, автоподключения и восстановления сети;
проверка внешнего IPv4, исправления интерфейса и обновление инструкций.

### 0.1.0

Первоначальная предварительная версия с AmneziaWG, WireGuard, OpenVPN,
автоподключением, Kill Switch, диагностикой и интерфейсом RU/EN.
