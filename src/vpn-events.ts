import { addEventListener, removeEventListener, toaster } from "@decky/api";
import { eventLabel, shouldNotify } from "./events";
import type { Language } from "./i18n";
import type { Settings } from "./types";

export interface VpnEvent {
  id: string;
  kind: string;
  language: Language;
  notifications: Settings["notifications"];
}

// The history snapshot and the push event can arrive in either order.
const delivered = new Set<string>();
export function notifyOnce(id: string, kind: string, language: Language) {
  if (delivered.has(id)) return;
  delivered.add(id);
  if (delivered.size > 100) delivered.delete(delivered.values().next().value!);
  try {
    toaster.toast({ title: "V-Deck", body: eventLabel(kind, language) });
  } catch {
    // Losing the overlay must never mark the VPN state as unavailable.
  }
}

// The plugin outlives its panel. This listener needs no snapshot or timer
// during normal gameplay, including when another plugin is selected.
export function listenForNotifications() {
  const onEvent = (event: VpnEvent) => {
    if (shouldNotify(event.kind, event.notifications))
      notifyOnce(event.id, event.kind, event.language);
  };
  addEventListener("vpn_event", onEvent);
  return () => removeEventListener("vpn_event", onEvent);
}
