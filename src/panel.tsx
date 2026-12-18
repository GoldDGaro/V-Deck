import {
  ButtonItem,
  Focusable,
  NavEntryPositionPreferences,
  PanelSection,
  PanelSectionRow,
  TextField,
} from "@decky/ui";
import { useLayoutEffect, useRef, useState } from "react";
import { BackPanel } from "./back-panel";
import { deleteConnection, disconnect, renameConnection } from "./api";
import { panelErrorMessage, rpcErrorMessage, t } from "./i18n";
import { sortConnections, truncateName } from "./model";
import { cardStyle, panelStyle, PanelAlert } from "./panel-ui";
import { ImportDebugLog } from "./import-debug-log";
import { ImportPage } from "./import-page";
import { SettingsPage } from "./settings-page";
import { UpdatesPage, isUpdateIdle } from "./updates-page";
import { DiagnosticsPage } from "./diagnostics-page";
import { ConnectionCard } from "./connection-card";
import { PremiumPage } from "./premium-ui";
import { usePanelState } from "./use-panel-state";

type Page =
  | "main"
  | "import"
  | "premium"
  | "settings"
  | "updates"
  | "diagnostics"
  | "rename"
  | "delete";
export function VDeckContent() {
  const {
    snapshot,
    statusUnavailable,
    coreError,
    language,
    busy,
    error,
    setError,
    refresh,
    run,
  } = usePanelState();
  const [page, setPage] = useState<Page>("main");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [premiumParent, setPremiumParent] = useState<"main" | "import">("main");
  const returnTarget = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (page !== "main" || !selectedId) return;
    // Wait until Steam's focus tree has registered the remounted buttons.
    const frame = requestAnimationFrame(() => {
      const target = returnTarget.current;
      target?.focus({ preventScroll: true });
      target?.scrollIntoView?.({ block: "nearest" });
      setSelectedId(null);
    });
    return () => cancelAnimationFrame(frame);
  }, [page, selectedId]);
  const navigate = (next: Page) => {
    if (next === "premium")
      setPremiumParent(page === "import" ? "import" : "main");
    setError("");
    setPage(next);
  };
  const [premiumFile, setPremiumFile] = useState<[string, string]>();
  const back = () => navigate("main");
  if (statusUnavailable && coreError) {
    const locale =
      snapshot?.resolved_language ??
      (navigator.language?.startsWith("ru") ? "ru" : "en");
    return (
      <PanelSection title="V-Deck">
        <PanelAlert message={rpcErrorMessage(locale, coreError)} />
        <ButtonItem
          layout="below"
          onClick={() => void refresh().catch(() => undefined)}
        >
          {t(locale, "refresh")}
        </ButtonItem>
      </PanelSection>
    );
  }
  if (!snapshot) {
    return (
      <PanelSection title={t(language, "loading")}>
        {statusUnavailable ? (
          <div role="alert">{t(language, "statusUnavailable")}</div>
        ) : null}
      </PanelSection>
    );
  }

  const runtime = snapshot.runtime;
  const recovering = runtime.state === "RECOVERING";
  const exhausted =
    runtime.state === "ERROR" && runtime.error_code === "RECOVERY_EXHAUSTED";
  const recoveryOnCard = page === "main" && (recovering || exhausted);
  const statusWarning = statusUnavailable
    ? t(language, "statusUnavailable")
    : "";
  const runtimeCode =
    runtime.error_code && !recoveryOnCard && !statusUnavailable
      ? runtime.error_code
      : "";
  const issue = error || runtimeCode;
  const visibleError = [
    statusWarning,
    issue && panelErrorMessage(language, issue),
  ]
    .filter(Boolean)
    .join("\n");

  const errorView = <PanelAlert message={visibleError} />;
  const selected = snapshot.connections.find(
    (connection) => connection.id === selectedId,
  );
  if (page === "import")
    return (
      <ImportPage
        language={language}
        notice={visibleError}
        refresh={refresh}
        onBack={back}
        onPremium={(file) => {
          setSelectedId(null);
          setPremiumFile(file);
          navigate("premium");
        }}
      />
    );
  if (page === "settings")
    return (
      <SettingsPage
        language={language}
        settings={snapshot.settings}
        notice={visibleError}
        busy={busy}
        run={run}
        onUpdates={() => navigate("updates")}
        onBack={back}
      />
    );
  if (page === "updates")
    return (
      <UpdatesPage
        key={`${snapshot.version}/${!!snapshot.settings.update_prereleases}`}
        version={snapshot.version}
        managed={snapshot.managed}
        prereleases={snapshot.settings.update_prereleases ?? false}
        disconnected={!statusUnavailable && isUpdateIdle(snapshot)}
        connectedId={
          !statusUnavailable &&
          runtime.state === "CONNECTED" &&
          !runtime.checking_network &&
          snapshot.settings.desired_state === "ON" &&
          runtime.started_at
            ? (runtime.connection_id ?? undefined)
            : undefined
        }
        startedAt={runtime.started_at ?? undefined}
        refresh={refresh}
        language={language}
        notice={visibleError}
        busy={busy}
        run={run}
        onBack={() => navigate("settings")}
      />
    );
  if (page === "diagnostics" && selected)
    return (
      <DiagnosticsPage
        key={selected.id}
        events={snapshot.events?.filter((e) => e.connection_id === selected.id)}
        sessionKey={[
          runtime.connection_id,
          runtime.state,
          runtime.started_at,
          runtime.checking_network,
          statusUnavailable,
        ].join("/")}
        connection={selected}
        codes={
          runtime.connection_id === selected.id
            ? [runtime.error_code, runtime.recovery_error_code].filter(
                (code): code is string => !!code,
              )
            : []
        }
        language={language}
        notice={visibleError}
        onBack={back}
      />
    );
  if (page === "premium") {
    return (
      <PremiumPage
        initialFile={premiumFile}
        initialId={selected?.premium_id}
        disconnected={runtime.state === "DISCONNECTED" && !statusUnavailable}
        language={language}
        onBack={() => navigate(premiumParent)}
        onImported={async () => {
          await refresh();
          setPage("main");
        }}
      />
    );
  }

  if (page === "rename" && selected) {
    return (
      <BackPanel language={language} busy={busy} onBack={back}>
        <PanelSection title={t(language, "rename")}>
          {errorView}
          <PanelSectionRow>
            <TextField
              label={t(language, "connectionName")}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy || !name.trim()}
              onClick={() =>
                void run(() => renameConnection(selected.id, name), back)
              }
            >
              {t(language, "save")}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={back}>
              {t(language, "cancel")}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      </BackPanel>
    );
  }

  if (page === "delete" && selected) {
    return (
      <BackPanel language={language} busy={busy} onBack={back}>
        <PanelSection title={t(language, "delete")}>
          {errorView}
          <PanelSectionRow>
            <div style={cardStyle}>
              {selected.premium_id
                ? language === "ru"
                  ? "Удалить только профиль и его конфигурацию? Ключ останется в разделе Premium."
                  : "Delete only the profile and its configuration? The key will stay in Premium."
                : t(language, "deleteConfirm")}
              <br />
              {truncateName(selected.display_name)}
            </div>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                void run(() => deleteConnection(selected.id), back)
              }
            >
              {t(language, "confirm")}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={back}>
              {t(language, "cancel")}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      </BackPanel>
    );
  }

  const connections = sortConnections(
    snapshot.connections,
    runtime.connection_id,
  );
  return (
    <Focusable
      style={panelStyle}
      navEntryPreferPosition={
        selectedId ? NavEntryPositionPreferences?.PREFERRED_CHILD : undefined
      }
    >
      <PanelSection>
        {errorView}
        {(runtime.cleanup_items?.length ||
          runtime.error_code === "CLEANUP_PENDING") &&
        !statusUnavailable ? (
          <>
            <PanelSectionRow>
              <div style={cardStyle}>
                {language === "ru"
                  ? "Восстановить сеть после сбоя V-Deck"
                  : "Restore networking after V-Deck failure"}
                <div>
                  {runtime.cleanup_items
                    ?.map(
                      (k) =>
                        (language === "ru"
                          ? {
                              interface: "интерфейс",
                              process: "процесс",
                              routes: "маршруты",
                              dns: "DNS",
                              firewall: "сетевой фильтр",
                              verify: "проверка очистки",
                            }
                          : ({ verify: "cleanup check", dns: "DNS" } as Record<
                              string,
                              string
                            >))[k] ?? k,
                    )
                    .join(" · ")}
                </div>
              </div>
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy}
                onClick={() => void run(() => disconnect(true))}
              >
                {t(language, "retryDisconnect")}
              </ButtonItem>
            </PanelSectionRow>
          </>
        ) : null}
        {runtime.can_reset_error &&
          !runtime.cleanup_items?.length &&
          runtime.error_code !== "CLEANUP_PENDING" &&
          !statusUnavailable && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy}
                onClick={() => void run(() => disconnect(true))}
              >
                {t(language, "resetError")}
              </ButtonItem>
            </PanelSectionRow>
          )}
        {connections.length === 0 ? (
          <PanelSectionRow>
            <div style={cardStyle}>{t(language, "noConnections")}</div>
          </PanelSectionRow>
        ) : null}

        {connections.map((connection) => (
          <ConnectionCard
            key={connection.id}
            diagnosticsRef={
              connection.id === selectedId ? returnTarget : undefined
            }
            connection={connection}
            runtime={runtime}
            killSwitch={snapshot.settings.kill_switch}
            desiredState={snapshot.settings.desired_state}
            language={language}
            busy={busy}
            statusUnavailable={statusUnavailable}
            run={run}
            onManage={(action) => {
              setPremiumFile(undefined);
              setSelectedId(connection.id);
              setName(connection.display_name);
              navigate(action);
            }}
          />
        ))}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => navigate("import")}>
            {t(language, "addVpn")}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={() => {
              setSelectedId(null);
              setPremiumFile(undefined);
              navigate("premium");
            }}
          >
            Amnezia Premium
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => navigate("settings")}>
            {t(language, "settings")}
          </ButtonItem>
        </PanelSectionRow>
        <ImportDebugLog language={language} />
      </PanelSection>
    </Focusable>
  );
}
