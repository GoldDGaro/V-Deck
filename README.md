# V-Deck

**VPN на Steam Deck из библиотеки Steam и боковой панели [Decky Loader](https://decky.xyz/).** · [English](#english)

Выберите профиль в библиотеке Steam, нажмите **A** и закройте V-Deck кнопкой **B**. VPN продолжит работать. Во время игры нажмите **•••**, чтобы проверить соединение или отключиться через Decky. Оба интерфейса используют одни профили, настройки и сеанс. Приложение из библиотеки работает и без Decky Loader.

**[Скачать установщик для SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7-Full-Setup.run)** · [Установка](#установка) · [Все файлы релиза](https://github.com/GoldDGaro/V-Deck/releases/tag/v0.5.0-alpha.7) · [Исходники](https://github.com/GoldDGaro/V-Deck/tree/v0.5.0-alpha.7)

> **0.5.0-alpha.7 — предварительная версия.** Сохраните копию конфигураций перед установкой. Для подключения нужен свой сервер или подписка VPN-провайдера. V-Deck — независимый проект, не связанный с Amnezia.

**Обновление с alpha.5 и alpha.6.** В Decky откройте **V-Deck → Настройки → Обновления** или нажмите **Y → Обновления** в приложении из библиотеки. Включите **Предварительные версии**, проверьте обновления, скачайте и установите alpha.7. [Подробная инструкция](#обновления-в-игровом-режиме).

Для общей установки alpha.4 и более ранних версий один раз запустите [установщик alpha.7](#установка) в Desktop Mode.

## Скриншоты

### Приложение из библиотеки Steam

На главном экране видны выбранный профиль, страна, время сеанса, пинг через VPN и объём трафика.

![V-Deck в библиотеке Steam. Подключение Amnezia Premium активно, выбран сервер в Германии.](docs/screenshots/library-home.png)

<details>
<summary>Как выглядят восстановление связи и настройки</summary>

После обрыва связи V-Deck показывает номер попытки восстановления.

![Вторая попытка восстановления VPN из пяти](docs/screenshots/library-recovery.png)

В настройках можно включить автоподключение и Kill Switch, сменить язык или установить обновление с GitHub.

Нажмите **Y → Заставка**. Кнопка **A** или стрелки **← →** меняют «Призму» (2 с) на «Затмение» (2,2 с) или «Выкл.». Следующая строка отдельно управляет звуком. По умолчанию включена «Призма» со звуком. Пропустить показ можно кнопкой **A** или касанием экрана.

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
| Amnezia Premium | Ключ подписки `.vpn`, выбор страны, срок подписки и управление устройствами |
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

### Единый установщик 0.5.0-alpha.7

Если в alpha.2 появилось `Legacy profiles must be private`, запустите новый **Full-Setup.run**. Удалять старый плагин и менять права на папки не нужно. Выбор аккаунта Steam определяет только расположение ярлыка.

1. В Desktop Mode скачайте [Full-Setup.run](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7-Full-Setup.run) в папку Downloads. Сравните SHA-256 файла со строкой для `-Setup.run` в [SHA256SUMS.txt](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/SHA256SUMS.txt).
2. Сохраните копии исходных конфигураций и ключей. Отключите VPN, закройте V-Deck и полностью выйдите из Steam.
3. Откройте Konsole от обычного пользователя и запустите установщик.

   ```sh
   sh ~/Downloads/V-Deck-v0.5.0-alpha.7-Full-Setup.run
   ```

4. Выберите приложение в библиотеке, панель Decky или оба интерфейса. Если уже пользуетесь обоими, оставьте обе галочки. Для установки общей службы понадобится пароль администратора. Для панели заранее установите Decky Loader.
5. Вернитесь в Gaming Mode. Откройте V-Deck в библиотеке среди сторонних игр или в панели Decky. При обновлении проверьте свои профили. При первой установке выберите **Добавить VPN**, импортируйте конфигурацию или ключ Premium и подключитесь.

Если перенос не прошёл проверку, выбирайте установку без переноса только при наличии исходных конфигураций или ключей для повторного импорта. Старые файлы останутся на месте. Чтобы добавить ярлык другому аккаунту, полностью закройте Steam и повторите команду с `--sync`.

В приложении **A** выполняет выбранное действие, **B** возвращает назад или закрывает окно, **X** открывает диагностику, **Y** открывает настройки.

Приложение использует системные Python 3.10+, SDL2 и Cairo. Для панели нужен Decky Loader в стандартном каталоге. Установщик копирует доступные профили и настройки V-Deck из предыдущей версии при первом переходе. Снятие галочки у установленного компонента убирает этот интерфейс.

[Пошаговая установка, регистрация ярлыка, проверка и удаление](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/TESTING-0.5.0.md)

### Отдельный ZIP для Decky без общей службы

1. Установите Decky Loader на Steam Deck.
2. Скачайте [ZIP плагина 0.5.0-alpha.7](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7.zip). Этот вариант не добавляет приложение в библиотеку и не используется поверх общей установки. Архив с суффиксом `-source` содержит исходники.
3. Перед обновлением отключите VPN и сохраните исходные конфигурации.
4. В Decky откройте Settings → Developer → установку плагина из ZIP.
5. Откройте V-Deck → «Добавить VPN», нажмите «Выбрать файл конфигурации», проверьте протокол и имя, затем завершите импорт.

## Обновления в игровом режиме

В alpha.7 общий пакет обновления занимает около 2,8 МиБ. Уже установленные компоненты VPN и заставки с совпадающими контрольными суммами используются повторно. В разметке Steam Deck системный раздел `/var` может быть отделён от хранилища игр. На стенде переход прошёл при 32 МиБ свободного места в этом разделе. Для установки вручную или восстановления нужен **Full-Setup.run**.

Начиная с alpha.5, установку через **Setup.run** можно обновлять из библиотеки Steam или панели Decky. Одного обновления достаточно для общей службы и всех установленных интерфейсов. Профили, настройки и ярлыки Steam сохранятся. Выходить из Steam и вводить пароль повторно не потребуется.

1. В приложении из библиотеки нажмите **Y → Обновления**. В Decky откройте **V-Deck → Настройки → Обновления**.
2. Для тестовых сборок включите **Предварительные версии**. По умолчанию предлагаются только стабильные выпуски. Нажмите **Проверить обновления**.
3. Если найдена новая версия, нажмите **Скачать**. Можно оставить VPN включённым. Загрузку можно отменить или повторить. V-Deck проверит размер, SHA-256 и цифровую подпись файла.
4. Нажмите **Установить**. Если VPN активен, выберите **Отключить VPN и установить** и подтвердите отключение. Трафик пойдёт напрямую, сетевая игра может потерять связь. При необходимости включите VPN заново после обновления.
5. Дождитесь перезапуска службы. Если установлена панель, Decky перезапустится вместе с остальными плагинами. Заново откройте V-Deck и сверьте версию в разделе **Обновления**.

При ошибке запуска службы или Decky установщик попытается вернуть прежнюю сборку. Если V-Deck остаётся недоступен, воспользуйтесь проверенным **Full-Setup.run** в Desktop Mode. Если не удалось проверить подпись, установка автоматически остановится. Повторите проверку позже.

**Отдельный ZIP без общей службы** обновляет только плагин. После тех же шагов подтвердите замену в Decky. Отмена в диалоге Decky оставит VPN выключенным. Повторить установку можно до перезапуска плагина. У этого варианта нет автоматического отката. Если встроенная установка Decky Loader 3.3.1 недоступна, используйте **Settings → Developer**.

V-Deck обращается к GitHub только по запросу. GitHub видит IP-адрес и версию V-Deck. Профили и ключи остаются на устройстве. Для проверки подписей нужен системный `/usr/bin/openssl`. V-Deck скачивает подпись `.sig` автоматически.

## Использование

- Кнопка **B** возвращает на предыдущий экран. После диагностики фокус возвращается к выбранному профилю.
- При закрытой панели опрос полного состояния приостанавливается. Фоновый монитор продолжает следить за соединением и передаёт события уведомлений.
- Если подключение не удалось, «Сбросить ошибку» становится доступно после полной очистки сетевых настроек. При оставшихся изменениях воспользуйтесь «Завершить отключение».
- После пробуждения дождитесь окончания проверки. Если восстановление остановилось, проверьте Wi-Fi и повторите подключение. Чтобы вернуться к прямому доступу, выключите VPN. Если остались настройки V-Deck, нажмите «Завершить отключение».
- Активный профиль идёт первым, за ним идут избранные. В «Управлении» можно добавить профиль в избранное. В диагностике видны до 10 последних событий профиля из 100 локальных событий плагина. При удалении профиля его события стираются.
- Пинг на карточке относится к текущему сеансу. Через две минуты без нового замера значение скрывается. Для Xray ICMP недоступен. Счётчики трафика относятся к интерфейсу VPN. В настройках можно выбрать все уведомления Decky, только ошибки (по умолчанию) или отключить их.
- В «Amnezia Premium» список сохранённых подписок и стран открывается локально. Запрос новой конфигурации может занять слот устройства. Удаление профиля сохраняет ключ. Удаление подписки с Deck удаляет также профиль и ключ из хранилища плагина. Исходный файл и подписка у провайдера сохраняются.

### Управление Amnezia Premium

Откройте **Amnezia Premium → Обновить данные** из библиотеки Steam или панели Decky. Если ключ уже сохранён, импортировать его заново не нужно. При первой настройке выберите файл ключа подписки `.vpn`. Отдельная конфигурация сервера не даёт доступа к управлению подпиской.

- На экране видны статус, срок подписки, занятые места и время проверки. Срок конфигурации VPN учитывается отдельно. Список стран включает только локации с AmneziaWG. Перед сменой страны выключите VPN.
- **Активные устройства** показывает привязанные устройства, в том числе находящиеся вне сети. После проверки системы, страны, последних шести знаков кода из раздела «Поддержка» и даты выдачи конфигурации подтвердите отвязку одного устройства. Текущий Steam Deck защищён. Подождите обновления списка и повторите выбор страны вручную.
- При потере связи обновите список до следующей попытки. Если на устройстве остался ключ, оно сможет снова занять место. Отдельно выданные файлы могут занимать места. Их можно проверить в [личном кабинете Amnezia](https://docs.amnezia.org/ru/documentation/instructions/personal_dashboard/).

[Проверка отдельного плагина 0.4 и сетевой стенд](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/TESTING-0.4.0.md)

Docker и отдельная установка VPN-клиентов на Steam Deck не нужны. Бинарники входят
в поставку. При общей установке сетью управляет системная служба. Для отдельного ZIP среду Python предоставляет Decky, и плагину нужны повышенные права.

## Диагностика и приватность

Версия alpha.7 предназначена для проверки на Steam Deck. Совместимость с конкретной конфигурацией и стабильность долгих сеансов зависят от сети и провайдера. Пинг через VPN не равен задержке конкретного приложения. Изменение внешнего IPv4
не доказывает отсутствие DNS/IPv6-утечек. При ошибке отключите VPN и запишите код.

Телеметрии нет. Проверка внешнего IPv4 по кнопке обращается к ipify/icanhazip по HTTPS.
Сетевые проверки используют контрольные адреса. Premium обращается к сервису
провайдера с данными подписки для выбранной операции.
Не публикуйте ключи, конфигурации, подписки или необработанные логи.
Технические журналы могут содержать пути и сетевые адреса.

## Лицензия и безопасность

- [История изменений](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/CHANGELOG.md) · [Все версии](https://github.com/GoldDGaro/V-Deck/releases)
- [Безопасность](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/SECURITY.md)
- [Лицензии компонентов](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/THIRD_PARTY_NOTICES.md), [соответствующие исходники](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/SOURCE_OFFER.md)

На оригинальный код распространяется [PolyForm Noncommercial 1.0.0](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/LICENSE). Исходники доступны для ознакомления и некоммерческого использования в рамках лицензии. Сторонние компоненты сохраняют собственные лицензии.
Docker используется только при сборке/CI.

## English

**Connect to a VPN from your Steam Library and manage it in the Decky Loader panel.** Close V-Deck with **B** and keep playing. Press **•••** to check the same session in Decky or disconnect. Both interfaces share profiles and settings. The Library app works without Decky Loader.

**[Download Setup for SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7-Full-Setup.run)** · [Pre-release 0.5.0-alpha.7](https://github.com/GoldDGaro/V-Deck/releases/tag/v0.5.0-alpha.7) · [Screenshots](#скриншоты) · [Changelog](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/CHANGELOG.md) · [Source](https://github.com/GoldDGaro/V-Deck/tree/v0.5.0-alpha.7)

**Upgrading from alpha.5 or alpha.6?** In Decky open **V-Deck → Settings → Updates** or press **Y → Updates** in the Library app. Enable pre-releases, check for updates, then download and install alpha.7. Shared installations on alpha.4 or earlier need one Desktop Mode upgrade with Full Setup for alpha.7.

The screenshots show the 0.5.0-alpha.4 settings and other 0.5.0-alpha.2 screens on a test system with sample data and a simulated Decky host. Bring your own server configuration or provider subscription. V-Deck is an independent project unaffiliated with Amnezia.

Supports AmneziaWG conf/native vpn, Amnezia Premium subscription import and country
selection, WireGuard conf, OpenVPN ovpn and experimental Xray VLESS Reality TCP/RAW
client JSON or a single vless URI in a file. Includes auto-connect, recovery,
optional Kill Switch, diagnostics, manual external IPv4 checks and RU/EN UI.
Only one VPN is active. Disconnect before changing a Premium country.
Pre-add Premium location latency measurement is not supported.

Open the Steam Library app and press **Y → Startup animation**. Use **A** or **← →** to choose Prism (2 s, default), Eclipse (2.2 s), or Off. Startup sound is on by default and can be muted separately. Off skips both without resetting your sound choice. Press **A** or tap to skip the intro. Settings apply to the next launch for this SteamOS user. Without a system WebP decoder the app goes straight to the menu.

### Unified setup for SteamOS x86-64

Check the installer against [SHA256SUMS.txt](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/SHA256SUMS.txt). Back up your original configurations and keys, disconnect the VPN and close V-Deck. In Desktop Mode exit Steam and run
`sh ~/Downloads/V-Deck-v0.5.0-alpha.7-Full-Setup.run` as the desktop user. Choose the Steam Library app,
the Decky panel, or both. Keep both selected if you use both. The graphical installer uses KDialog or Zenity and requests administrator access.
For terminal installation use `--components library decky`. Omit either component to remove it.
The library app uses system Python 3.10+, SDL2 and Cairo. The panel needs Decky under ~/homebrew.

If alpha.2 reported `Legacy profiles must be private`, rerun Full Setup with alpha.7. Keep the old plugin and its file permissions intact. Only accept a fresh installation if you have the original configurations or keys to import again. Run Setup with `--sync` for each additional Steam shortcut after exiting Steam.

Both interfaces share one system service. Closing the app or unloading the panel keeps the VPN running.
Use A to select, B to go back or close the app, X for diagnostics and Y for settings.
If Steam was running, exit Steam and repeat with `--sync` to register the shortcut.
Use `--remove` to remove the service and both interfaces while retaining profiles.

### Separate plugin ZIP for Decky-only operation

For a standalone plugin without the shared service, install the [plugin ZIP](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7.zip) through Decky's Developer ZIP installer. Never install the ZIP over a shared installation. Disconnect
and keep your original profiles before updating. Source ZIPs are not installers.
VPN clients are bundled. Docker is build-only and is not needed on Steam Deck.

### Updates in Gaming Mode

The alpha.7 shared update downloads about 2.8 MiB. It reuses verified native tools and launch assets already installed on the device. The update succeeded with 32 MiB free on the system partition in a Linux test environment. Choose **Full-Setup.run** for manual installation or repair.

From alpha.5 onward, either interface can update a **Setup.run** installation. A single update covers the shared service and all installed interfaces, preserving profiles, settings and Steam shortcuts. Steam can stay open. No new password prompt is needed.

1. In the Library app press **Y → Updates**. In Decky open **V-Deck → Settings → Updates**.
2. Enable **Pre-releases** in the app or **Include pre-releases** in Decky for test builds. Stable releases are the default. Choose **Check for updates**.
3. Select **Download**. You can keep the VPN connected, cancel the download or retry. V-Deck checks the size, SHA-256 and digital signature.
4. Select **Install**. If connected, choose **Disconnect VPN and install** and confirm. Traffic will go directly over the network, which may disconnect online games. Reconnect the VPN after updating if needed.
5. Wait for the service to restart. When the panel is installed, Decky and its other plugins restart too. Reopen V-Deck and check the version in **Updates**.

If the service or Decky fails to start, Setup attempts to restore the previous version. If V-Deck remains unavailable, use a trusted Full-Setup.run in Desktop Mode. If signature verification fails, installation stops. Check for updates again later.

**Standalone Decky ZIP** installations update only the plugin. Confirm the final prompt in Decky. Cancelling there leaves the VPN off. You can retry offline during the same plugin session. Decky handles replacement without automatic rollback. If the internal installer in Decky Loader 3.3.1 is unavailable, use the Developer ZIP installer.

GitHub receives the public IP and V-Deck version only when checking or downloading an update. Profiles and keys stay local. The updater downloads the detached `.sig` file automatically and verifies it with `/usr/bin/openssl`. No store listing is required.

### Using V-Deck

After wake or a Wi-Fi change, wait for verification. If recovery stops, check Wi-Fi and retry or turn VPN off for direct access. Use Finish disconnecting if cleanup is pending.

The current profile precedes favorites. Only fresh session latency appears on its card. Diagnostics show up to ten profile events from the last 100 local events. Notifications default to errors only. Premium countries can be searched and pinned offline. Requesting a new configuration may use a device slot. The refresh time applies to the configuration. Deleting a profile retains the subscription key. Removing a subscription from Deck removes its local key and profile while keeping the provider account and original file.

Open **Amnezia Premium → Refresh account** in either interface. Use a Premium subscription key file (`.vpn`) to see plan status, expiry and slots. **Active devices** lists issued device profiles, including offline devices. Compare the OS, last six support tag characters, country and configuration date before confirming. This Deck is protected. If the result is uncertain, refresh the list. A device with the key can return. Check the Amnezia dashboard for separate files that consume slots.

This is a preview. Full protocol compatibility, long-session stability and complete
DNS/IPv6 leak protection are not guaranteed. OpenVPN server-push-only routing/DNS
and unsupported Xray transports are outside the current scope.

No telemetry. Explicit IPv4 checks contact ipify/icanhazip over HTTPS. Connection
checks use control destinations. Premium credentials are sent to the provider for
requested operations. Never publish subscriptions, keys, profiles or raw logs.

The original code is available under [PolyForm Noncommercial 1.0.0](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/LICENSE) for noncommercial use.
Bundled components retain their licenses. Corresponding source accompanies the release.
