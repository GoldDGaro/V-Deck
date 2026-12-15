import {
  ButtonItem,
  DropdownItem,
  PanelSection,
  PanelSectionRow,
  ToggleField,
} from "@decky/ui";
import { useState } from "react";
import { updateSettings } from "./api";
import { BackPanel } from "./back-panel";
import { t, type Language } from "./i18n";
import { cardStyle, PanelAlert } from "./panel-ui";
import type { Settings } from "./types";
import type { RunOperation } from "./use-panel-state";

export function SettingsPage({
  settings,
  language,
  busy,
  notice,
  run,
  onUpdates,
  onBack,
}: {
  settings: Settings;
  language: Language;
  busy: boolean;
  notice: string;
  run: RunOperation;
  onUpdates: () => void;
  onBack: () => void;
}) {
  const [confirmKillSwitch, setConfirmKillSwitch] = useState(false);
  const save = (changes: Partial<Settings>, after?: () => void) => {
    const next = { ...settings, ...changes };
    return run(
      () =>
        updateSettings(
          next.auto_connect,
          next.kill_switch,
          next.language,
          next.kill_switch_warning_seen,
          next.notifications ?? "errors",
        ),
      after,
    );
  };

  if (confirmKillSwitch && !settings.kill_switch_warning_seen) {
    const cancel = () => setConfirmKillSwitch(false);
    return (
      <BackPanel language={language} busy={busy} onBack={cancel}>
        <PanelSection title={t(language, "killSwitch")}>
          <PanelAlert message={notice} />
          <PanelSectionRow>
            <div style={cardStyle}>{t(language, "killWarning")}</div>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                void save(
                  { kill_switch: true, kill_switch_warning_seen: true },
                  cancel,
                )
              }
            >
              {t(language, "enableKillSwitch")}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={cancel}>
              {t(language, "cancel")}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      </BackPanel>
    );
  }
  return (
    <BackPanel language={language} busy={busy} onBack={onBack}>
      <PanelSection title={t(language, "settings")}>
        <PanelAlert message={notice} />
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={onUpdates}>
            {t(language, "updates")}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            disabled={busy}
            label={t(language, "autoConnect")}
            checked={settings.auto_connect}
            onChange={(value) => void save({ auto_connect: value })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            disabled={busy}
            label={t(language, "killSwitch")}
            checked={settings.kill_switch}
            onChange={(value) => {
              if (value && !settings.kill_switch_warning_seen)
                setConfirmKillSwitch(true);
              else void save({ kill_switch: value });
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem
            label={t(language, "notificationMode")}
            layout="below"
            disabled={busy}
            selectedOption={settings.notifications ?? "errors"}
            rgOptions={[
              { data: "errors", label: t(language, "notificationsErrors") },
              { data: "all", label: t(language, "notificationsAll") },
              { data: "off", label: t(language, "notificationsOff") },
            ]}
            onChange={({ data }) => void save({ notifications: data })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem
            label={t(language, "language")}
            layout="below"
            disabled={busy}
            selectedOption={settings.language}
            rgOptions={[
              { data: "automatic", label: t(language, "automatic") },
              { data: "ru", label: t(language, "russian") },
              { data: "en", label: t(language, "english") },
            ]}
            onChange={({ data }) => void save({ language: data })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={onBack}>
            {t(language, "back")}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </BackPanel>
  );
}
