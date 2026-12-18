# V-Deck

**VPN на Steam Deck из Gaming Mode.** [English](#english)

Управляйте одним VPN из библиотеки Steam и панели [Decky Loader](https://decky.xyz/). Можно установить любой из интерфейсов или оба сразу.
Нужен собственный сервер или действующая подписка VPN-провайдера.
V-Deck не предоставляет VPN-сервис и не является официальным приложением Amnezia.

> [!IMPORTANT]
> Предварительная версия. Совместимость зависит от конфигурации и сети.
> Полная поддержка всех протоколов, длительная стабильность и отсутствие
> DNS/IPv6-утечек не гарантируются. Проверка на устройствах продолжается.

**[Версии на GitHub](https://github.com/GoldDGaro/V-Deck/releases)** ·
[Установка](#установка) · [English](#english) · [Changelog](CHANGELOG.md)

## Возможности

| Подключение | Поддерживаемый импорт |
| --- | --- |
| AmneziaWG | `.conf`, поддерживаемые нативные Amnezia `.vpn` |
| Amnezia Premium | Ключ подписки `.vpn`, выбор доступной страны |
| WireGuard | `.conf`; kernel и userspace fallback |
| OpenVPN | `.ovpn`; необходимы локально заданные маршруты и DNS |
| Xray Reality — экспериментально | Клиентский JSON или одна ссылка `vless://` в файле; VLESS TCP/RAW |

- Одно активное подключение, переименование и удаление профилей.
- Автоподключение и восстановление после обрыва.
- Опциональный Kill Switch; ручное отключение разрешает обычный интернет.
- Диагностика состояния, пинг через VPN, ручная проверка внешнего IPv4.
- Русский и английский интерфейс.
- Дневные логи: текущий и два предыдущих дня.

Предварительный замер задержки Premium-локаций до добавления не поддерживается.
Для смены страны сначала отключите профиль. Не все форматы Xray поддерживаются;
OpenVPN с маршрутами и DNS только от server push не поддерживается.

## Установка

### Единый установщик 0.5.0-alpha.2

1. Сохраните исходные конфигурации, отключите VPN и выйдите из Steam в Desktop Mode.
2. Запустите `sh ~/Downloads/V-Deck-v0.5.0-alpha.2-Setup.run` от обычного пользователя. Выберите приложение Steam, интеграцию с Decky или оба интерфейса. Для установки потребуется пароль администратора.
3. В Gaming Mode найдите V-Deck среди сторонних игр. В приложении A выполняет выбранное действие, B возвращает назад или закрывает окно, X открывает диагностику, Y открывает настройки. После закрытия приложения служба продолжает следить за VPN.

Приложение использует системные Python 3.10+, SDL2 и Cairo. Для панели нужен Decky Loader в стандартном каталоге. Установщик копирует доступные профили и настройки V-Deck из предыдущей версии при первом переходе. Снятие галочки у установленного компонента убирает этот интерфейс. Для обновления общей службы и обоих интерфейсов запустите новый Setup. В этой альфе из Gaming Mode доступна проверка новых версий.

[Пошаговая установка, регистрация ярлыка, проверка и удаление](TESTING-0.5.0.md)

### Отдельный ZIP для Decky без общей службы

1. Установите Decky Loader на Steam Deck.
2. В разделе Assets нужного релиза скачайте **V-Deck-vX.Y.Z.zip**. Архив с суффиксом `-source` содержит исходники.
3. Перед обновлением отключите VPN и сохраните исходные конфигурации.
4. В Decky откройте Settings → Developer → установку плагина из ZIP.
5. Откройте V-Deck → «Добавить VPN», нажмите «Выбрать файл конфигурации», проверьте протокол и имя, затем завершите импорт.

### Обновления в Gaming Mode при установке отдельного ZIP

Этот режим предназначен для установки только плагина. Переход на общую службу выполняется через Setup.

1. Откройте **V-Deck → Настройки → Обновления**. Если хотите получать тестовые сборки, включите **Предварительные версии**. По умолчанию V-Deck предлагает только стабильные версии.
2. Нажмите **Проверить обновления**. Если установлена последняя тестовая сборка, новых версий пока не будет.
3. Нажмите **Скачать**. Можно оставить VPN включённым. В панели появятся размер архива, прогресс и кнопка отмены. При обрыве сети повторите скачивание.
4. После проверки ZIP нажмите **Установить**. С активным VPN выберите **Отключить VPN и установить** и подтвердите отключение. Трафик пойдёт напрямую, сетевая игра может потерять связь.
5. Подтвердите установку в Decky. Если отмените её, VPN останется выключенным. До перезапуска плагина можно повторить установку проверенного ZIP без обращения к GitHub. После успешного перезапуска в разделе «Обновления» появятся новая и предыдущая версии.

V-Deck обращается к GitHub только по запросу. GitHub видит IP-адрес и версию плагина. Профили и ключи остаются на устройстве. Установка использует внутренний интерфейс Decky Loader 3.3.1. Если он недоступен, установите ZIP через Decky → Settings → Developer. Держите копии конфигураций отдельно на случай сбоя установки.

### Использование

- Кнопка **B** возвращает на предыдущий экран. После диагностики фокус возвращается к выбранному профилю.
- При закрытой панели опрос полного состояния приостанавливается. Фоновый монитор продолжает следить за соединением и передаёт события уведомлений.
- Если подключение не удалось, «Сбросить ошибку» становится доступно после полной очистки сетевых настроек. При оставшихся изменениях воспользуйтесь «Завершить отключение».

- После пробуждения дождитесь окончания проверки. Если восстановление остановилось, проверьте Wi-Fi и повторите подключение. Чтобы вернуться к прямому доступу, выключите VPN. Если остались настройки V-Deck, нажмите «Завершить отключение».
- Активный профиль идёт первым, за ним идут избранные. В «Управлении» можно добавить профиль в избранное. В диагностике видны до 10 последних событий профиля из 100 локальных событий плагина. При удалении профиля его события стираются.
- Пинг на карточке относится к текущему сеансу. Через две минуты без нового замера значение скрывается. Для Xray ICMP недоступен. Счётчики трафика относятся к интерфейсу VPN. В настройках можно выбрать все уведомления Decky, только ошибки (по умолчанию) или отключить их.
- В «Amnezia Premium» список сохранённых подписок и стран открывается локально. Запрос новой конфигурации может занять слот устройства. Дата обновления относится к конфигурации. Срок оплаты подписки плагин не определяет. Удаление профиля сохраняет ключ. Удаление подписки с Deck удаляет также профиль и ключ из хранилища плагина. Исходный файл и подписка у провайдера сохраняются.

[Проверка отдельного плагина 0.4 и сетевой стенд](TESTING-0.4.0.md)

Docker и отдельная установка VPN-клиентов на Steam Deck не нужны: бинарники входят
в ZIP, Python предоставляет Decky. Плагину необходимы повышенные права для управления сетью.

## Диагностика и приватность

Пинг через VPN не равен задержке конкретного приложения. Изменение внешнего IPv4
не доказывает отсутствие DNS/IPv6-утечек. При ошибке отключите VPN и запишите код.

Телеметрии нет. Проверка внешнего IPv4 по кнопке обращается к ipify/icanhazip по HTTPS.
Сетевые проверки используют контрольные адреса. Premium обращается к сервису
провайдера с данными подписки для выбранной операции.
Не публикуйте ключи, конфигурации, подписки или необработанные логи.
Технические журналы могут содержать пути и сетевые адреса.

## Лицензия и безопасность

- [Безопасность](SECURITY.md)
- [Лицензии компонентов](THIRD_PARTY_NOTICES.md), [соответствующие исходники](SOURCE_OFFER.md)

Оригинальный код: **PolyForm Noncommercial 1.0.0** — source-available,
не OSI open source. Сторонние компоненты сохраняют собственные лицензии.
Docker используется только при сборке/CI.

## English

**V-Deck** controls one VPN from your Steam Library and the optional Decky Loader panel.
Bring your own server configuration or valid provider subscription. V-Deck is not
a VPN service or an official Amnezia application.

**[GitHub releases](https://github.com/GoldDGaro/V-Deck/releases)** ·
[Changelog](CHANGELOG.md)

Supports AmneziaWG conf/native vpn, Amnezia Premium subscription import and country
selection, WireGuard conf, OpenVPN ovpn and experimental Xray VLESS Reality TCP/RAW
client JSON or a single vless URI in a file. Includes auto-connect, recovery,
optional Kill Switch, diagnostics, manual external IPv4 checks and RU/EN UI.
Only one VPN is active. Disconnect before changing a Premium country.
Pre-add Premium location latency measurement is not supported.

### Unified setup for SteamOS x86-64

Back up your profiles and disconnect the VPN. In Desktop Mode exit Steam and run
`sh ~/Downloads/V-Deck-v0.5.0-alpha.2-Setup.run` as the desktop user. Choose the Steam Library app,
the Decky panel, or both. The graphical installer uses KDialog or Zenity and requests administrator access.
For terminal installation use `--components library decky`. Omit either component to remove it.
The library app uses system Python 3.10+, SDL2 and Cairo. The panel needs Decky under ~/homebrew.

Both interfaces share one system service. Closing the app or unloading the panel keeps the VPN running.
Use A to select, B to go back or close the app, X for diagnostics and Y for settings.
If Steam was running, exit Steam and repeat with `--sync` to register the shortcut.
The unified build checks GitHub on request. Apply an update by running the new Setup.
Use `--remove` to remove the service and both interfaces while retaining profiles.

### Separate plugin ZIP for Decky-only operation

Install the **V-Deck-vX.Y.Z.zip** release asset through Decky's Developer ZIP installer. Disconnect
and keep your original profiles before updating. Source ZIPs are not installers.
VPN clients are bundled; Docker is build-only and is not needed on Steam Deck.

### In-game updates for direct ZIP installations

Open **V-Deck → Settings → Updates** and choose **Check for updates**. Enable **Include pre-releases** for preview builds. Select **Download** to fetch and verify the ZIP using the current connection. You can cancel or retry. Select **Install** or **Disconnect VPN and install**. Confirming disconnection restores direct network access and may interrupt an online game. Cancelling the subsequent Decky prompt leaves the VPN off. You can retry offline during the same plugin session. Check the new version after reload.

GitHub receives the public IP and V-Deck version only when checking or downloading an update. Profiles and keys stay local. The updater uses Decky Loader 3.3.1's internal installer. If unavailable, use the Developer ZIP installer. No store listing is required.

### Using V-Deck

After wake or a Wi-Fi change, wait for verification. If recovery stops, check Wi-Fi and retry or turn VPN off for direct access. Use Finish disconnecting if cleanup is pending.

The current profile precedes favorites. Only fresh session latency appears on its card. Diagnostics show up to ten profile events from the last 100 local events. Notifications default to errors only. Premium countries can be searched and pinned offline. Requesting a new configuration may use a device slot. The refresh time applies to the configuration. Deleting a profile retains the subscription key. Removing a subscription from Deck removes its local key and profile while keeping the provider account and original file.

This is a preview. Full protocol compatibility, long-session stability and complete
DNS/IPv6 leak protection are not guaranteed. OpenVPN server-push-only routing/DNS
and unsupported Xray transports are outside the current scope.

No telemetry. Explicit IPv4 checks contact ipify/icanhazip over HTTPS; connection
checks use control destinations. Premium credentials are sent to the provider for
requested operations. Never publish subscriptions, keys, profiles or raw logs.

Original code: **PolyForm Noncommercial 1.0.0**, source-available, not OSI open source.
Bundled components retain their licenses; corresponding source accompanies the release.
