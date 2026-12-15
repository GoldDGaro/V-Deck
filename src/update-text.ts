// Copy for the interactive download and install steps. Shared update labels
// and backend error messages live in i18n.ts.
export const updateText = {
  en: {
    mb: "MB",
    updated: "Updated from",
    download: "Download",
    downloading: "Downloading",
    cancel: "Cancel download",
    cancelling: "Cancelling…",
    cancelled: "Download cancelled.",
    ready: "Downloaded and verified. You can install offline.",
    install: "Install",
    verify: "Checking the downloaded ZIP…",
    disconnect: "Disconnect VPN and install",
    warning:
      "Your traffic will go directly over the network. Online games may disconnect. If you cancel in Decky, the VPN will stay off.",
    confirm: "Confirm VPN disconnection",
    changed: "The VPN session changed. Check its status and try again.",
    disconnectFailed:
      "Could not disconnect the VPN. Check its status before retrying.",
    network: "Could not reach GitHub. Check Wi-Fi and try again.",
  },
  ru: {
    mb: "МБ",
    updated: "Обновлено с версии",
    download: "Скачать",
    downloading: "Скачивание",
    cancel: "Отменить скачивание",
    cancelling: "Отменяем…",
    cancelled: "Скачивание отменено.",
    ready: "Архив скачан и проверен. Установить можно без интернета.",
    install: "Установить",
    verify: "Проверяем скачанный архив…",
    disconnect: "Отключить VPN и установить",
    warning:
      "Трафик пойдёт напрямую. Сетевая игра может потерять связь. Если отменить установку в Decky, VPN останется выключенным.",
    confirm: "Подтвердить отключение VPN",
    changed: "Подключение VPN изменилось. Проверьте его и повторите попытку.",
    disconnectFailed:
      "Не удалось отключить VPN. Проверьте состояние подключения и повторите попытку.",
    network: "Нет связи с GitHub. Проверьте Wi-Fi и повторите попытку.",
  },
} as const;
