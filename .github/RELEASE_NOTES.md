## V-Deck 0.5.0-alpha.6 · Amnezia Premium

**Обновление с alpha.5 прямо из игрового режима**

1. В Decky откройте **V-Deck → Настройки → Обновления**. В приложении из библиотеки Steam нажмите **Y → Обновления**.
2. Включите **Предварительные версии**, нажмите **Проверить обновления → Скачать → Установить**. V-Deck автоматически проверит SHA-256 и подпись пакета.
3. При активном VPN завершите сетевую игру и подтвердите отключение. Дождитесь перезапуска службы и Decky. Снова откройте V-Deck и проверьте версию. При необходимости включите VPN заново.

При общей установке обновятся служба и все установленные интерфейсы. Профили, настройки и ярлыки Steam сохраняются. Отдельный ZIP обновляет только плагин через установщик Decky.

### Что проверить на Steam Deck

- В **Amnezia Premium** нажмите **Обновить данные**. Сверьте статус подписки, дату окончания и число занятых мест. Повторно импортировать сохранённый ключ не требуется.
- В **Активных устройствах** видны система, последние шесть знаков кода поддержки, страна и дата выдачи конфигурации. В списке могут быть устройства вне сети. Отдельные файлы также могут занимать места.
- Если лимит исчерпан, выберите устройство, VPN на котором можно прервать. Проверьте метку и подтвердите отвязку. Текущий Steam Deck защищён. Дождитесь проверки результата и повторите выбор страны. Если связь прервалась, сначала обновите список. Устройство с сохранённым ключом сможет занять место снова.

Управление подпиской проверено на тестовых данных. Нужна проверка на Steam Deck с реальной подпиской. Не публикуйте ключи, конфигурации и полные журналы.

### Первая установка и переход с alpha.4 или более ранней общей установки

Сохраните копии профилей, отключите VPN, закройте V-Deck и выйдите из Steam. В Desktop Mode скачайте [Setup.run для SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.6/V-Deck-v0.5.0-alpha.6-Setup.run), сверьте [SHA-256](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.6/SHA256SUMS.txt) и запустите установщик. Если нужны оба интерфейса, оставьте оба выбранными. [Инструкция по проверке](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.6/TESTING-0.5.0.md).

## English

**From alpha.5**, open **V-Deck → Settings → Updates** in Decky or press **Y → Updates** in the Steam Library app. Enable pre-releases, check for updates, download and install. Finish online games before confirming disconnection. Reopen V-Deck after Decky restarts. One update covers the shared service and all installed interfaces. A standalone ZIP updates only the plugin.

Open **Amnezia Premium → Refresh account** to see the subscription status, expiry, occupied slots and available countries. **Active devices** shows issued device profiles, including offline devices. Check the OS, support tag suffix, country and date before unlinking a device. Its VPN may disconnect. This Deck is protected. Refresh the list if the result is unclear. Keeping the key on a device lets it claim a slot again.

This preview uses a third-party integration tested with synthetic data. Please keep credentials private. For a first install or a shared installation on alpha.4 or earlier, use [Setup for SteamOS x86-64](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.6/V-Deck-v0.5.0-alpha.6-Setup.run) in Desktop Mode. [Guide](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.6/README.md#english) · [Checksums](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.6/SHA256SUMS.txt).
