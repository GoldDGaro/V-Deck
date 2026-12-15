## Установка на Steam Deck

**Скачайте `V-Deck-v0.4.0-rc.1.zip`** в разделе Assets. Сохраните исходные конфигурации отдельно и отключите VPN перед первой установкой. В Gaming Mode откройте **Decky → Settings → Developer → Install Plugin from ZIP File** и выберите архив. Если раздел скрыт, включите Developer Mode в настройках Decky. Архив с суффиксом `-source` содержит исходный код.

## Что проверить в RC

- В **V-Deck → Настройки → Обновления** включите «Предварительные версии» и нажмите «Проверить обновления». Пока нет более новой версии, сообщение об отсутствии обновлений ожидаемо.
- Следующее обновление можно скачать через VPN. Видны размер ZIP, прогресс и кнопка отмены. После проверки SHA-256 выберите «Отключить VPN и установить» или «Установить». Отключение нужно подтвердить отдельно. При отмене в окне Decky VPN останется выключенным.
- При закрытой панели полный опрос состояния приостанавливается. Восстановление VPN и уведомления продолжают работать.
- Проверьте возврат кнопкой B, выбор языка и уведомлений, подтверждение Kill Switch и обновление диагностики после сна.
- Исправлены блокировка обновления после неудачного подключения, устаревшее состояние после перезагрузки и ложное предупреждение о DNS.

[Сценарий теста](https://github.com/GoldDGaro/V-Deck/blob/v0.4.0-rc.1/TESTING-0.4.0.md) · [Установка и ограничения](https://github.com/GoldDGaro/V-Deck/blob/v0.4.0-rc.1/README.md)

## English

Install **V-Deck-v0.4.0-rc.1.zip** once using Decky's Developer ZIP installer in Gaming Mode. Disconnect the VPN first and keep your original profiles. The `-source.zip` is for developers.

Under **Settings → Updates**, enable **Include pre-releases** to test the next build when available. Download through your current connection, cancel or retry, then confirm VPN disconnection and installation separately. Cancelling in Decky leaves the VPN off. This build also reduces background panel activity and improves controller navigation, diagnostics, reboot handling and error recovery.

This is a test release for Steam Deck. The installer integration targets Decky Loader 3.3.1 and needs on-device testing. If unavailable, use the Developer ZIP installer. V-Deck runs with elevated privileges. Keep VPN keys, subscriptions, raw profiles and logs private.

[Checksums and corresponding source](https://github.com/GoldDGaro/V-Deck/releases/tag/v0.4.0-rc.1) · [License](https://github.com/GoldDGaro/V-Deck/blob/v0.4.0-rc.1/LICENSE)
