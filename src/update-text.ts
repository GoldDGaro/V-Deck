import { type Language, t } from "./i18n";
import type { UpdateResponse } from "./types";

export function storageMessage(
  language: Language,
  managed: boolean,
  {
    storage_area,
    needed_mib: needed,
    free_mib: free,
  }: Partial<UpdateResponse> = {},
) {
  let warning = t(language, "updateStorage");
  if (storage_area === "managed" || (!storage_area && managed))
    warning = t(language, "updateSystemSpace");
  else if (storage_area === "decky_cache")
    warning = t(language, "updateCacheSpace");
  else if (storage_area === "decky_plugin")
    warning = t(language, "updatePluginSpace");

  // Counts refer to the failed step, including the space needed to unpack.
  if (
    needed == null ||
    free == null ||
    !Number.isSafeInteger(needed) ||
    !Number.isSafeInteger(free) ||
    free < 0 ||
    needed <= free
  )
    return warning;
  const amounts =
    language === "ru"
      ? `Нужно ${needed} МиБ, свободно ${free} МиБ.`
      : `Requires ${needed} MiB, ${free} MiB free.`;
  return `${warning}\n${amounts}`;
}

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
    verify: "Verifying the update…",
    unified: "All installed components",
    installing: "Installing V-Deck",
    unknown: "Reopen Updates to check installation status.",
    failed: "Could not install V-Deck",
    direct: "If you cancel in Decky, the VPN will stay off.",
    disconnect: "Disconnect VPN and install",
    warning:
      "Your traffic will go directly over the network. Online games may disconnect.",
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
    ready: "Обновление проверено. Установить можно без интернета.",
    install: "Установить",
    verify: "Проверяем обновление…",
    unified: "Все установленные компоненты",
    installing: "Устанавливаем V-Deck",
    unknown:
      "Откройте раздел обновлений заново, чтобы проверить статус установки.",
    failed: "Не удалось установить V-Deck",
    direct: "Если отменить установку в Decky, VPN останется выключенным.",
    disconnect: "Отключить VPN и установить",
    warning: "Трафик пойдёт напрямую. Сетевая игра может потерять связь.",
    confirm: "Подтвердить отключение VPN",
    changed: "Подключение VPN изменилось. Проверьте его и повторите попытку.",
    disconnectFailed:
      "Не удалось отключить VPN. Проверьте состояние подключения и повторите попытку.",
    network: "Нет связи с GitHub. Проверьте Wi-Fi и повторите попытку.",
  },
} as const;
