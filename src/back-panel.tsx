import { Focusable } from "@decky/ui";
import type { ReactNode } from "react";
import { t, type Language } from "./i18n";
import { panelStyle } from "./panel-ui";

// Handle B inside the current Decky focus tree only. A picker, dropdown or
// keyboard above the panel keeps its own cancel action.
export function BackPanel({
  language,
  onBack,
  busy,
  children,
}: {
  language: Language;
  onBack: () => void;
  busy?: boolean;
  children: ReactNode;
}) {
  return (
    <Focusable
      style={panelStyle}
      onCancelActionDescription={busy ? undefined : t(language, "back")}
      onCancelButton={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (!busy && !event.detail?.is_repeat) onBack();
      }}
    >
      {children}
    </Focusable>
  );
}
