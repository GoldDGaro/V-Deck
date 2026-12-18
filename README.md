# V-Deck

**VPN на Steam Deck из библиотеки Steam и боковой панели [Decky Loader](https://decky.xyz/).** · [English](#english)

Выберите профиль в библиотеке Steam, нажмите **A** и закройте V-Deck кнопкой **B**. VPN продолжит работать. Во время игры нажмите **•••**, чтобы проверить соединение или отключиться через Decky. Оба интерфейса используют одни профили, настройки и сеанс. Приложение из библиотеки работает и без Decky Loader.

**[Скачать установщик для SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4-Setup.run)** · [Установка](#установка) · [Все файлы релиза](https://github.com/GoldDGaro/V-Deck/releases/tag/v0.5.0-alpha.4) · [Исходники](https://github.com/GoldDGaro/V-Deck/tree/v0.5.0-alpha.4)

> **0.5.0-alpha.4 — предварительная версия.** Сохраните копию конфигураций перед установкой. Для подключения нужен свой сервер или подписка VPN-провайдера. V-Deck — независимый проект, не связанный с Amnezia.

## Скриншоты

### Приложение из библиотеки Steam

На главном экране видны выбранный профиль, страна, время сеанса, пинг через VPN и объём трафика.

![V-Deck в библиотеке Steam. Подключение Amnezia Premium активно, выбран сервер в Германии.](docs/screenshots/library-home.png)

<details>
<summary>Как выглядят восстановление связи и настройки</summary>

После обрыва связи V-Deck показывает номер попытки восстановления.

![Вторая попытка восстановления VPN из пяти](docs/screenshots/library-recovery.png)

В настройках можно включить автоподключение и Kill Switch, сменить язык или проверить обновления на GitHub.

В сборке **0.5.0-alpha.4** нажмите **Y → Заставка**. Кнопка **A** или стрелки **← →** меняют «Призму» (2 с) на «Затмение» (2,2 с) или «Выкл.». Следующая строка отдельно управляет звуком. По умолчанию включена «Призма» со звуком. Пропустить показ можно кнопкой **A** или касанием экрана.

Эти параметры сохраняются локально для пользователя SteamOS и действуют со следующего запуска из библиотеки. При отключённой заставке звук не проигрывается. Без системной библиотеки WebP приложение сразу открывает меню.

![Настройки V-Deck рядом с состоянием текущего подключения](docs/screenshots/library-settings.png)

</details>

### Панель Decky Loader

| Подключение | Диагностика | Настройки |
| :---: | :---: | :---: |
| ![Карточка того же сеанса в панели Decky](docs/screenshots/decky-connected.png) | ![Проверка туннеля, маршрутов и доступа в интернет](docs/screenshots/decky-diagnostics.png) | ![Обновления, автоподключение и уведомления Decky](docs/screenshots/decky-settings.png) |

*Снимки настроек 0.5.0-alpha.4 и остальных экранов 0.5.0-alpha.2 сделаны на тестовом стенде с демонстрационными данными. Стенд воспроизводит оболочку Decky. Внешний вид на консоли может немного отличаться.*

## Возможности

| Подключение | Поддерживаемый импорт |
| --- | --- |
| AmneziaWG | `.conf`, поддерживаемые нативные Amnezia `.vpn` |
| Amnezia Premium | Ключ подписки `.vpn`, выбор доступной страны |
| WireGuard | `.conf`, модуль ядра или клиент в пользовательском пространстве |
| OpenVPN | `.ovpn` с локально заданными маршрутами и DNS |
| Xray Reality — экспериментально | Клиентский JSON или одна ссылка `vless://` в файле (VLESS TCP/RAW) |

- Одно активное подключение, переименование и удаление профилей.
- Автоподключение и восстановление после обрыва.
- Kill Switch по выбору пользователя. Ручное отключение VPN возвращает прямой доступ в интернет.
- Диагностика состояния, пинг через VPN, ручная проверка внешнего IPv4.
- Русский и английский интерфейс.
- Локальные журналы за сегодня и два предыдущих дня.

Предварительный замер задержки Premium-локаций до добавления не поддерживается.
Для смены страны сначала отключите профиль. Не все форматы Xray поддерживаются.
OpenVPN с маршрутами и DNS только от server push не поддерживается.

## Установка

### Единый установщик 0.5.0-alpha.4

Если в alpha.2 появилось `Legacy profiles must be private`, запустите новый **Setup.run**. Удалять старый плагин и менять права на папки не нужно. Выбор аккаунта Steam определяет только расположение ярлыка.

1. В Desktop Mode скачайте [Setup.run](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4-Setup.run) в папку Downloads. Сравните SHA-256 файла со строкой для `-Setup.run` в [SHA256SUMS.txt](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/SHA256SUMS.txt).
2. Сохраните исходные конфигурации, отключите VPN и полностью выйдите из Steam.
3. Откройте Konsole от обычного пользователя и запустите установщик.

   ```sh
   sh ~/Downloads/V-Deck-v0.5.0-alpha.4-Setup.run
   ```

4. Выберите приложение в библиотеке, панель Decky или оба интерфейса. Для установки общей службы понадобится пароль администратора. Для панели заранее установите Decky Loader.
5. Вернитесь в Gaming Mode. Откройте V-Deck в библиотеке среди сторонних игр или в панели Decky. Выберите **Добавить VPN**, импортируйте конфигурацию или ключ Premium и подключитесь.

Если перенос не прошёл проверку, выбирайте установку без переноса только при наличии исходных конфигураций или ключей для повторного импорта. Старые файлы останутся на месте. Чтобы добавить ярлык другому аккаунту, полностью закройте Steam и повторите команду с `--sync`.

В приложении **A** выполняет выбранное действие, **B** возвращает назад или закрывает окно, **X** открывает диагностику, **Y** открывает настройки.

Приложение использует системные Python 3.10+, SDL2 и Cairo. Для панели нужен Decky Loader в стандартном каталоге. Установщик копирует доступные профили и настройки V-Deck из предыдущей версии при первом переходе. Снятие галочки у установленного компонента убирает этот интерфейс. Для обновления общей службы и обоих интерфейсов запустите новый Setup. В этой альфе из Gaming Mode доступна проверка новых версий.

[Пошаговая установка, регистрация ярлыка, проверка и удаление](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/TESTING-0.5.0.md)

### Отдельный ZIP для Decky без общей службы

1. Установите Decky Loader на Steam Deck.
2. Скачайте [ZIP плагина 0.5.0-alpha.4](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4.zip). Этот вариант не добавляет приложение в библиотеку и не используется поверх общей установки. Архив с суффиксом `-source` содержит исходники.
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

## Использование

- Кнопка **B** возвращает на предыдущий экран. После диагностики фокус возвращается к выбранному профилю.
- При закрытой панели опрос полного состояния приостанавливается. Фоновый монитор продолжает следить за соединением и передаёт события уведомлений.
- Если подключение не удалось, «Сбросить ошибку» становится доступно после полной очистки сетевых настроек. При оставшихся изменениях воспользуйтесь «Завершить отключение».
- После пробуждения дождитесь окончания проверки. Если восстановление остановилось, проверьте Wi-Fi и повторите подключение. Чтобы вернуться к прямому доступу, выключите VPN. Если остались настройки V-Deck, нажмите «Завершить отключение».
- Активный профиль идёт первым, за ним идут избранные. В «Управлении» можно добавить профиль в избранное. В диагностике видны до 10 последних событий профиля из 100 локальных событий плагина. При удалении профиля его события стираются.
- Пинг на карточке относится к текущему сеансу. Через две минуты без нового замера значение скрывается. Для Xray ICMP недоступен. Счётчики трафика относятся к интерфейсу VPN. В настройках можно выбрать все уведомления Decky, только ошибки (по умолчанию) или отключить их.
- В «Amnezia Premium» список сохранённых подписок и стран открывается локально. Запрос новой конфигурации может занять слот устройства. Дата обновления относится к конфигурации. Срок оплаты подписки плагин не определяет. Удаление профиля сохраняет ключ. Удаление подписки с Deck удаляет также профиль и ключ из хранилища плагина. Исходный файл и подписка у провайдера сохраняются.

[Проверка отдельного плагина 0.4 и сетевой стенд](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/TESTING-0.4.0.md)

Docker и отдельная установка VPN-клиентов на Steam Deck не нужны. Бинарники входят
в ZIP, Python предоставляет Decky. Плагину необходимы повышенные права для управления сетью.

## Диагностика и приватность

Проверка на физических устройствах продолжается. Совместимость с конкретной конфигурацией и стабильность долгих сеансов зависят от сети и провайдера. Пинг через VPN не равен задержке конкретного приложения. Изменение внешнего IPv4
не доказывает отсутствие DNS/IPv6-утечек. При ошибке отключите VPN и запишите код.

Телеметрии нет. Проверка внешнего IPv4 по кнопке обращается к ipify/icanhazip по HTTPS.
Сетевые проверки используют контрольные адреса. Premium обращается к сервису
провайдера с данными подписки для выбранной операции.
Не публикуйте ключи, конфигурации, подписки или необработанные логи.
Технические журналы могут содержать пути и сетевые адреса.

## Лицензия и безопасность

- [История изменений](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/CHANGELOG.md) · [Все версии](https://github.com/GoldDGaro/V-Deck/releases)
- [Безопасность](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/SECURITY.md)
- [Лицензии компонентов](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/THIRD_PARTY_NOTICES.md), [соответствующие исходники](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/SOURCE_OFFER.md)

На оригинальный код распространяется [PolyForm Noncommercial 1.0.0](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/LICENSE). Исходники доступны для ознакомления и некоммерческого использования в рамках лицензии. Сторонние компоненты сохраняют собственные лицензии.
Docker используется только при сборке/CI.

## English

In **0.5.0-alpha.4**, open the Steam Library app and press **Y → Startup animation**. Use **A** or **← →** to choose Prism (2 s, default), Eclipse (2.2 s), or Off. Startup sound is on by default and can be muted separately. Off skips both without resetting your sound choice. Press **A** or tap to skip the intro. Settings apply to the next launch for this SteamOS user. Without a system WebP decoder the app goes straight to the menu.

**Connect to a VPN from your Steam Library and manage it in the Decky Loader panel.** Close V-Deck with **B** and keep playing. Press **•••** to check the same session in Decky or disconnect. Both interfaces share profiles and settings. The Library app works without Decky Loader.

**[Download Setup for SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4-Setup.run)** · [Pre-release 0.5.0-alpha.4](https://github.com/GoldDGaro/V-Deck/releases/tag/v0.5.0-alpha.4) · [Screenshots](#скриншоты) · [Changelog](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/CHANGELOG.md) · [Source](https://github.com/GoldDGaro/V-Deck/tree/v0.5.0-alpha.4)

The screenshots show the 0.5.0-alpha.4 settings and other 0.5.0-alpha.2 screens on a test system with sample data and a simulated Decky host. Bring your own server configuration or provider subscription. V-Deck is an independent project unaffiliated with Amnezia.

Supports AmneziaWG conf/native vpn, Amnezia Premium subscription import and country
selection, WireGuard conf, OpenVPN ovpn and experimental Xray VLESS Reality TCP/RAW
client JSON or a single vless URI in a file. Includes auto-connect, recovery,
optional Kill Switch, diagnostics, manual external IPv4 checks and RU/EN UI.
Only one VPN is active. Disconnect before changing a Premium country.
Pre-add Premium location latency measurement is not supported.

### Unified setup for SteamOS x86-64

Check the installer against [SHA256SUMS.txt](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/SHA256SUMS.txt). Back up your profiles and disconnect the VPN. In Desktop Mode exit Steam and run
`sh ~/Downloads/V-Deck-v0.5.0-alpha.4-Setup.run` as the desktop user. Choose the Steam Library app,
the Decky panel, or both. The graphical installer uses KDialog or Zenity and requests administrator access.
For terminal installation use `--components library decky`. Omit either component to remove it.
The library app uses system Python 3.10+, SDL2 and Cairo. The panel needs Decky under ~/homebrew.

If alpha.2 reported `Legacy profiles must be private`, rerun Setup with alpha.4. Keep the old plugin and its file permissions intact. Only accept a fresh installation if you have the original configurations or keys to import again. Run Setup with `--sync` for each additional Steam shortcut after exiting Steam.

Both interfaces share one system service. Closing the app or unloading the panel keeps the VPN running.
Use A to select, B to go back or close the app, X for diagnostics and Y for settings.
If Steam was running, exit Steam and repeat with `--sync` to register the shortcut.
The unified build checks GitHub on request. Apply an update by running the new Setup.
Use `--remove` to remove the service and both interfaces while retaining profiles.

### Separate plugin ZIP for Decky-only operation

For a standalone plugin without the shared service, install the [plugin ZIP](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4.zip) through Decky's Developer ZIP installer. Use Setup for all updates to shared installations. Disconnect
and keep your original profiles before updating. Source ZIPs are not installers.
VPN clients are bundled. Docker is build-only and is not needed on Steam Deck.

### In-game updates for direct ZIP installations

Open **V-Deck → Settings → Updates** and choose **Check for updates**. Enable **Include pre-releases** for preview builds. Select **Download** to fetch and verify the ZIP using the current connection. You can cancel or retry. Select **Install** or **Disconnect VPN and install**. Confirming disconnection restores direct network access and may interrupt an online game. Cancelling the subsequent Decky prompt leaves the VPN off. You can retry offline during the same plugin session. Check the new version after reload.

GitHub receives the public IP and V-Deck version only when checking or downloading an update. Profiles and keys stay local. The updater uses Decky Loader 3.3.1's internal installer. If unavailable, use the Developer ZIP installer. No store listing is required.

### Using V-Deck

After wake or a Wi-Fi change, wait for verification. If recovery stops, check Wi-Fi and retry or turn VPN off for direct access. Use Finish disconnecting if cleanup is pending.

The current profile precedes favorites. Only fresh session latency appears on its card. Diagnostics show up to ten profile events from the last 100 local events. Notifications default to errors only. Premium countries can be searched and pinned offline. Requesting a new configuration may use a device slot. The refresh time applies to the configuration. Deleting a profile retains the subscription key. Removing a subscription from Deck removes its local key and profile while keeping the provider account and original file.

This is a preview. Full protocol compatibility, long-session stability and complete
DNS/IPv6 leak protection are not guaranteed. OpenVPN server-push-only routing/DNS
and unsupported Xray transports are outside the current scope.

No telemetry. Explicit IPv4 checks contact ipify/icanhazip over HTTPS. Connection
checks use control destinations. Premium credentials are sent to the provider for
requested operations. Never publish subscriptions, keys, profiles or raw logs.

The original code is available under [PolyForm Noncommercial 1.0.0](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/LICENSE) for noncommercial use.
Bundled components retain their licenses. Corresponding source accompanies the release.
