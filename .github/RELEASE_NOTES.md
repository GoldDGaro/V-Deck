## V-Deck 0.5.0-alpha.2 для Steam Deck

**[Скачать единый установщик для SteamOS](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.2/V-Deck-v0.5.0-alpha.2-Setup.run)** · [Скриншоты обоих интерфейсов](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.2/README.md#скриншоты) · [SHA-256](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.2/SHA256SUMS.txt)

Подключитесь из библиотеки Steam, закройте окно кнопкой **B** и запускайте игру. Проверить сеанс или отключиться можно через **••• → Decky → V-Deck**. Приложение работает и без Decky Loader.

![Приложение V-Deck в режиме игры на тестовом стенде с демонстрационными данными](https://raw.githubusercontent.com/GoldDGaro/V-Deck/v0.5.0-alpha.2/docs/screenshots/library-home.png)

*Главный экран приложения на тестовом стенде с демонстрационными данными.*

Обновили AmneziaWG Go до `v3.1.20261116`. Автоматический MTU учитывает S4, чтобы крупные пакеты помещались в туннель. При обновлении с alpha.1 отключите VPN и ещё раз выберите нужные интерфейсы в установщике.

### Установка и проверка

1. Сохраните исходные конфигурации отдельно, отключите VPN и полностью выйдите из Steam в Desktop Mode.
2. Сверьте SHA-256 с `SHA256SUMS.txt`. Запустите `sh ~/Downloads/V-Deck-v0.5.0-alpha.2-Setup.run` от обычного пользователя. Выберите приложение, панель или оба интерфейса. Для установки службы понадобится пароль администратора. Если выбрана панель, понадобится установленный Decky Loader.
3. Вернитесь в Gaming Mode. Если установили оба интерфейса, подключитесь из библиотеки, закройте окно кнопкой B и отключите VPN через панель. Повторите в обратном порядке. Проверьте состояние после сна и обрыва Wi-Fi.

Это тестовая сборка. При первом переходе установщик копирует поддерживаемые данные предыдущей версии. Обновляйте общую установку следующим Setup. [Отдельный ZIP](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.2/V-Deck-v0.5.0-alpha.2.zip) предназначен для прежнего режима Decky без общей службы. Архив `-source.zip` содержит исходники. Не публикуйте ключи, конфигурации и журналы.

[Инструкция и проверка на консоли](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.2/TESTING-0.5.0.md)

## English

This build updates AmneziaWG Go to `v3.1.20261116` and reserves S4 padding in automatic MTU selection. For an upgrade from alpha.1, disconnect and select the interfaces you want to keep.

[Download the unified installer](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.2/V-Deck-v0.5.0-alpha.2-Setup.run). Back up your profiles, disconnect the VPN and exit Steam in Desktop Mode. Check SHA-256 against `SHA256SUMS.txt`. Run `sh ~/Downloads/V-Deck-v0.5.0-alpha.2-Setup.run` as your regular user. Select the Steam Library app, the Decky panel or both. Setup needs administrator authorization to install the shared service. Only the panel requires Decky Loader.

If you installed both interfaces, connect from the library in Gaming Mode, close the app with B and disconnect from the panel. Test the reverse direction and recovery after suspend and Wi-Fi loss. This alpha needs on-device testing. Keep your original profiles. Use the next Setup for shared installations. The separate plugin ZIP retains the legacy Decky installation mode. Keep keys, profiles and logs private.

[Installation and limitations](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.2/README.md#english) · [License](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.2/LICENSE)
