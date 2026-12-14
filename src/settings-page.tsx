import {
  ButtonItem,
  DialogButton,
  PanelSection,
  PanelSectionRow,
  ToggleField,
} from "@decky/ui";
import { updateSettings } from "./api";
import { t, type Language } from "./i18n";
import { cardStyle, panelStyle, PanelAlert } from "./panel-ui";
import type { Settings } from "./types";
import type { RunOperation } from "./use-panel-state";

export function SettingsPage({
  settings,
  language,
  busy,
  notice,
  run,
  onBack,
}: {
  settings: Settings;
  language: Language;
  busy: boolean;
  notice: string;
  run: RunOperation;
  onBack: () => void;
}) {
  const saveSettings = (
    autoConnect: boolean,
    killSwitch: boolean,
    nextLanguage: string,
    warningSeen: boolean,
    notifications = settings.notifications ?? "errors",
  ) =>
    run(() =>
      updateSettings(
        autoConnect,
        killSwitch,
        nextLanguage,
        warningSeen,
        notifications,
      ),
    );
  const requestKillSwitch = (enabled: boolean) => {
    if (enabled && !settings.kill_switch_warning_seen) {
      return;
    }
    void saveSettings(
      settings.auto_connect,
      enabled,
      settings.language,
      settings.kill_switch_warning_seen,
    );
  };
  return (
    <div style={panelStyle}>
      <PanelSection title={t(language, "settings")}>
        <PanelAlert message={notice} />
        <PanelSectionRow>
          <ToggleField
            disabled={busy}
            label={t(language, "autoConnect")}
            checked={settings.auto_connect}
            onChange={(value) =>
              void saveSettings(
                value,
                settings.kill_switch,
                settings.language,
                settings.kill_switch_warning_seen,
              )
            }
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            disabled={busy}
            label={t(language, "killSwitch")}
            checked={settings.kill_switch}
            onChange={requestKillSwitch}
          />
        </PanelSectionRow>
        {!settings.kill_switch_warning_seen ? (
          <PanelSectionRow>
            <div style={cardStyle}>
              <div style={{ marginBottom: 8 }}>
                {t(language, "killWarning")}
              </div>
              <DialogButton
                disabled={busy}
                onClick={() =>
                  void saveSettings(
                    settings.auto_connect,
                    true,
                    settings.language,
                    true,
                  )
                }
              >
                {t(language, "confirm")}
              </DialogButton>
            </div>
          </PanelSectionRow>
        ) : null}
        <PanelSectionRow>
          <strong>
            {language === "ru" ? "Уведомления Decky" : "Decky notifications"}
          </strong>
        </PanelSectionRow>
        {(["errors", "all", "off"] as const).map((mode) => (
          <PanelSectionRow key={mode}>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                void saveSettings(
                  settings.auto_connect,
                  settings.kill_switch,
                  settings.language,
                  settings.kill_switch_warning_seen,
                  mode,
                )
              }
            >
              {
                (language === "ru"
                  ? { all: "Все", errors: "Только ошибки", off: "Выключены" }
                  : { all: "All", errors: "Errors only", off: "Off" })[mode]
              }
              {(settings.notifications ?? "errors") === mode ? " ✓" : ""}
            </ButtonItem>
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <div style={{ ...cardStyle, fontWeight: 600 }}>
            {t(language, "language")}
          </div>
        </PanelSectionRow>
        {(["automatic", "ru", "en"] as const).map((value) => (
          <PanelSectionRow key={value}>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                void saveSettings(
                  settings.auto_connect,
                  settings.kill_switch,
                  value,
                  settings.kill_switch_warning_seen,
                )
              }
            >
              {value === "automatic"
                ? t(language, "automatic")
                : value === "ru"
                  ? t(language, "russian")
                  : t(language, "english")}
              {settings.language === value ? " ✓" : ""}
            </ButtonItem>
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={onBack}>
            {t(language, "back")}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </div>
  );
}
