## V-Deck 0.5.0-alpha.7 · Компактное обновление

**Если загрузка alpha.6 останавливалась на 100% с сообщением о свободном месте**, заново проверьте обновления. С alpha.5 можно перейти сразу на alpha.7. Все функции управления Amnezia Premium из alpha.6 сохраняются.

1. В Decky откройте **V-Deck → Настройки → Обновления** или нажмите **Y → Обновления** в приложении из библиотеки Steam.
2. Включите **Предварительные версии** и нажмите **Проверить обновления**. Убедитесь, что появилась **0.5.0-alpha.7**. При общей установке пакет занимает около **2,8 МиБ**.
3. Нажмите **Скачать → Установить**. Если VPN активен, завершите сетевую игру и подтвердите отключение. После перезапуска Decky откройте V-Deck и сверьте версию. При необходимости снова включите VPN.

На стенде с ограниченным системным разделом обновление с alpha.5 и alpha.6 прошло при 32 МиБ свободного места. Проверены сохранение профилей и откат при сбое запуска службы. На физическом Steam Deck нужна проверка. Свободное место в разделе с играми может отличаться от доступного в `/var`.

Установщик проверяет цифровую подпись пакета и SHA-256 повторно используемых файлов. Если локальные файлы повреждены, установка останавливается до замены рабочей версии. В alpha.7 сообщения различают нехватку места, проблемы с правами и ошибки записи.

### Какой файл выбрать

- **[Full-Setup.run](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7-Full-Setup.run)** — первая установка, восстановление и ручное обновление из Desktop Mode. Сохраните резервную копию профилей, выключите VPN, закройте V-Deck и Steam, сверьте контрольную сумму.
- **-Setup.run** — компактный пакет для встроенного обновления общей установки. V-Deck загрузит его и подпись автоматически.
- **ZIP плагина** — только для отдельного плагина без общей службы.

[Контрольные суммы](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/SHA256SUMS.txt) · [Проверка на консоли](https://github.com/GoldDGaro/V-Deck/blob/v0.5.0-alpha.7/TESTING-0.5.0.md)

## English

If alpha.6 failed at 100% with a storage error, check again for **alpha.7**. From alpha.5 or alpha.6, open **V-Deck → Settings → Updates** in Decky or **Y → Updates** in the Steam Library app. Enable pre-releases, check, download and install. Finish online games before confirming VPN disconnection. Reopen V-Deck after Decky restarts.

The shared installer downloads about 2.8 MiB and reuses verified local components. It passed upgrade and rollback tests with 32 MiB free in a Linux test environment. For first installation or repair use [Full-Setup.run](https://github.com/GoldDGaro/V-Deck/releases/download/v0.5.0-alpha.7/V-Deck-v0.5.0-alpha.7-Full-Setup.run) in Desktop Mode. The compact package is for in-app updates only. Use the plugin ZIP only for standalone Decky installations.
