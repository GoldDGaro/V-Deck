## V-Deck 0.5.0-alpha.5 для Steam Deck

**[Скачать установщик для SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.5/V-Deck-v0.5.0-alpha.5-Setup.run)** · [Контрольные суммы](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.5/SHA256SUMS.txt) · [Как проверить на консоли](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.5/TESTING-0.5.0.md)

### Переход с alpha.4 и более ранних версий

Для общей установки один раз запустите новый **Setup.run** в режиме рабочего стола. Сохраните копии конфигураций, отключите VPN, закройте V-Deck и полностью выйдите из Steam. Сверьте SHA-256. Откройте файл в Dolphin или выполните от обычного пользователя в Konsole

```sh
sh ~/Downloads/V-Deck-v0.5.0-alpha.5-Setup.run
```

Понадобится пароль администратора. Если пользуетесь обоими интерфейсами, оставьте выбранными **приложение в библиотеке Steam и панель Decky Loader**. Профили общей службы сохраняются. ZIP предназначен только для отдельного плагина без общей службы.

### Следующие обновления из игрового режима

- В приложении из библиотеки нажмите **Y → Обновления** или откройте **V-Deck → Настройки → Обновления** в Decky.
- Для тестовых сборок включите **Предварительные версии**. Нажмите **Проверить обновления**. Если alpha.5 самая новая, скачивать пока нечего.
- Когда выйдет следующая подписанная версия, нажмите **Скачать**, затем **Установить**. Подтвердите отключение активного VPN. Это прервёт туннель и может повлиять на сетевую игру.
- Обновятся общая служба и все выбранные при установке интерфейсы. Дождитесь завершения. Decky может перезапуститься. Если приложение открыто, закройте и снова запустите его из библиотеки. Выходить из Steam не требуется.

Проверка запускается по запросу. Загрузку можно отменить. V-Deck проверяет SHA-256 и подпись файла. При ошибке запуска службы установщик пытается восстановить предыдущую версию. Не выключайте консоль во время установки. У отдельного ZIP заменой управляет Decky, автоматический откат для него не предусмотрен.

## English

**[Download Setup for SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.5/V-Deck-v0.5.0-alpha.5-Setup.run)** · [Checksums](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.5/SHA256SUMS.txt) · [Installation guide](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.5/README.md#english)

Shared installations on alpha.4 or earlier need one Desktop Mode upgrade. Back up configurations, disconnect the VPN, close V-Deck, exit Steam and verify the download. Run Setup as your desktop user and keep both interfaces selected if you use both. The plugin ZIP is only for standalone Decky installations.

For subsequent signed releases, use **Y → Updates** in the Steam Library app or **V-Deck → Settings → Updates** in Decky. Enable pre-releases to test preview builds. Check, download, then confirm installation and VPN disconnection. Both interfaces share one download and update the installed components together. Decky may restart. Reopen the Library app after updating. Stay in Gaming Mode and keep power connected until installation finishes.

The updater verifies a detached signature and SHA-256 before installing. Shared Setup attempts rollback on service startup failure. Standalone ZIP installations use Decky's installer without automatic rollback. This preview needs testing on Steam Deck.
