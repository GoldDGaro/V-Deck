import { ButtonItem, PanelSection, PanelSectionRow } from "@decky/ui";
import { toaster, useQuickAccessVisible } from "@decky/api";
import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { checkExternalIp, exportDiagnostics, getDiagnostics } from "./api";
import { DisplayedRpcError, ensureSuccess } from "./rpc-error";
import { t, type Language, type TranslationKey } from "./i18n";
import { formatBytes, formatDuration, truncateName } from "./model";
import { BackPanel } from "./back-panel";
import { cardStyle, PanelAlert } from "./panel-ui";
import { eventLabel } from "./events";
import type {
  ProfileEvent,
  Connection,
  Diagnostics,
  ExternalIpChecks,
} from "./types";

const usePanelVisible = useQuickAccessVisible ?? (() => true);

const details: Record<string, string> = {
  "IPv6 inspection unavailable": "Проверка IPv6 недоступна",
  "Direct IPv6 is blocked": "Прямой IPv6 заблокирован",
  "Possible IPv6 leak": "IPv6 может идти в обход VPN",
  "No recent handshake": "Давно не было обмена ключами",
  "Full tunnel": "Весь трафик",
  "Limited routing / Split tunnel": "Только выбранные сети",
  "Ping utility unavailable": "Проверка пинга недоступна",
  "ICMP unsupported": "Этот протокол не поддерживает пинг",
  "ICMP may be blocked": "Сервер может блокировать пинг",
};
export function DiagnosticsPage({
  events = [],
  codes = [],
  sessionKey,
  connection,
  language,
  notice,
  onBack,
}: {
  events?: ProfileEvent[];
  codes?: string[];
  sessionKey?: string;
  connection: Connection;
  language: Language;
  notice: string;
  onBack: () => void;
}) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const visible = usePanelVisible();
  const generation = useRef(0);
  const queuedLoad = useRef<(() => Promise<void>) | null>(null);
  const [diagnostics, setDiagnostics] = useState<Diagnostics | null>(null);
  const [ipChecks, setIpChecks] = useState<ExternalIpChecks>({
    before: null,
    after: null,
  });

  const perform = useCallback(
    async (
      operation: (current: () => boolean) => Promise<void>,
      failure: string,
    ) => {
      if (inFlight.current) return;
      inFlight.current = true;
      const started = generation.current;
      const current = () => generation.current === started;
      setBusy(true);
      setError("");
      try {
        await operation(current);
      } catch (reason) {
        if (!current()) return;
        setError(
          reason instanceof DisplayedRpcError ? reason.message : failure,
        );
      } finally {
        inFlight.current = false;
        const next = queuedLoad.current;
        queuedLoad.current = null;
        if (next) void next();
        else setBusy(false);
      }
    },
    [],
  );
  const load = useCallback(
    () =>
      perform(async (current) => {
        const response = await getDiagnostics(connection.id);
        if (!current()) return;
        ensureSuccess(response, language);
        setDiagnostics(response.diagnostics);
        if (response.diagnostics.external_ip_checks)
          setIpChecks(response.diagnostics.external_ip_checks);
      }, "DIAGNOSTICS_RPC_FAILED"),
    [connection.id, language, perform],
  );
  // If Wi-Fi or the session changes during a slow RPC, refresh once with
  // the newest session after it finishes. Never replay an IP check or export.
  useLayoutEffect(() => {
    if (!visible) return;
    setDiagnostics(null);
    setError("");
    if (inFlight.current) queuedLoad.current = load;
    else void load();
    return () => {
      generation.current += 1;
      queuedLoad.current = null;
    };
  }, [load, sessionKey, visible]);
  const measureExternalIp = () =>
    perform(async (current) => {
      const response = await checkExternalIp();
      if (!current()) return;
      ensureSuccess(response, language);
      if (!response.external_ip_checks) throw new Error("Invalid IP response");
      setIpChecks(response.external_ip_checks);
    }, "EXTERNAL_IP_RPC_FAILED");
  return (
    <BackPanel language={language} onBack={onBack}>
      <PanelSection
        title={`${t(language, "diagnostics")} · ${truncateName(connection.display_name, 28)}`}
      >
        <PanelAlert message={[notice, error].filter(Boolean).join("\n")} />
        {codes.length > 0 && (
          <PanelSectionRow>
            <div style={{ ...cardStyle, overflowWrap: "anywhere" }}>
              {t(language, "errorCode")} · {[...new Set(codes)].join(" · ")}
            </div>
          </PanelSectionRow>
        )}
        {diagnostics?.overall === "NOT_APPLICABLE" ? (
          <PanelSectionRow>
            <div style={cardStyle}>
              {language === "ru"
                ? "Для проверки подключите этот профиль."
                : "Connect this profile to run checks."}
              {diagnostics.last_ping_ms != null && (
                <p>
                  {language === "ru" ? "Прошлый замер" : "Last sample"} ·{" "}
                  {diagnostics.last_ping_ms} ms{" "}
                  {diagnostics.last_ping_at
                    ? new Date(diagnostics.last_ping_at).toLocaleString(
                        language,
                      )
                    : ""}
                </p>
              )}
            </div>
          </PanelSectionRow>
        ) : diagnostics ? (
          <>
            {Object.entries(diagnostics.checks).map(([key, value]) => (
              <PanelSectionRow key={key}>
                <div
                  style={{
                    ...cardStyle,
                    display: "flex",
                    justifyContent: "space-between",
                    gap: 8,
                  }}
                >
                  <span>{t(language, key as TranslationKey)}</span>
                  <span style={{ textAlign: "right" }}>
                    {value.status === "OK"
                      ? "✓"
                      : value.status === "ERROR"
                        ? "✕"
                        : value.status === "WARNING"
                          ? "⚠"
                          : "—"}
                    {value.detail
                      ? " " +
                        (language === "ru"
                          ? (details[value.detail] ?? value.detail)
                          : value.detail)
                      : ""}
                  </span>
                </div>
              </PanelSectionRow>
            ))}
            <PanelSectionRow>
              <div style={cardStyle}>
                {t(language, "ping")}:{" "}
                {diagnostics.ping_ms === null
                  ? "—"
                  : `${diagnostics.ping_ms} ms`}
              </div>
            </PanelSectionRow>
            <PanelSectionRow>
              <div style={cardStyle}>
                {t(language, "session")}:{" "}
                {formatDuration(diagnostics.session_seconds)}
              </div>
            </PanelSectionRow>
            <PanelSectionRow>
              <div style={cardStyle}>
                {t(language, "received")}: {formatBytes(diagnostics.rx_bytes)} ·{" "}
                {t(language, "sent")}: {formatBytes(diagnostics.tx_bytes)}
              </div>
            </PanelSectionRow>
          </>
        ) : busy ? (
          <PanelSectionRow>
            <div style={cardStyle}>{t(language, "loading")}</div>
          </PanelSectionRow>
        ) : null}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() => void load()}
          >
            {t(language, "refresh")}
          </ButtonItem>
        </PanelSectionRow>

        {!!events.length && (
          <PanelSectionRow>
            <div style={cardStyle}>
              <strong>
                {language === "ru" ? "История профиля" : "Profile history"}
              </strong>
              {events
                .slice(-10)
                .reverse()
                .map((e) => (
                  <div
                    key={e.id}
                    style={{
                      fontSize: 13,
                      marginTop: 6,
                      overflowWrap: "anywhere",
                    }}
                  >
                    <small>{new Date(e.at).toLocaleString(language)}</small>
                    <div>
                      {eventLabel(e.kind, language)}{" "}
                      {e.code ? " · " + e.code : ""}
                    </div>
                  </div>
                ))}
            </div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <div style={{ ...cardStyle, overflowWrap: "anywhere" }}>
            <strong>{t(language, "deviceExternalIp")}</strong>
            <p style={{ fontSize: 12 }}>{t(language, "ipPrivacy")}</p>
            {(["before", "after"] as const).map((slot) => {
              const sample = ipChecks[slot];
              return (
                <div key={slot} style={{ marginBottom: 10 }}>
                  <div>
                    {t(language, slot === "before" ? "ipBefore" : "ipAfter")}
                  </div>
                  <strong>{sample?.ip ?? "—"}</strong>
                  {sample ? (
                    <div style={{ fontSize: 12 }}>
                      {sample.connection_name ? (
                        <div>{sample.connection_name}</div>
                      ) : null}
                      <div>
                        {new Date(sample.checked_at).toLocaleString(language)}
                      </div>
                      <div>{sample.provider}</div>
                    </div>
                  ) : null}
                </div>
              );
            })}
            {ipChecks.before && ipChecks.after ? (
              <div>
                {t(
                  language,
                  ipChecks.before.ip === ipChecks.after.ip
                    ? "ipUnchanged"
                    : "ipChanged",
                )}
              </div>
            ) : null}
            <p style={{ fontSize: 12 }}>{t(language, "ipRoutingNote")}</p>
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() => void measureExternalIp()}
          >
            <span
              style={{
                display: "block",
                whiteSpace: "normal",
                overflowWrap: "anywhere",
              }}
            >
              {t(language, "checkExternalIp")}
            </span>
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() =>
              void perform(async (current) => {
                const result = await exportDiagnostics(connection.id, "");
                if (!current()) return;
                ensureSuccess(result, language);
                setPath(result.path ?? "");
                toaster.toast({
                  title: "V-Deck",
                  body: t(language, "reportSaved"),
                });
              }, "EXPORT_RPC_FAILED")
            }
          >
            {t(language, "exportReport")}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          {path && <div style={{ overflowWrap: "anywhere" }}>{path}</div>}
          <ButtonItem layout="below" onClick={onBack}>
            {t(language, "back")}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </BackPanel>
  );
}
