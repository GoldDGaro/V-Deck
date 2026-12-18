import { useState, useRef, useEffect, useCallback } from "react";
import {
  addEventListener,
  removeEventListener,
  useQuickAccessVisible,
} from "@decky/api";
import { notifyOnce } from "./vpn-events";
import { nextNotification } from "./events";
import { getSnapshot } from "./api";
import { ensureSuccess } from "./rpc-error";
import { logImport } from "./import-log";
import type { Language } from "./i18n";
import type { RpcResponse, Snapshot } from "./types";
export type RunOperation = (
  operation: () => Promise<RpcResponse>,
  after?: () => void,
) => Promise<void>;

const usePanelVisible = useQuickAccessVisible ?? (() => true);

export function usePanelState() {
  const visible = usePanelVisible() !== false;
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [statusUnavailable, setStatusUnavailable] = useState(false);
  const [coreError, setCoreError] = useState("");
  const lastEvent = useRef<string | null>(null);
  const snapshotRequest = useRef(0);
  const lastAppliedSnapshot = useRef(0);
  const [busy, setBusy] = useState(false);
  const operationInFlight = useRef(false);
  const [error, setError] = useState("");
  const language: Language = snapshot?.resolved_language ?? "en";

  const refresh = useCallback(async () => {
    const request = ++snapshotRequest.current;
    try {
      const response = await getSnapshot();
      if (request > lastAppliedSnapshot.current) {
        setCoreError(
          !response.success && response.code?.startsWith("CORE_")
            ? response.code
            : "",
        );
      }
      ensureSuccess(response);
      if (request > lastAppliedSnapshot.current) {
        lastAppliedSnapshot.current = request;
        const events = response.events ?? [];
        const next = nextNotification(
          events,
          lastEvent.current,
          response.settings.notifications,
        );
        lastEvent.current = events[events.length - 1]?.id ?? "";
        if (next) notifyOnce(next.id, next.kind, response.resolved_language);
        setSnapshot(response);
        setStatusUnavailable(false);
      }
      return response;
    } catch (reason) {
      if (request > lastAppliedSnapshot.current) {
        lastAppliedSnapshot.current = request;
        setStatusUnavailable(true);
      }
      throw reason;
    }
  }, []);

  useEffect(() => {
    logImport("import UI mounted");
    return () => {
      logImport("import UI unmounted");
    };
  }, []);

  useEffect(() => {
    if (!visible) return;
    const poll = () => void refresh().catch(() => undefined);
    const onVisible = () => {
      if (document.visibilityState === "visible") poll();
    };
    // Coalesce event bursts while keeping one live refresh on reopening.
    let queued: number | undefined;
    const onChange = () => {
      if (queued !== undefined) return;
      queued = window.setTimeout(() => {
        queued = undefined;
        onVisible();
      }, 100);
    };
    poll();
    document.addEventListener("visibilitychange", onVisible);
    addEventListener("vpn_event", onChange);
    addEventListener("state_changed", onChange);
    return () => {
      window.clearTimeout(queued);
      document.removeEventListener("visibilitychange", onVisible);
      removeEventListener("vpn_event", onChange);
      removeEventListener("state_changed", onChange);
    };
  }, [refresh, visible]);

  const interval = statusUnavailable
    ? 5000
    : snapshot?.runtime.state === "DISCONNECTED"
      ? 15000
      : snapshot?.runtime.state === "RECOVERING"
        ? 2000
        : 5000;
  useEffect(() => {
    if (!visible) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "hidden")
        void refresh().catch(() => undefined);
    }, interval);
    return () => window.clearInterval(timer);
  }, [interval, refresh, visible]);

  const run = useCallback(
    async (operation: () => Promise<RpcResponse>, after?: () => void) => {
      if (operationInFlight.current) return;
      operationInFlight.current = true;
      setBusy(true);
      setError("");
      try {
        const response = await operation();
        await refresh().catch(() => undefined);
        if (!response.success) {
          setError(response.code || "OPERATION_RPC_FAILED");
          return;
        }
        after?.();
      } catch {
        setError("OPERATION_RPC_FAILED");
      } finally {
        operationInFlight.current = false;
        setBusy(false);
      }
    },
    [refresh],
  );

  return {
    snapshot,
    statusUnavailable,
    coreError,
    language,
    busy,
    error,
    setError,
    refresh,
    run,
  };
}
