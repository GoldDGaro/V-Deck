// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { listenForNotifications, type VpnEvent } from "./vpn-events";
import { usePanelState } from "./use-panel-state";

const host = vi.hoisted(() => ({
  visible: false,
  toast: vi.fn(),
  listeners: new Set<(event: VpnEvent) => void>(),
  snapshot: vi.fn(),
}));
vi.mock("./api", () => ({ getSnapshot: host.snapshot }));
vi.mock("./import-log", () => ({ logImport: vi.fn() }));
vi.mock("@decky/api", () => ({
  toaster: { toast: host.toast },
  useQuickAccessVisible: () => host.visible,
  addEventListener: (_: string, listener: (event: VpnEvent) => void) =>
    host.listeners.add(listener),
  removeEventListener: (_: string, listener: (event: VpnEvent) => void) =>
    host.listeners.delete(listener),
}));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  host.listeners.clear();
  host.visible = false;
  vi.clearAllMocks();
});

const alarm: VpnEvent = {
  id: "ended",
  kind: "exhausted",
  language: "ru",
  notifications: "errors",
};
function emit(event: VpnEvent) {
  for (const receive of host.listeners) receive(event);
}
it.each(["CONNECTED", "DISCONNECTED", "RECOVERING"])(
  "does not poll hidden QAM in %s, then refreshes on opening",
  async (state) => {
    vi.useFakeTimers();
    host.snapshot.mockResolvedValue({
      success: true,
      events: [],
      settings: { notifications: "errors" },
      resolved_language: "ru",
      runtime: { state },
    });
    const { rerender } = renderHook(usePanelState);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60000);
    });
    expect(host.snapshot).not.toHaveBeenCalled();
    host.visible = true;
    await act(async () => rerender());
    expect(host.snapshot).toHaveBeenCalledTimes(1);
    emit(alarm);
    emit(alarm);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(105);
    });
    expect(host.snapshot).toHaveBeenCalledTimes(2);
    host.visible = false;
    rerender();
    emit(alarm);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60000);
    });
    expect(host.snapshot).toHaveBeenCalledTimes(2);
    expect(host.listeners.size).toBe(0);
  },
);
it("delivers one selected alert without a mounted UI and unregisters on dismount", () => {
  const off = listenForNotifications();
  emit({ ...alarm, notifications: "off" });
  emit({ ...alarm, kind: "retry" });
  expect(host.toast).not.toHaveBeenCalled();
  emit(alarm);
  emit(alarm);
  expect(host.toast).toHaveBeenCalledExactlyOnceWith({
    title: "V-Deck",
    body: expect.stringContaining("Wi-Fi"),
  });
  expect(host.snapshot).not.toHaveBeenCalled();
  off();
  expect(host.listeners.size).toBe(0);
});
