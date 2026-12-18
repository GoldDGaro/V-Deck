import {
  addEventListener,
  removeEventListener,
  useQuickAccessVisible,
} from "@decky/api";
import {
  ButtonItem,
  PanelSection,
  PanelSectionRow,
  ToggleField,
} from "@decky/ui";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  cancelUpdate,
  checkUpdate,
  downloadUpdate,
  getUpdateStatus,
  prepareUpdate,
  setUpdatePrereleases,
} from "./api";
import { BackPanel } from "./back-panel";
import { hasInstaller, requestInstall } from "./decky-installer";
import { rpcErrorMessage, t, type Language } from "./i18n";
import { cardStyle, PanelAlert } from "./panel-ui";
import type { Snapshot, SnapshotResponse, UpdateResponse } from "./types";
import { storageMessage, updateText } from "./update-text";
import type { RunOperation } from "./use-panel-state";

// Older Decky API versions do not provide a QAM visibility hook.
const usePanelVisible = useQuickAccessVisible ?? (() => true);

type Release = {
  version: string;
  sha256: string;
  size: number;
  prerelease?: boolean;
};
type Progress = { sha256: string; size: number; received: number };
type State =
  | { step: "idle" | "checking" | "current" }
  | { step: "installing"; version?: string }
  | {
      step: "available" | "cancelled" | "ready" | "preparing" | "prompted";
      release: Release;
    }
  | { step: "warning"; release: Release; id: string; started: string }
  | {
      step: "downloading";
      release: Release;
      received: number;
      resumed: boolean;
    };

export function isUpdateIdle({ runtime, settings }: Snapshot) {
  return (
    runtime.state === "DISCONNECTED" &&
    settings.desired_state === "OFF" &&
    !settings.active_connection_id &&
    !runtime.connection_id &&
    !runtime.checking_network &&
    !runtime.firewall_active &&
    !runtime.ipv6_guard &&
    !runtime.interface &&
    !runtime.cleanup_items?.length &&
    runtime.error_code !== "CLEANUP_PENDING"
  );
}

function readRelease(
  response: UpdateResponse,
  previews: boolean,
): Release | undefined {
  const { version, sha256, size, prerelease } = response;
  if (
    !version ||
    !sha256 ||
    !/^[0-9a-f]{64}$/.test(sha256) ||
    !size ||
    size < 0 ||
    !Number.isSafeInteger(size) ||
    (prerelease && !previews)
  )
    return;
  return { version, sha256, size, prerelease };
}

function matches(result: UpdateResponse, release: Release) {
  return result.version === release.version && result.sha256 === release.sha256;
}

