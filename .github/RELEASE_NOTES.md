## V-Deck 0.5.0-alpha.4 для Steam Deck

**[Скачать Setup.run для SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4-Setup.run)** · [Контрольные суммы](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/SHA256SUMS.txt) · [Инструкция и проверка на консоли](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/TESTING-0.5.0.md)

### Две заставки для приложения из библиотеки Steam

- По умолчанию при запуске играет «Призма» со звуком (2 с). Нажмите **A** или коснитесь экрана, чтобы пропустить заставку. Это не меняет состояние VPN.
- В приложении нажмите **Y → Заставка**. Кнопкой **A** или стрелками **← →** выберите «Призму», «Затмение» (2,2 с) или «Выкл.». Изменения вступят в силу при следующем запуске.
- **Звук заставки** отключается отдельно. Если отключить саму заставку, звук тоже не проиграется. Выбор звука сохранится.
- При выходе из сна и открытии боковой панели Decky заставка не повторяется. Пока идёт анимация, приложение запрашивает состояние VPN.

![Заставка и звук в настройках приложения V-Deck](https://raw.githubusercontent.com/GoldDGaro/V-Deck/v0.5.0-alpha.4/docs/screenshots/library-settings.png)

*Экран настроек на тестовом стенде с демонстрационными данными.*

### Обновление с alpha.3

1. Сохраните копию конфигураций, отключите VPN и закройте V-Deck. В режиме рабочего стола скачайте установщик, затем полностью выйдите из Steam.
2. Сверьте SHA-256. Откройте файл в Dolphin или выполните в Konsole `sh ~/Downloads/V-Deck-v0.5.0-alpha.4-Setup.run` от обычного пользователя. Понадобится пароль администратора.
3. Оставьте выбранным **приложение в библиотеке Steam**. Если пользуетесь боковой панелью, оставьте и **панель Decky Loader**. Установщик сохраняет профили общей службы. Отдельный ZIP предназначен для установки только плагина в прежнем режиме.
4. Вернитесь в игровой режим. Проверьте звук и плавность обеих заставок, пропуск кнопкой A и сохранение настроек после перезапуска.

Предварительная версия для проверки на Steam Deck. При отсутствии системного декодера WebP сразу откроется меню. Если аудиоустройство недоступно, заставка пройдёт без звука.

## English

**[Download the SteamOS x86-64 installer](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/V-Deck-v0.5.0-alpha.4-Setup.run)** · [Checksums](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.4/SHA256SUMS.txt) · [Installation guide](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.4/README.md#english)

Launch V-Deck from the Steam Library. Press **Y → Startup animation** to choose **Prism** (2 s, default), **Eclipse** (2.2 s), or **Off**. Sound is on by default and can be muted separately. Press **A** or tap to skip. The intro does not replay on wake or when opening Decky. Without a system WebP decoder the app opens the menu immediately.

To upgrade from alpha.3, back up your configurations, disconnect the VPN, close V-Deck and exit Steam in Desktop Mode. Verify the checksum, then run `sh ~/Downloads/V-Deck-v0.5.0-alpha.4-Setup.run` as your regular user. Keep the Steam Library app selected, along with the Decky panel if you use it. Setup preserves shared profiles. The plugin-only ZIP does not include the animations.

This pre-release needs testing on Steam Deck. Please check playback, sound, skipping and saved preferences. Keep keys, configurations and logs private.
