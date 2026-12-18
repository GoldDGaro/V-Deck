import { DialogButton, PanelSectionRow, ToggleField } from "@decky/ui";
import { useState, type Ref } from "react";
import { favoriteConnection, connect, disconnect, retryRecovery } from "./api";
import { t, rpcErrorMessage, type TranslationKey, type Language } from "./i18n";
import {
  formatDuration,
  formatBytes,
  connectionStatus,
  protocolLabel,
  truncateName,
} from "./model";
import { rowStyle, cardStyle, actionStyle } from "./panel-ui";
import type { Connection, Runtime, Settings } from "./types";
import type { RunOperation } from "./use-panel-state";

function statusKey(status: string): TranslationKey {
  const values: Record<string, TranslationKey> = {
    DISCONNECTED: "disconnected",
    CONNECTING: "connecting",
    CONNECTED: "connected",
    DISCONNECTING: "disconnecting",
    RECOVERING: "recovering",
    ERROR: "error",
  };
  return values[status] ?? "disconnected";
}

export function ConnectionCard({
  connection,
  diagnosticsRef,
  runtime,
  desiredState,
  killSwitch,
  language,
  busy,
  statusUnavailable,
  onManage,
  run,
}: {
  connection: Connection;
  diagnosticsRef?: Ref<HTMLDivElement>;
  runtime: Runtime;
  killSwitch: boolean;
  desiredState: Settings["desired_state"];
  language: Language;
  busy: boolean;
  statusUnavailable: boolean;
  onManage: (action: "rename" | "delete" | "diagnostics" | "premium") => void;
  run: RunOperation;
}) {
  const [expanded, setExpanded] = useState(false);
  const ru = language === "ru";
  const status = connectionStatus(connection, runtime);
  const recovering = status === "RECOVERING";
  const exhausted =
    status === "ERROR" && runtime.error_code === "RECOVERY_EXHAUSTED";
  const causeCode = runtime.recovery_error_code;
  const causeDetail = causeCode
    ? rpcErrorMessage(language, causeCode, t(language, "error"))
    : "";
  const onThisProfile = runtime.connection_id === connection.id;
  const active = onThisProfile && status === "CONNECTED";
  const checking = active && runtime.checking_network;
  const transitional = ["CONNECTING", "DISCONNECTING"].includes(status);
  const recoveringOn =
    onThisProfile &&
    desiredState === "ON" &&
    ["RECOVERING", "ERROR"].includes(status);
  const showRecovery =
    onThisProfile && (recovering || exhausted) && !statusUnavailable;
  let statusText = t(
    language,
    statusKey(connection.import_error ? "ERROR" : status),
  );
  if (statusUnavailable) statusText = t(language, "unknownStatus");
  else if (checking) statusText = t(language, "checkingNetwork");
  else if (showRecovery && exhausted)
    statusText = t(language, "recoveryStopped");
  else if (showRecovery && runtime.recovery_attempt && runtime.recovery_limit)
    statusText = t(language, "recoveryAttempt")
      .replace("{attempt}", String(runtime.recovery_attempt))
      .replace("{limit}", String(runtime.recovery_limit));
  const live = active && !checking && !statusUnavailable;
  const age = runtime.ping_at
    ? Math.floor((Date.now() - Date.parse(runtime.ping_at)) / 1000)
    : Infinity;
  const color = statusUnavailable
    ? "#c4d0da"
    : checking || transitional || recovering
      ? "#ffce77"
      : status === "ERROR"
        ? "#ff9d9d"
        : active
          ? "#71e5bc"
          : "#b4c7d6";
  return (
    <PanelSectionRow>
      <div
        style={{
          ...cardStyle,
          borderLeft: "3px solid " + color,
          background: onThisProfile
            ? "rgba(72,149,194,.16)"
            : cardStyle.background,
        }}
      >
        <div style={{ ...rowStyle, justifyContent: "space-between" }}>
          <strong
            style={{
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
            title={connection.display_name}
          >
            {truncateName(connection.display_name)}
          </strong>
          <span style={{ flexShrink: 0 }}>
            {connection.favorite ? "★ " : ""}
            {connection.premium_country ?? ""}
          </span>
        </div>
        <div
          style={{
            ...rowStyle,
            justifyContent: "space-between",
            marginTop: 4,
          }}
        >
          <span>{protocolLabel(connection.protocol)}</span>
          <span role="status" style={{ color, textAlign: "right" }}>
            {statusText}
          </span>
        </div>
        {onThisProfile && !statusUnavailable && (
          <div style={{ fontSize: 13, lineHeight: "20px", marginTop: 6 }}>
            {live && (
              <>
                <div>
                  {t(language, "session")} ·{" "}
                  {runtime.started_at
                    ? formatDuration(
                        (Date.now() - Date.parse(runtime.started_at)) / 1000,
                      )
                    : "—"}
                </div>
                <div>
                  {t(language, "ping")} ·{" "}
                  {runtime.ping_ms != null && age >= 0 && age < 120
                    ? `${runtime.ping_ms} ${ru ? "мс" : "ms"} · ${age}${ru ? " с назад" : "s ago"}`
                    : "—"}
                </div>
                {runtime.rx_bytes != null && runtime.tx_bytes != null && (
                  <div>
                    ↓ {formatBytes(runtime.rx_bytes)}　↑{" "}
                    {formatBytes(runtime.tx_bytes)}
                  </div>
                )}
              </>
            )}
            <div>
              Kill Switch ·{" "}
              {runtime.firewall_active
                ? ru
                  ? "активен"
                  : "active"
                : killSwitch
                  ? ru
                    ? "настроен, не активен"
                    : "configured, inactive"
                  : ru
                    ? "выкл."
                    : "off"}
            </div>
          </div>
        )}
        {showRecovery && causeCode ? (
          <div style={{ overflowWrap: "anywhere" }}>
            {t(language, "lastFailure")} · {causeDetail}
          </div>
        ) : null}
        {showRecovery && exhausted ? (
          <>
            <p>{t(language, "recoveryHelp")}</p>
            <DialogButton
              style={actionStyle}
              disabled={busy}
              onClick={() => void run(() => retryRecovery(connection.id))}
            >
              {t(language, "retryRecovery")}
            </DialogButton>
          </>
        ) : null}
        {connection.import_error ? (
          <div
            style={{
              marginTop: 6,
              color: "#ff9d9d",
              overflowWrap: "anywhere",
            }}
          >
            {t(language, "migrationFailed")}. {t(language, "importAgain")}
          </div>
        ) : null}
        <ToggleField
          label={
            checking || showRecovery || statusUnavailable
              ? t(language, "vpnToggle")
              : t(language, statusKey(status))
          }
          checked={active || recoveringOn}
          disabled={busy || transitional || Boolean(connection.import_error)}
          onChange={(value) =>
            void run(() => (value ? connect(connection.id) : disconnect()))
          }
        />
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 1fr)",
            gap: 6,
            marginTop: 6,
          }}
        >
          <DialogButton
            ref={diagnosticsRef}
            preferredFocus={Boolean(diagnosticsRef)}
            style={actionStyle}
            onClick={() => onManage("diagnostics")}
          >
            {t(language, "diagnostics")}
          </DialogButton>
          {connection.premium_id && (
            <DialogButton
              style={actionStyle}
              onClick={() => onManage("premium")}
            >
              {ru ? "Подписка Premium" : "Premium subscription"}
            </DialogButton>
          )}
          <DialogButton
            style={actionStyle}
            onClick={() => setExpanded(!expanded)}
          >
            {expanded
              ? ru
                ? "Свернуть"
                : "Collapse"
              : ru
                ? "Управление"
                : "Manage"}
          </DialogButton>
          {expanded && (
            <>
              <DialogButton
                style={actionStyle}
                disabled={busy}
                onClick={() =>
                  void run(() =>
                    favoriteConnection(connection.id, !connection.favorite),
                  )
                }
              >
                {connection.favorite
                  ? ru
                    ? "Убрать из избранного"
                    : "Remove favorite"
                  : ru
                    ? "В избранное"
                    : "Add favorite"}
              </DialogButton>
              <DialogButton
                style={actionStyle}
                onClick={() => onManage("rename")}
              >
                {t(language, "rename")}
              </DialogButton>
              <DialogButton
                style={actionStyle}
                onClick={() => onManage("delete")}
              >
                {t(language, "delete")}
              </DialogButton>
            </>
          )}
        </div>
      </div>
    </PanelSectionRow>
  );
}