function megabytes(bytes: number, language: Language) {
  return (bytes / (1024 * 1024)).toLocaleString(language, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

function DownloadProgress({
  received,
  release,
  language,
}: {
  received: number;
  release: Release;
  language: Language;
}) {
  const percent = Math.floor((100 * received) / release.size);
  const text = updateText[language];
  return (
    <>
      <div>
        {percent === 100 ? text.verify : `${text.downloading} · ${percent}%`}
      </div>
      <progress
        aria-label={text.downloading}
        value={percent}
        max={100}
        style={{ width: "100%", accentColor: "#1a9fff" }}
      />
      <div style={{ fontSize: 12 }}>
        {megabytes(received, language)} / {megabytes(release.size, language)}{" "}
        {text.mb}
      </div>
    </>
  );
}

export function UpdatesPage({
  version,
  managed = false,
  prereleases,
  disconnected,
  connectedId,
  startedAt = "",
  language,
  notice,
  busy,
  run,
  refresh,
  onBack,
}: {
  version?: string;
  managed?: boolean;
  prereleases: boolean;
  disconnected: boolean;
  connectedId?: string;
  startedAt?: string;
  language: Language;
  notice: string;
  busy: boolean;
  run: RunOperation;
  refresh: () => Promise<SnapshotResponse>;
  onBack: () => void;
}) {
  const [state, setState] = useState<State>({ step: "idle" });
  const [error, setError] = useState("");
  const [updatedFrom, setUpdatedFrom] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const inFlight = useRef(false);
  const visible = usePanelVisible() !== false;
  const panel = useRef(0);
  const text = updateText[language];
  const installer = managed || hasInstaller();
  const release = "release" in state ? state.release : undefined;
  const downloading = state.step === "downloading";
  const installing = state.step === "installing";
  const resumed = downloading && state.resumed;
  const pending =
    busy ||
    downloading ||
    installing ||
    state.step === "checking" ||
    state.step === "preparing";

  // Closing and reopening QAM while the ZIP is verified invalidates the click.
  useLayoutEffect(
    () => () => {
      panel.current++;
    },
    [visible],
  );
  useLayoutEffect(() => {
    if (
      state.step === "warning" &&
      (!visible || state.id !== connectedId || state.started !== startedAt)
    ) {
      setState({ step: "ready", release: state.release });
    }
  }, [state, visible, connectedId, startedAt]);

  useEffect(() => {
    if (!downloading || !visible) return;
    const progress = (event: Progress) => {
      setState((prev) => {
        if (
          prev.step !== "downloading" ||
          event.sha256 !== prev.release.sha256 ||
          event.size !== prev.release.size ||
          !Number.isSafeInteger(event.received) ||
          event.received <= prev.received ||
          event.received > event.size
        )
          return prev;
        return { ...prev, received: event.received };
      });
    };
    addEventListener("update_progress", progress);
    return () => removeEventListener("update_progress", progress);
  }, [downloading, visible]);

  // Local status only. An operation started elsewhere or handed off to
  // the system service has no completion promise in this panel.
  useEffect(() => {
    if (!visible || (state.step !== "idle" && !resumed && !installing)) return;
    let stopped = false;
    let timer: number | undefined;
    let attempts = 0;
    const restore = async () => {
      const status = await getUpdateStatus().catch(() => undefined);
      if (stopped || inFlight.current) return;
      if (installing && (!status?.success || status.installing)) {
        // Decky normally reloads us first. Tolerate a temporary outage in
        // case the service restarts or rolls back before Decky is stopped.
        if (++attempts < 60) timer = window.setTimeout(restore, 2000);
        else setError(text.unknown);
        return;
      }
      if (managed && status?.success && status.installing) {
        setError("");
        setState({ step: "installing", version: status.version });
        return;
      }
      if (status?.success && status.failed_version) {
        setError((prev) => prev || `${text.failed} ${status.failed_version}.`);
      } else if (status?.success && status.updated_from) {
        setUpdatedFrom(status.updated_from);
      }
      const cached = status?.success && readRelease(status, prereleases);
      if (cached && status.downloading) {
        setState((prev) => ({
          step: "downloading",
          release: cached,
          resumed: true,
          received: Math.max(
            prev.step === "downloading" ? prev.received : 0,
            status.received ?? 0,
          ),
        }));
        if (resumed) timer = window.setTimeout(restore, 1000);
      } else if (cached) {
        setState({ step: "ready", release: cached });
      } else if (installing) {
        setState({ step: "idle" });
        void refresh().catch(() => undefined);
      } else if (resumed) {
        setState((prev) =>
          prev.step === "downloading"
            ? { step: "available", release: prev.release }
            : prev,
        );
      }
    };
    if (installing) timer = window.setTimeout(restore, 2000);
    else if (resumed) timer = window.setTimeout(restore, 1000);
    else void restore();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [
    visible,
    state.step,
    resumed,
    prereleases,
    installing,
    managed,
    text,
    refresh,
  ]);

  function message(code?: string, details?: UpdateResponse) {
    switch (code) {
      case "UPDATE_STORAGE":
        return storageMessage(language, managed, details);
      case "UPDATE_NETWORK":
        return text.network;
      case "UPDATE_SESSION_CHANGED":
        return text.changed;
      case "UPDATE_DISCONNECT_FAILED":
        return text.disconnectFailed;
      default:
        return rpcErrorMessage(language, code, t(language, "updateFailed"));
    }
  }

  async function check() {
    if (!visible || pending || inFlight.current) return;
    inFlight.current = true;
    setError("");
    setState({ step: "checking" });
    try {
      const result = await checkUpdate();
      if (!result.success) {
        setState(result.code === "UPDATE_BUSY" ? { step: "idle" } : state);
        return setError(message(result.code, result));
      }
      if (!result.version) return setState({ step: "current" });
      const next = readRelease(result, prereleases);
      if (!next) {
        setState({ step: "idle" });
        return setError(message("UPDATE_INVALID"));
      }
      const staged =
        release &&
        matches(result, release) &&
        (state.step === "ready" || state.step === "prompted");
      setState({ step: staged ? "ready" : "available", release: next });
    } catch {
      setState(state);
      setError(message());
    } finally {
      inFlight.current = false;
    }
  }

  async function download(target: Release) {
    if (!visible || pending || inFlight.current || !installer) return;
    inFlight.current = true;
    setError("");
    setState({
      step: "downloading",
      release: target,
      received: 0,
      resumed: false,
    });
    try {
      const result = await downloadUpdate(target.version, target.sha256);
      if (!result.success) {
        if (result.code === "UPDATE_CANCELLED")
          return setState({ step: "cancelled", release: target });
        setError(message(result.code, result));
        return setState(
          result.code === "UPDATE_CHANGED" || result.code === "UPDATE_BUSY"
            ? { step: "idle" }
            : { step: "available", release: target },
        );
      }
      if (!matches(result, target)) {
        setError(message("UPDATE_CHANGED"));
        return setState({ step: "idle" });
      }
      setState({ step: "ready", release: target });
    } catch {
      setError(message());
      setState({ step: "available", release: target });
    } finally {
      inFlight.current = false;
    }
  }

  async function cancel() {
    if (!downloading || cancelling) return;
    setCancelling(true);
    try {
      const result = await cancelUpdate();
      if (!result.success) setError(message(result.code));
    } catch {
      setError(message());
    } finally {
      setCancelling(false);
    }
  }

  async function install(target: Release) {
    if (
      !visible ||
      pending ||
      inFlight.current ||
      !installer ||
      !(disconnected || connectedId)
    )
      return;
    setError("");
    if (state.step === "warning") {
      if (
        state.id !== connectedId ||
        state.started !== startedAt ||
        disconnected
      )
        return;
    } else if (!disconnected && connectedId) {
      return setState({
        step: "warning",
        release: target,
        id: connectedId,
        started: startedAt,
      });
    }
    const opened = panel.current;
    inFlight.current = true;
    setState({ step: "preparing", release: target });
    const ready = { step: "ready", release: target } as const;
    const retry = (problem: string) => {
      setState(ready);
      setError(problem);
    };
    try {
      const result = await prepareUpdate(
        target.version,
        target.sha256,
        connectedId ?? "",
        connectedId ? startedAt : "",
      );
      // A managed install is already in the hands of the system service.
      // It can stop Decky and the core before another RPC can complete.
      if (
        managed &&
        result.success &&
        result.installing &&
        matches(result, target)
      ) {
        setState({ step: "installing", version: target.version });
        return;
      }
      const snapshot = await refresh().catch(() => undefined);
      if (
        managed ||
        !result.success ||
        !result.uri ||
        !matches(result, target)
      ) {
        const code = result.success ? "UPDATE_CHANGED" : result.code;
        if (
          ![
            "UPDATE_INVALID",
            "UPDATE_CHANGED",
            "UPDATE_SIGNATURE",
            "UPDATE_BUSY",
            "CORE_UNAVAILABLE",
          ].includes(code)
        ) {
          return retry(message(code, result));
        }
        setState({ step: "idle" });
        return setError(message(code));
      }
      if (opened !== panel.current || document.visibilityState === "hidden")
        return setState(ready);
      if (!snapshot?.success) return retry(t(language, "statusUnavailable"));
      if (!isUpdateIdle(snapshot)) return retry(message("UPDATE_VPN_ACTIVE"));
      try {
        await requestInstall(result.uri, target.version, target.sha256);
        // Decky acknowledges the prompt, not the user's decision.
        setState({ step: "prompted", release: target });
      } catch {
        retry(t(language, "updateInstaller"));
      }
    } catch {
      if (managed) {
        // The reply may have been lost during restart. Re-read the service
        // state before offering another action.
        setState({ step: "idle" });
        setError(text.unknown);
      } else retry(message());
    } finally {
      inFlight.current = false;
    }
  }

  if (state.step === "warning") {
    const keepVpn = () => setState({ step: "ready", release: state.release });
    return (
      <BackPanel language={language} onBack={keepVpn}>
        <PanelSection title={text.disconnect}>
          <PanelSectionRow>
            <div style={cardStyle}>
              {text.warning}{" "}
              {managed ? t(language, "updateShared") : text.direct}
            </div>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" onClick={keepVpn}>
              {t(language, "cancel")}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={pending}
              onClick={() => void install(state.release)}
            >
              {text.confirm}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      </BackPanel>
    );
  }

  const available = state.step === "available" || state.step === "cancelled";
  const installLabel = connectedId
    ? text.disconnect
    : state.step === "prompted"
      ? t(language, "updateRetry")
      : `${text.install} ${release?.version}`;
  return (
    <BackPanel language={language} onBack={onBack}>
      <PanelSection title={t(language, "updates")}>
        <PanelAlert message={notice} />
        <PanelSectionRow>
          <div style={cardStyle}>
            <strong>V-Deck {version ?? "—"}</strong>
            {updatedFrom && (
              <div>
                {text.updated} {updatedFrom}
              </div>
            )}
            <div style={{ fontSize: 12 }}>GitHub · GoldDGaro/V-Deck</div>
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label={t(language, "prereleases")}
            checked={prereleases}
            disabled={pending}
            onChange={(enabled) =>
              void run(() => setUpdatePrereleases(enabled))
            }
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={pending}
            onClick={() => void check()}
          >
            {t(
              language,
              state.step === "checking" ? "checkingUpdates" : "checkUpdates",
            )}
          </ButtonItem>
        </PanelSectionRow>
        {notice !== error && <PanelAlert message={error} />}
        {state.step === "installing" && (
          <PanelSectionRow>
            <div role="status" style={cardStyle}>
              <strong>
                {text.installing} {state.version}…
              </strong>
              <div>{t(language, "updateShared")}</div>
            </div>
          </PanelSectionRow>
        )}
        {state.step === "current" && (
          <PanelSectionRow>
            <div role="status">
              {t(language, prereleases ? "noUpdates" : "noStableUpdates")}
            </div>
          </PanelSectionRow>
        )}
        {release && (
          <>
            <PanelSectionRow>
              <div
                role="status"
                style={{ ...cardStyle, overflowWrap: "anywhere" }}
              >
                <strong>
                  {t(
                    language,
                    release.prerelease ? "updatePreview" : "updateAvailable",
                  )}{" "}
                  {release.version}
                </strong>
                {downloading ? (
                  <DownloadProgress
                    release={release}
                    received={state.received}
                    language={language}
                  />
                ) : (
                  <div>
                    {managed ? text.unified : "ZIP"} ·{" "}
                    {megabytes(release.size, language)} {text.mb}
                  </div>
                )}
                {state.step === "cancelled" && <div>{text.cancelled}</div>}
                {state.step === "preparing" && <div>{text.verify}</div>}
                {state.step === "prompted" && (
                  <div>{t(language, "updateConfirm")}</div>
                )}
                {state.step === "ready" && <div>{text.ready}</div>}
                {!available &&
                  !downloading &&
                  !disconnected &&
                  !connectedId && <div>{t(language, "updateVPN")}</div>}
                {managed && !downloading && (
                  <div>{t(language, "updateShared")}</div>
                )}
                {!managed && !installer && (
                  <div>
                    {t(language, "updateInstaller")} V-Deck-v{release.version}
                    .zip
                  </div>
                )}
              </div>
            </PanelSectionRow>
            {downloading ? (
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  disabled={cancelling}
                  onClick={() => void cancel()}
                >
                  {cancelling ? text.cancelling : text.cancel}
                </ButtonItem>
              </PanelSectionRow>
            ) : (
              installer && (
                <PanelSectionRow>
                  <ButtonItem
                    layout="below"
                    disabled={
                      pending || (!available && !disconnected && !connectedId)
                    }
                    onClick={() =>
                      void (available ? download(release) : install(release))
                    }
                  >
                    {available
                      ? `${text.download} ${release.version}`
                      : installLabel}
                  </ButtonItem>
                </PanelSectionRow>
              )
            )}
          </>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={onBack}>
            {t(language, "back")}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </BackPanel>
  );
}
