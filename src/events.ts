import type { ProfileEvent, Settings } from "./types";
import type { Language } from "./i18n";

const messages: Record<string, [string, string]> = {
  connected: ["VPN connected", "VPN подключён"],
  disconnected: ["VPN off", "VPN выключен"],
  failed: ["VPN could not connect", "Не удалось подключить VPN"],
  lost: ["VPN lost. Reconnecting…", "Связь с VPN потеряна. Восстанавливаем…"],
  recovered: ["VPN restored", "VPN восстановлен"],
  network: ["Network check", "Проверка сети"],
  retry: ["Retry failed", "Попытка не удалась"],
  exhausted: [
    "VPN recovery failed. Check Wi-Fi and retry in V-Deck.",
    "VPN не восстановился. Проверьте Wi-Fi и повторите попытку в V-Deck.",
  ],
  cleanup_failed: [
    "Finish disconnecting in V-Deck",
    "Завершите отключение в V-Deck",
  ],
};
export function eventLabel(kind: string, language: Language) {
  return messages[kind]?.[language === "ru" ? 1 : 0] ?? kind;
}
export function shouldNotify(kind: string, mode: Settings["notifications"]) {
  return (
    !["network", "retry"].includes(kind) &&
    (mode === "all" ||
      (mode !== "off" &&
        ["failed", "lost", "exhausted", "cleanup_failed"].includes(kind)))
  );
}
export function nextNotification(
  events: ProfileEvent[],
  lastId: string | null,
  mode: Settings["notifications"],
) {
  if (lastId === null || mode === "off") return;
  const start = lastId ? events.findIndex((e) => e.id === lastId) + 1 : 0;
  if (lastId && !start) return;
  // A brief outage already resolved by the next snapshot needs no error alert.
  const last = events
    .slice(start)
    .reverse()
    .find((e) => !["network", "retry"].includes(e.kind));
  if (last && shouldNotify(last.kind, mode)) return last;
}

export function notification(
  events: ProfileEvent[],
  lastId: string | null,
  mode: Settings["notifications"],
) {
  return nextNotification(events, lastId, mode)?.kind;
}
