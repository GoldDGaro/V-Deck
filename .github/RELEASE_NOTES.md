## V-Deck 0.5.0-alpha.3 для Steam Deck

**[Скачать единый установщик для SteamOS](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.3/V-Deck-v0.5.0-alpha.3-Setup.run)** · [Скриншоты обоих интерфейсов](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.3/README.md#скриншоты) · [SHA-256](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.3/SHA256SUMS.txt)

**Исправили ошибку установки `Legacy profiles must be private`.** Если она появилась в alpha.2, скачайте новый **Setup.run** и повторите установку. Сохраните старый плагин и права на его папки. Установщик сам перенесёт совместимые профили, в том числе когда часть файлов принадлежит пользователю SteamOS.

Аккаунт Steam выбирается для ярлыка. Для второго и третьего аккаунта повторите запуск с `--sync` при закрытом Steam. Приложение из библиотеки работает без Decky Loader, а с панелью делит один сеанс VPN.

![Приложение V-Deck в режиме игры на тестовом стенде с демонстрационными данными](https://raw.githubusercontent.com/GoldDGaro/V-Deck/v0.5.0-alpha.3/docs/screenshots/library-home.png)

*Главный экран приложения 0.5.0-alpha.2 на тестовом стенде с демонстрационными данными.*

Если перенос не прошёл проверку, можно отменить установку или продолжить без переноса. Старые файлы останутся на месте. Если нет исходных конфигураций или ключей для повторного импорта, выберите «Нет».

### Установка и проверка

1. Сохраните исходные конфигурации отдельно, отключите VPN и полностью выйдите из Steam в Desktop Mode.
2. Сверьте SHA-256 с `SHA256SUMS.txt`. Запустите `sh ~/Downloads/V-Deck-v0.5.0-alpha.3-Setup.run` от обычного пользователя. Выберите приложение, панель или оба интерфейса. Для установки службы понадобится пароль администратора. Если выбрана панель, понадобится установленный Decky Loader.
3. Вернитесь в Gaming Mode. Если установили оба интерфейса, подключитесь из библиотеки, закройте окно кнопкой B и отключите VPN через панель. Повторите в обратном порядке. Проверьте состояние после сна и обрыва Wi-Fi.

Это тестовая сборка. При первом переходе установщик копирует поддерживаемые данные предыдущей версии. Обновляйте общую установку следующим Setup. [Отдельный ZIP](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.3/V-Deck-v0.5.0-alpha.3.zip) предназначен для прежнего режима Decky без общей службы. Архив `-source.zip` содержит исходники. Не публикуйте ключи, конфигурации и журналы.

[Инструкция и проверка на консоли](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.3/TESTING-0.5.0.md)

## English

This fixes `Legacy profiles must be private` during migration from Decky. Rerun the new Setup without removing your plugin or changing file permissions. The Steam account selection is for the shortcut only. With Steam closed, run Setup with `--sync` to add another account. If migration cannot proceed, choose No unless you have your original files or keys for re-import. Both choices preserve the original files.

[Download the unified installer](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.3/V-Deck-v0.5.0-alpha.3-Setup.run). Back up your profiles, disconnect the VPN and exit Steam in Desktop Mode. Check SHA-256 against `SHA256SUMS.txt`. Run `sh ~/Downloads/V-Deck-v0.5.0-alpha.3-Setup.run` as your regular user. Select the Steam Library app, the Decky panel or both. Setup needs administrator authorization to install the shared service. Only the panel requires Decky Loader.

If you installed both interfaces, connect from the library in Gaming Mode, close the app with B and disconnect from the panel. Test the reverse direction and recovery after suspend and Wi-Fi loss. This alpha needs on-device testing. Keep your original profiles. Use the next Setup for shared installations. The separate plugin ZIP retains the legacy Decky installation mode. Keep keys, profiles and logs private.

[Installation and limitations](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.3/README.md#english) · [License](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.3/LICENSE)
