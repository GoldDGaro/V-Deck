import { useState, useRef, useEffect, useCallback } from "react";
import { toaster } from "@decky/api";
import { eventLabel, notification } from "./events";
import { getSnapshot } from "./api";
import { ensureSuccess, DisplayedRpcError } from "./rpc-error";
import { logImport } from "./import-log";
import type { Language } from "./i18n";
import type { RpcResponse, Snapshot } from "./types";
export type RunOperation = (
  operation: () => Promise<RpcResponse>,
  after?: () => void,
) => Promise<void>;

export function usePanelState() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [statusUnavailable, setStatusUnavailable] = useState(false);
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
      ensureSuccess(response);
      if (request > lastAppliedSnapshot.current) {
        lastAppliedSnapshot.current = request;
        const events = response.events ?? [];
        const next = notification(
          events,
          lastEvent.current,
          response.settings.notifications,
        );
        lastEvent.current = events[events.length - 1]?.id ?? "";
        if (next) {
          try {
            toaster.toast({
              title: "V-Deck",
              body: eventLabel(next, response.resolved_language),
            });
          } catch {
            /* Decky overlay unavailable */
          }
        }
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
    const poll = () => void refresh().catch(() => undefined);
    const onVisible = () => {
      if (document.visibilityState === "visible") poll();
    };
    poll();

    document.addEventListener("visibilitychange", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);

      logImport("import UI unmounted");
    };
  }, [refresh]);

  const interval = statusUnavailable
    ? 5000
    : snapshot?.runtime.state === "DISCONNECTED"
      ? 15000
      : snapshot?.runtime.state === "RECOVERING"
        ? 2000
        : 5000;
  useEffect(() => {
    const timer = window.setInterval(
      () => void refresh().catch(() => undefined),
      interval,
    );
    return () => window.clearInterval(timer);
  }, [interval, refresh]);

  const run = useCallback(
    async (operation: () => Promise<RpcResponse>, after?: () => void) => {
      if (operationInFlight.current) return;
      operationInFlight.current = true;
      setBusy(true);
      setError("");
      try {
        const response = await operation();
        await refresh().catch(() => undefined);
        ensureSuccess(response, language);
        after?.();
      } catch (reason: unknown) {
        setError(
          reason instanceof DisplayedRpcError
            ? reason.message
            : "OPERATION_RPC_FAILED",
        );
      } finally {
        operationInFlight.current = false;
        setBusy(false);
      }
    },
    [language, refresh],
  );

  return {
    snapshot,
    statusUnavailable,
    language,
    busy,
    error,
    setError,
    refresh,
    run,
  };
}
