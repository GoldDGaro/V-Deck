// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DefinePluginFn, Plugin } from "@decky/api";
import type {
  ButtonItemProps,
  TextFieldProps,
  FocusableProps,
  DropdownItemProps,
} from "@decky/ui";
import type { Connection, ImportValidation, SnapshotResponse } from "./types";

const mocks = vi.hoisted(() => ({
  getSnapshot: vi.fn(),
  validateImport: vi.fn(),
  importConnection: vi.fn(),
  logImportEvent: vi.fn(),
  openFilePicker: vi.fn(),
  toast: vi.fn(),
  callable: vi.fn(),
  connect: vi.fn(),
  disconnect: vi.fn(),
  retryRecovery: vi.fn(),
  deleteConnection: vi.fn(),
  getDiagnostics: vi.fn(),
  checkExternalIp: vi.fn(),
  updateSettings: vi.fn(),
  premiumSubscriptions: vi.fn(),
  premiumDevices: vi.fn(),
  premiumRevokeDevice: vi.fn(),
  getUpdateStatus: vi.fn(),
  useQuickAccessVisible: vi.fn(),
  addEventListener: vi.fn(),
  removeEventListener: vi.fn(),
}));

vi.mock("@decky/api", () => ({
  useQuickAccessVisible: mocks.useQuickAccessVisible,
  addEventListener: mocks.addEventListener,
  removeEventListener: mocks.removeEventListener,
  FileSelectionType: { FILE: 0, FOLDER: 1 },
  definePlugin: (factory: DefinePluginFn) => factory,
  openFilePicker: mocks.openFilePicker,
  toaster: { toast: mocks.toast },
  callable: (method: string) => {
    mocks.callable(method);
    const routes: Record<string, unknown> = {
      get_snapshot: mocks.getSnapshot,
      validate_import: mocks.validateImport,
      import_connection: mocks.importConnection,
      log_import_event: mocks.logImportEvent,
      connect: mocks.connect,
      disconnect: mocks.disconnect,
      retry_recovery: mocks.retryRecovery,
      delete_connection: mocks.deleteConnection,
      get_diagnostics: mocks.getDiagnostics,
      check_external_ip: mocks.checkExternalIp,
      update_settings: mocks.updateSettings,
      get_update_status: mocks.getUpdateStatus,
      premium_subscriptions: mocks.premiumSubscriptions,
      premium_devices: mocks.premiumDevices,
      premium_revoke_device: mocks.premiumRevokeDevice,
    };
    return routes[method] ?? vi.fn();
  },
}));

// Decky resolves these controls from proprietary Steam webpack modules. Use
// their public DOM/event contract; this does not simulate Steam's focus router.
vi.mock("@decky/ui", () => ({
  ButtonItem: ({ children, disabled, onClick }: ButtonItemProps) => (
    <button
      disabled={disabled}
      onClick={(event) => onClick?.(event.nativeEvent)}
    >
      {children}
    </button>
  ),
  DialogButton: ({
    preferredFocus,
    ...props
  }: ComponentProps<"button"> & { preferredFocus?: boolean }) => (
    <button data-preferred={preferredFocus} {...props} />
  ),
  NavEntryPositionPreferences: { PREFERRED_CHILD: 4 },
  Focusable: ({ children, onCancelButton }: FocusableProps) => (
    <div
      onKeyDown={(event) => {
        if (event.key === "Escape")
          onCancelButton?.(
            new CustomEvent("cancel", {
              detail: { button: 2, is_repeat: event.repeat, source: 1 },
            }),
          );
      }}
    >
      {children}
    </div>
  ),
  DropdownItem: ({
    label,
    rgOptions,
    selectedOption,
    onChange,
    disabled,
  }: DropdownItemProps) => (
    <label>
      {label}
      <select
        disabled={disabled}
        value={selectedOption}
        onChange={(event) => {
          const option = rgOptions.find(
            (item) => item.data === event.target.value,
          );
          if (option && !option.options) onChange?.(option);
        }}
      >
        {rgOptions.map(({ data, label }) => (
          <option key={data} value={data}>
            {label}
          </option>
        ))}
      </select>
    </label>
  ),
  TextField: ({ label, value, onChange, bIsPassword }: TextFieldProps) => (
    <label>
      {label}
      <input
        value={value}
        onChange={onChange}
        type={bIsPassword ? "password" : "text"}
      />
    </label>
  ),
  ToggleField: ({
    label,
    checked,
    disabled,
    onChange,
  }: {
    label: ReactNode;
    checked: boolean;
    disabled?: boolean;
    onChange: (value: boolean) => void;
  }) => (
    <label>
      {label}
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
    </label>
  ),
  PanelSection: ({
    title,
    children,
  }: {
    title?: string;
    children?: ReactNode;
  }) => <section aria-label={title}>{children}</section>,
  PanelSectionRow: ({ children }: { children?: ReactNode }) => (
    <div>{children}</div>
  ),
  staticClasses: {},
}));

import createPlugin from "./index";
import * as importFlow from "./import-flow";
import { getImportLog } from "./import-log";

const connection: Connection = {
  id: "imported-id",
  display_name: "Example VPN",
  protocol: "amneziawg",
  created_at: "2026-09-02T00:00:00Z",
  updated_at: "2026-09-02T00:00:00Z",
  last_used_at: null,
  last_ping_ms: null,
  source_format: ".vpn",
  requires_username_password: false,
  requires_key_passphrase: false,
  migration_source: null,
  import_error: null,
};
const emptySnapshot: SnapshotResponse = {
  success: true,
  code: "OK",
  connections: [],
  resolved_language: "en",
  backend_versions: {},
  settings: {
    desired_state: "OFF",
    active_connection_id: null,
    last_active_connection_id: null,
    auto_connect: false,
    kill_switch: false,
    kill_switch_warning_seen: false,
    language: "en",
  },
  runtime: {
    state: "DISCONNECTED",
    connection_id: null,
    interface: null,
    started_at: null,
    error_code: null,
    error_message: null,
    recovery_attempt: 0,
  },
};
const validation: ImportValidation = {
  success: true,
  code: "OK",
  path: "/home/deck/Downloads/example.vpn",
  display_name: "Example VPN",
  requires_username_password: false,
  requires_key_passphrase: false,
};

function DeckyHost({ plugin, visible }: { plugin: Plugin; visible: boolean }) {
  // Official decky-loader/frontend/src/components/PluginView.tsx visibility gate.
  return <div>{(visible || plugin.alwaysRender) && plugin.content}</div>;
}

async function selectProtocol() {
  fireEvent.click(await screen.findByRole("button", { name: "Add VPN" }));
  fireEvent.click(screen.getByRole("button", { name: "AmneziaWG" }));
}

async function clickImportAndExpectConnection() {
  const button = await screen.findByRole("button", {
    name: "Import",
  });
  expect((button as HTMLButtonElement).disabled).toBe(false);
  expect(
    (screen.getByLabelText("Connection name") as HTMLInputElement).value,
  ).toBe("Example VPN");
  const snapshotsBeforeClick = mocks.getSnapshot.mock.calls.length;
  fireEvent.click(button);
  await screen.findByText("Example VPN", { selector: "strong" });
  expect(mocks.importConnection).toHaveBeenCalledExactlyOnceWith(
    "amneziawg",
    validation.path,
    "Example VPN",
    "",
    "",
    "",
  );
  expect(mocks.getSnapshot.mock.calls.length).toBeGreaterThan(
    snapshotsBeforeClick,
  );
  expect(screen.getByRole("button", { name: "Add VPN" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Import" })).toBeNull();
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.useQuickAccessVisible.mockReturnValue(true);
  mocks.getUpdateStatus.mockResolvedValue({ success: true, code: "OK" });
  mocks.premiumSubscriptions.mockResolvedValue({
    success: true,
    code: "OK",
    subscriptions: [],
  });
  mocks.updateSettings.mockResolvedValue({ success: true, code: "OK" });
  mocks.addEventListener.mockImplementation((_name, callback) => callback);
  mocks.getDiagnostics.mockReset().mockResolvedValue({
    success: true,
    code: "OK",
    diagnostics: { overall: "NOT_APPLICABLE", checks: {} },
  });
  mocks.checkExternalIp.mockReset();
  mocks.getSnapshot.mockReset().mockResolvedValue(emptySnapshot);
  mocks.validateImport.mockReset().mockResolvedValue(validation);
  mocks.openFilePicker
    .mockReset()
    .mockResolvedValue({ path: validation.path, realpath: validation.path });
  mocks.importConnection.mockReset().mockImplementation(async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    return { success: true, code: "OK", connection };
  });
  mocks.logImportEvent
    .mockReset()
    .mockResolvedValue({ success: true, code: "OK" });
  mocks.toast.mockReset();
  vi.spyOn(console, "info").mockImplementation(() => undefined);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("rendered Decky import flow", () => {
  it("imports Xray JSON through the rendered picker and returns to the main list", async () => {
    const path = "/home/deck/Downloads/reality.json";
    const reality = {
      ...connection,
      protocol: "xray" as const,
      display_name: "Reality",
    };
    mocks.validateImport.mockResolvedValue({
      ...validation,
      path,
      protocol: "xray",
      suggested_name: "Reality",
    });
    mocks.openFilePicker.mockResolvedValue({ path, realpath: path });
    mocks.importConnection.mockImplementation(async () => {
      mocks.getSnapshot.mockResolvedValue({
        ...emptySnapshot,
        connections: [reality],
      });
      return { success: true, code: "OK", connection: reality };
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Add VPN" }));
    fireEvent.click(screen.getByRole("button", { name: "Xray Reality" }));
    fireEvent.click(await screen.findByRole("button", { name: "Import" }));
    await screen.findByText("Reality", { selector: "strong" });
    expect(mocks.validateImport).toHaveBeenCalledWith("xray", path, path);
    expect(mocks.importConnection).toHaveBeenCalledTimes(1);
    expect(mocks.importConnection.mock.calls[0]?.[0]).toBe("xray");
    expect(mocks.openFilePicker.mock.calls[0]?.[5]).toEqual([
      "json",
      "txt",
      "conf",
      "vless",
    ]);
    expect(screen.getByRole("button", { name: "Add VPN" })).toBeTruthy();
  });

  it("keeps the connection advice when its following snapshot also fails", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    mocks.connect.mockImplementation(async () => {
      mocks.getSnapshot.mockRejectedValue(new Error("snapshot-secret"));
      return { success: false, code: "DNS_APPLY_FAILED" };
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("checkbox"));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Could not configure DNS for the VPN",
    );
    expect(document.body.textContent).not.toContain("DNS_APPLY_FAILED");
    expect(document.body.textContent).not.toContain("snapshot-secret");
    expect((screen.getByRole("checkbox") as HTMLInputElement).disabled).toBe(
      false,
    );
  });

  it("unblocks diagnostics Refresh after transport rejection without leaking exception text", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    mocks.getDiagnostics.mockRejectedValue(
      new Error("PrivateKey=diagnostic-secret"),
    );
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Diagnostics" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "DIAGNOSTICS_RPC_FAILED",
    );
    expect(document.body.textContent).not.toContain("diagnostic-secret");
    expect(
      (screen.getByRole("button", { name: "Refresh" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(mocks.getDiagnostics).toHaveBeenCalledTimes(2));
  });

  it("invalidates live metrics on wake and emits only one recovery notification", async () => {
    const first = {
      ...emptySnapshot,
      settings: { ...emptySnapshot.settings, notifications: "all" },
      connections: [{ ...connection, last_ping_ms: 42 }],
      runtime: {
        ...emptySnapshot.runtime,
        state: "CONNECTED",
        connection_id: connection.id,
        ping_ms: 18,
        ping_at: new Date().toISOString(),
        rx_bytes: 2048,
        tx_bytes: 4096,
      },
      events: [],
    };
    const event = {
      id: "new",
      kind: "recovered",
      connection_id: connection.id,
      at: new Date().toISOString(),
      code: null,
    };
    mocks.getSnapshot
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce({
        ...first,
        runtime: { ...first.runtime, checking_network: true },
      })
      .mockResolvedValue({ ...first, events: [event] });
    vi.useFakeTimers();
    try {
      await act(async () => {
        render(<DeckyHost plugin={createPlugin()} visible />);
      });
      expect(document.body.textContent).toContain("18 ms");
      expect(document.body.textContent).not.toContain("42 ms");
      expect(document.body.textContent).toContain("2.0 KB");
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });
      expect(document.body.textContent).not.toContain("18 ms");
      expect(document.body.textContent).not.toContain("2.0 KB");
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10000);
      });
      expect(mocks.toast).toHaveBeenCalledExactlyOnceWith({
        title: "V-Deck",
        body: "VPN restored",
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it("clears a transient status warning and ignores a late snapshot from before recovery", async () => {
    const connected = {
      ...emptySnapshot,
      connections: [connection],
      runtime: {
        ...emptySnapshot.runtime,
        state: "CONNECTED",
        connection_id: connection.id,
      },
    };
    let rejectOld!: (reason: Error) => void;
    mocks.getSnapshot
      .mockResolvedValueOnce({
        ...connected,
        runtime: { ...connected.runtime, checking_network: true },
      })
      .mockRejectedValueOnce(new Error("private transport details"))
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            rejectOld = reject;
          }),
      )
      .mockResolvedValue(connected);
    vi.useFakeTimers();
    try {
      await act(async () => {
        render(<DeckyHost plugin={createPlugin()} visible />);
      });
      expect(screen.getByRole("status").textContent).toContain("Checking VPN");
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });
      expect(screen.getByRole("alert").textContent).toContain(
        "VPN status unavailable",
      );
      expect(screen.getByRole("status").textContent).toBe("Status unknown");
      expect(document.body.textContent).not.toContain(
        "private transport details",
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10000);
      });
      await act(async () => {
        rejectOld(new Error("late failure"));
      });
      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.getByRole("status").textContent).toBe("Connected");
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows recovery progress, explains exhaustion and retries only the affected profile", async () => {
    const snapshot = {
      ...emptySnapshot,
      connections: [
        connection,
        { ...connection, id: "other", display_name: "Other" },
      ],
      settings: { ...emptySnapshot.settings, desired_state: "ON" },
      resolved_language: "ru",
      runtime: {
        ...emptySnapshot.runtime,
        state: "RECOVERING",
        connection_id: connection.id,
        recovery_attempt: 2,
        recovery_limit: 5,
        recovery_error_code: "DNS_PROBE_FAILED",
      },
    };
    mocks.getSnapshot.mockResolvedValue(snapshot);
    render(<DeckyHost plugin={createPlugin()} visible />);
    const recovering = await screen.findByText(
      "Восстанавливаем VPN · попытка 2 из 5",
    );
    const inactive = screen.getByText("Отключено", {
      selector: '[role="status"]',
    });
    expect(recovering.style.color).toBe("rgb(255, 206, 119)");
    expect(inactive.style.color).toBe("rgb(180, 199, 214)");
    expect(
      inactive.closest<HTMLElement>("[style*='border-left']")?.style
        .borderLeftColor,
    ).toBe(inactive.style.color);
    expect(screen.getAllByText(/DNS не ответил через VPN/)).toHaveLength(1);
    expect(
      screen.queryByRole("button", { name: "Повторить подключение" }),
    ).toBeNull();
    mocks.getSnapshot.mockResolvedValue({
      ...snapshot,
      runtime: {
        ...snapshot.runtime,
        state: "ERROR",
        error_code: "RECOVERY_EXHAUSTED",
        recovery_attempt: 5,
      },
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(screen.getByText("Не удалось восстановить VPN")).toBeTruthy();
    expect(screen.queryByText(/DNS_PROBE_FAILED/)).toBeNull();
    expect(screen.getByText(/Проверьте Wi-Fi/)).toBeTruthy();
    mocks.retryRecovery.mockImplementation(async () => {
      mocks.getSnapshot.mockResolvedValue({
        ...snapshot,
        runtime: {
          ...snapshot.runtime,
          state: "CONNECTED",
          recovery_attempt: 0,
          recovery_error_code: null,
        },
      });
      return { success: true, code: "OK" };
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Повторить подключение" }),
    );
    await waitFor(() =>
      expect(screen.queryByText(/DNS не ответил через VPN/)).toBeNull(),
    );
    expect(mocks.retryRecovery).toHaveBeenCalledExactlyOnceWith(connection.id);
    expect(mocks.disconnect).not.toHaveBeenCalled();
    expect(mocks.connect).not.toHaveBeenCalled();
  });

  it("allows manual OFF after recovery exhaustion while kill switch remains requested", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
      settings: {
        ...emptySnapshot.settings,
        desired_state: "ON",
        kill_switch: true,
      },
      runtime: {
        ...emptySnapshot.runtime,
        state: "ERROR",
        connection_id: connection.id,
        error_code: "RECOVERY_EXHAUSTED",
      },
    });
    mocks.disconnect.mockImplementation(async () => {
      mocks.getSnapshot.mockResolvedValue({
        ...emptySnapshot,
        connections: [connection],
      });
      return { success: true, code: "OK" };
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    const toggle = (await screen.findByRole("checkbox")) as HTMLInputElement;
    expect(toggle.checked).toBe(true);
    expect(toggle.disabled).toBe(false);
    fireEvent.click(toggle);
    await waitFor(() => expect(mocks.disconnect).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(
        false,
      ),
    );
    expect(mocks.connect).not.toHaveBeenCalled();
  });
  it("explains failed VPN setup and keeps the DNS code in diagnostics", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    mocks.connect.mockImplementation(async () => {
      mocks.getSnapshot.mockResolvedValue({
        ...emptySnapshot,
        connections: [connection],
        runtime: {
          ...emptySnapshot.runtime,
          state: "ERROR",
          connection_id: connection.id,
          error_code: "DNS_APPLY_FAILED",
          can_reset_error: true,
        },
      });
      return {
        success: false,
        code: "DNS_APPLY_FAILED",
        message: "VPN DNS failed",
      };
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("checkbox"));
    await screen.findByText(/Could not configure DNS for the VPN/);
    expect(screen.queryByText(/DNS_APPLY_FAILED/)).toBeNull();
    expect(
      screen.getByText("Example VPN", { selector: "strong" }),
    ).toBeTruthy();
    expect((screen.getByRole("checkbox") as HTMLInputElement).disabled).toBe(
      false,
    );
    expect(mocks.connect).toHaveBeenCalledExactlyOnceWith(connection.id);
    expect(mocks.deleteConnection).not.toHaveBeenCalled();
    expect(mocks.getSnapshot.mock.calls.length).toBeGreaterThan(1);
    fireEvent.click(screen.getByRole("button", { name: "Diagnostics" }));
    await screen.findByText(/DNS_APPLY_FAILED/);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    mocks.disconnect.mockResolvedValueOnce({ success: true, code: "OK" });
    fireEvent.click(screen.getByRole("button", { name: "Clear error" }));
    await waitFor(() =>
      expect(mocks.disconnect).toHaveBeenCalledExactlyOnceWith(true),
    );
  });
  it("validates, renders the form, imports once and shows the fresh profile on main", async () => {
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    await clickImportAndExpectConnection();
    expect(mocks.openFilePicker).toHaveBeenCalledExactlyOnceWith(
      0,
      "/home/deck/Downloads",
      true,
      true,
      undefined,
      ["conf", "vpn"],
      false,
      false,
    );
    expect(mocks.validateImport).toHaveBeenCalledExactlyOnceWith(
      "amneziawg",
      validation.path,
      validation.path,
    );
    const events = mocks.logImportEvent.mock.calls.map(([event]) => event);
    const expected = [
      "import button pressed",
      "importSelected entered",
      "RPC import_connection starting",
      "RPC import_connection returned success",
      "refresh after import started",
      "fresh snapshot",
      "import completed",
    ];
    expect(events.filter((event) => expected.includes(event))).toEqual(
      expected,
    );
    expect(mocks.logImportEvent).toHaveBeenCalledWith(
      "importSelected entered",
      expect.objectContaining({
        protocol: "amneziawg",
        filePathPresent: true,
        namePresent: true,
        busy: false,
        rpcStarted: false,
      }),
    );
  });

  it("preserves the already validated form across QAM close/reopen", async () => {
    const plugin = createPlugin();
    const host = render(<DeckyHost plugin={plugin} visible />);
    await selectProtocol();
    await screen.findByRole("button", { name: "Import" });
    host.rerender(<DeckyHost plugin={plugin} visible={false} />);
    host.rerender(<DeckyHost plugin={plugin} visible />);
    await clickImportAndExpectConnection();
  });

  it("imports WireGuard with the latest edited name and validated canonical path", async () => {
    const path = "/home/deck/Downloads/wg.conf";
    mocks.openFilePicker.mockResolvedValue({
      path,
      realpath: "/actual/wg.conf",
    });
    mocks.validateImport.mockResolvedValue({
      ...validation,
      path: "/actual/wg.conf",
      display_name: "WG",
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Add VPN" }));
    fireEvent.click(screen.getByRole("button", { name: "WireGuard" }));
    await screen.findByRole("button", { name: "Import" });
    fireEvent.change(screen.getByLabelText("Connection name"), {
      target: { value: "Edited WG" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Import" }));
    await screen.findByRole("button", { name: "Add VPN" });
    expect(mocks.validateImport).toHaveBeenCalledExactlyOnceWith(
      "wireguard",
      path,
      "/actual/wg.conf",
    );
    expect(mocks.importConnection).toHaveBeenCalledExactlyOnceWith(
      "wireguard",
      "/actual/wg.conf",
      "Edited WG",
      "",
      "",
      "",
    );
  });

  it("keeps the pending picker/form when Decky hides QAM, then imports on click", async () => {
    const plugin = createPlugin();
    const host = render(<DeckyHost plugin={plugin} visible />);
    let finishPicker!: (result: { path: string; realpath: string }) => void;
    mocks.openFilePicker.mockImplementation(
      () =>
        new Promise((resolve) => {
          finishPicker = resolve;
        }),
    );
    await selectProtocol();
    host.rerender(<DeckyHost plugin={plugin} visible={false} />);
    await act(async () => {
      finishPicker({ path: validation.path, realpath: validation.path });
    });
    await waitFor(() => expect(mocks.validateImport).toHaveBeenCalledOnce());
    host.rerender(<DeckyHost plugin={plugin} visible />);
    await clickImportAndExpectConnection();
  });

  it("disables Import for an empty or whitespace-only name", async () => {
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    await screen.findByRole("button", { name: "Import" });
    for (const value of ["", "   "]) {
      fireEvent.change(screen.getByLabelText("Connection name"), {
        target: { value },
      });
      const button = screen.getByRole("button", {
        name: "Import",
      });
      expect((button as HTMLButtonElement).disabled).toBe(true);
      fireEvent.click(button);
    }
    expect(mocks.importConnection).not.toHaveBeenCalled();
  });

  it("shows an import RPC error code and keeps the form retryable", async () => {
    mocks.importConnection.mockResolvedValue({
      success: false,
      code: "CONFIG_FILE_NOT_ACCESSIBLE",
      message: "PrivateKey=secret-config-content",
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    fireEvent.click(await screen.findByRole("button", { name: "Import" }));
    expect(await screen.findByText(/CONFIG_FILE_NOT_ACCESSIBLE/)).toBeTruthy();
    expect(
      (
        screen.getByRole("button", {
          name: "Import",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
    expect(mocks.importConnection).toHaveBeenCalledOnce();
    expect(document.body.textContent).not.toContain("secret-config-content");
  });

  it("reports pre-RPC exceptions as IMPORT_FRONTEND_FAILED with rpcStarted=false", async () => {
    vi.spyOn(importFlow, "prepareImport").mockImplementationOnce(() => {
      throw new TypeError("secret-config-content");
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    fireEvent.click(await screen.findByRole("button", { name: "Import" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "IMPORT_FRONTEND_FAILED",
    );
    expect(mocks.importConnection).not.toHaveBeenCalled();
    expect(mocks.logImportEvent).toHaveBeenCalledWith(
      "import failed",
      expect.objectContaining({
        code: "IMPORT_FRONTEND_FAILED",
        stage: "preflight",
        rpcStarted: false,
        errorKind: "TypeError",
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Import debug log" }));
    expect(
      screen.getByText(/import button pressed/, { selector: "pre" })
        .textContent,
    ).toContain("importSelected entered");
    expect(document.body.textContent).not.toContain("secret-config-content");
    expect(getImportLog().join("\n")).not.toContain("secret-config-content");
    expect(JSON.stringify(mocks.logImportEvent.mock.calls)).not.toContain(
      "secret-config-content",
    );
    await clickImportAndExpectConnection();
  });

  it("reports RPC rejection without leaking error text and clears busy", async () => {
    mocks.importConnection.mockRejectedValueOnce(
      new Error("PrivateKey=secret-config-content"),
    );
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    fireEvent.click(await screen.findByRole("button", { name: "Import" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "IMPORT_RPC_FAILED",
    );
    expect(
      (screen.getByRole("button", { name: "Import" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false);
    expect(document.body.textContent).not.toContain("secret-config-content");
    expect(getImportLog().join("\n")).not.toContain("secret-config-content");
    expect(JSON.stringify(mocks.logImportEvent.mock.calls)).not.toContain(
      "secret-config-content",
    );
    expect(mocks.logImportEvent).toHaveBeenCalledWith(
      "import failed",
      expect.objectContaining({ stage: "rpc", rpcStarted: true }),
    );
  });

  it("blocks duplicate clicks until the pending RPC and refresh finish", async () => {
    let finishImport!: (value: unknown) => void;
    mocks.importConnection.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finishImport = resolve;
        }),
    );
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    const button = await screen.findByRole("button", { name: "Import" });
    act(() => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    expect(mocks.importConnection).toHaveBeenCalledOnce();
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Import in progress…")).toBeTruthy();
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    await act(async () => {
      finishImport({ success: true, code: "OK", connection });
    });
    await screen.findByText("Example VPN", { selector: "strong" });
    expect(mocks.importConnection).toHaveBeenCalledOnce();
  });

  it.each(["sync", "async"])(
    "imports even when the debug sink fails (%s) and the toaster throws",
    async (failure) => {
      if (failure === "sync")
        mocks.logImportEvent.mockImplementation(() => {
          throw new Error("sink failed");
        });
      else mocks.logImportEvent.mockRejectedValue(new Error("sink failed"));
      mocks.toast.mockImplementation(() => {
        throw new Error("toast failed");
      });
      render(<DeckyHost plugin={createPlugin()} visible />);
      await selectProtocol();
      await clickImportAndExpectConnection();
      expect(screen.queryByRole("alert")).toBeNull();
      expect(getImportLog().join("\n")).toContain(
        "RPC import_connection returned success",
      );
    },
  );

  it("imports an automatically detected profile once if refreshing the list needs a retry", async () => {
    mocks.validateImport.mockResolvedValue({
      ...validation,
      protocol: "wireguard",
    });
    mocks.importConnection.mockResolvedValue({
      success: true,
      code: "OK",
      connection,
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Add VPN" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Choose configuration file" }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Import" }));
    await screen.findByRole("alert");
    expect(mocks.validateImport).toHaveBeenCalledExactlyOnceWith(
      "auto",
      validation.path,
      validation.path,
    );
    expect(mocks.importConnection).toHaveBeenCalledExactlyOnceWith(
      "wireguard",
      validation.path,
      "Example VPN",
      "",
      "",
      "",
    );
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    fireEvent.click(screen.getByRole("button", { name: "Show saved profile" }));
    await screen.findByText("Example VPN", { selector: "strong" });
    expect(mocks.importConnection).toHaveBeenCalledTimes(1);
  });

  it("retries cleanup with a Disconnect request even if the original profile is unavailable", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      runtime: {
        ...emptySnapshot.runtime,
        state: "ERROR",
        error_code: "CLEANUP_PENDING",
      },
    });
    mocks.disconnect.mockImplementation(async () => {
      mocks.getSnapshot.mockResolvedValue(emptySnapshot);
      return { success: true, code: "OK" };
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Finish disconnecting" }),
    );
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(mocks.disconnect).toHaveBeenCalledExactlyOnceWith(true);
    expect(mocks.connect).not.toHaveBeenCalled();
  });

  it("reports a profile missing from the refreshed snapshot", async () => {
    mocks.importConnection.mockResolvedValue({
      success: true,
      code: "OK",
      connection,
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    fireEvent.click(await screen.findByRole("button", { name: "Import" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "IMPORT_NOT_VISIBLE",
    );
    expect(mocks.getSnapshot).toHaveBeenCalledTimes(2);
  });

  it("reports malformed validation instead of rendering a broken form", async () => {
    mocks.validateImport.mockResolvedValue({ ...validation, path: undefined });
    render(<DeckyHost plugin={createPlugin()} visible />);
    await selectProtocol();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "IMPORT_FRONTEND_FAILED",
    );
    expect(mocks.importConnection).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Import" })).toBeNull();
  });

  it("explicitly checks device IP before and after Connect and preserves both samples", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [connection],
    });
    const before = {
      ip: "1.1.1.1",
      provider: "https://api.ipify.org",
      family: "IPv4",
      checked_at: "2026-09-06T10:00:00Z",
      vpn_state: "DISCONNECTED",
      connection_id: null,
      connection_name: null,
    };
    const after = {
      ...before,
      ip: "8.8.8.8",
      vpn_state: "CONNECTED",
      connection_id: connection.id,
      connection_name: connection.display_name,
    };
    const diagnostic = {
      checks: {},
      ping_ms: null,
      session_seconds: null,
      rx_bytes: 0,
      tx_bytes: 0,
    };
    mocks.getDiagnostics.mockResolvedValue({
      success: true,
      code: "OK",
      diagnostics: diagnostic,
    });
    mocks.checkExternalIp.mockResolvedValueOnce({
      success: true,
      code: "OK",
      external_ip_checks: { before, after: null },
    });
    mocks.checkExternalIp.mockResolvedValueOnce({
      success: true,
      code: "OK",
      external_ip_checks: { before, after },
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Diagnostics" }));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("button", {
            name: "Check external IPv4 now",
          }) as HTMLButtonElement
        ).disabled,
      ).toBe(false),
    );
    expect(mocks.checkExternalIp).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole("button", { name: "Check external IPv4 now" }),
    );
    await screen.findByText("1.1.1.1");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    mocks.connect.mockImplementationOnce(async () => {
      mocks.getSnapshot.mockResolvedValue({
        ...emptySnapshot,
        connections: [connection],
        runtime: {
          ...emptySnapshot.runtime,
          state: "CONNECTED",
          connection_id: connection.id,
        },
      });
      return { success: true, code: "OK" };
    });
    fireEvent.click(screen.getByRole("checkbox"));
    await waitFor(() =>
      expect(mocks.connect).toHaveBeenCalledWith(connection.id),
    );
    await waitFor(() =>
      expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(
        true,
      ),
    );
    mocks.getDiagnostics.mockResolvedValue({
      success: true,
      code: "OK",
      diagnostics: {
        ...diagnostic,
        external_ip_checks: { before, after: null },
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Diagnostics" }));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("button", {
            name: "Check external IPv4 now",
          }) as HTMLButtonElement
        ).disabled,
      ).toBe(false),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Check external IPv4 now" }),
    );
    await screen.findByText("8.8.8.8");
    expect(screen.getByText("1.1.1.1")).toBeTruthy();
    expect(
      screen.getByText("The measured IPv4 addresses differ."),
    ).toBeTruthy();
    expect(mocks.checkExternalIp).toHaveBeenCalledTimes(2);
    expect(mocks.disconnect).not.toHaveBeenCalled();
  });

  it.each(["backend", "transport"])(
    "shows a stable IP error and enables retry after %s failure",
    async (kind) => {
      mocks.getSnapshot.mockResolvedValue({
        ...emptySnapshot,
        connections: [connection],
      });
      mocks.getDiagnostics.mockResolvedValue({
        success: true,
        code: "OK",
        diagnostics: {
          checks: {},
          ping_ms: null,
          session_seconds: null,
          rx_bytes: 0,
          tx_bytes: 0,
        },
      });
      if (kind === "backend")
        mocks.checkExternalIp.mockResolvedValue({
          success: false,
          code: "EXTERNAL_IP_UNAVAILABLE",
        });
      else
        mocks.checkExternalIp.mockRejectedValue(
          new Error("PrivateKey=not-for-ui"),
        );
      render(<DeckyHost plugin={createPlugin()} visible />);
      fireEvent.click(
        await screen.findByRole("button", { name: "Diagnostics" }),
      );
      const button = screen.getByRole("button", {
        name: "Check external IPv4 now",
      }) as HTMLButtonElement;
      await waitFor(() => expect(button.disabled).toBe(false));
      fireEvent.click(button);
      expect((await screen.findByRole("alert")).textContent).toContain(
        kind === "backend"
          ? "EXTERNAL_IP_UNAVAILABLE"
          : "EXTERNAL_IP_RPC_FAILED",
      );
      expect(button.disabled).toBe(false);
      expect(document.body.textContent).not.toContain("not-for-ui");
    },
  );

  it("lays out long Russian profile actions on separate full-width rows", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      resolved_language: "ru",
      connections: [connection],
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    const diagnostics = await screen.findByRole("button", {
      name: "Диагностика",
    });
    fireEvent.click(screen.getByRole("button", { name: "Управление" }));
    for (const name of ["Диагностика", "Переименовать", "Удалить"]) {
      const button = screen.getByRole("button", { name });
      expect(button.style.width).toBe("100%");
      expect(button.style.whiteSpace).toBe("normal");
      expect(button.style.overflow).toBe("hidden");
    }
    expect(diagnostics.parentElement?.style.gridTemplateColumns).toBe(
      "minmax(0, 1fr)",
    );
  });
});

describe("Gaming Mode controls", () => {
  const button = (name: string) => screen.getByRole("button", { name });
  // The Focusable mock maps Escape to Decky's native onCancelButton.
  const pressB = (name: string, repeat = false) =>
    fireEvent.keyDown(button(name), { key: "Escape", repeat });
  const openSettings = async () => {
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));
  };

  it("requires an explicit first Kill Switch enable and lets B cancel without saving", async () => {
    await openSettings();
    expect(
      screen.queryByText(/direct internet access stays blocked/),
    ).toBeNull();
    fireEvent.click(screen.getByLabelText("Kill Switch"));
    expect(
      screen.getByText(/direct internet access stays blocked/),
    ).toBeTruthy();
    pressB("Enable Kill Switch");
    fireEvent.click(screen.getByLabelText("Kill Switch"));
    fireEvent.click(button("Cancel"));
    expect(mocks.updateSettings).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText("Kill Switch"));
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      settings: {
        ...emptySnapshot.settings,
        kill_switch: true,
        kill_switch_warning_seen: true,
      },
    });
    fireEvent.click(button("Enable Kill Switch"));
    await screen.findByLabelText("Kill Switch");
    expect(mocks.updateSettings).toHaveBeenCalledExactlyOnceWith(
      false,
      true,
      "en",
      true,
      "errors",
    );
    expect(
      (screen.getByLabelText("Kill Switch") as HTMLInputElement).checked,
    ).toBe(true);
  });

  it("uses native notification and language dropdowns without changing the other preferences", async () => {
    const settings = {
      ...emptySnapshot.settings,
      auto_connect: true,
      kill_switch: true,
      kill_switch_warning_seen: true,
    };
    mocks.getSnapshot.mockResolvedValue({ ...emptySnapshot, settings });
    await openSettings();
    expect(screen.getAllByRole("combobox")).toHaveLength(2);
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      settings: { ...settings, notifications: "off" },
    });
    fireEvent.change(screen.getByLabelText("Decky notifications"), {
      target: { value: "off" },
    });
    await waitFor(() =>
      expect(
        (screen.getByLabelText("Decky notifications") as HTMLSelectElement)
          .value,
      ).toBe("off"),
    );
    fireEvent.change(screen.getByLabelText("Language"), {
      target: { value: "ru" },
    });
    await waitFor(() =>
      expect(mocks.updateSettings).toHaveBeenLastCalledWith(
        true,
        true,
        "ru",
        true,
        "off",
      ),
    );
    expect(mocks.updateSettings).toHaveBeenNthCalledWith(
      1,
      true,
      true,
      "en",
      true,
      "off",
    );
  });

  it("takes B one screen back from updates, ignoring repeat presses", async () => {
    await openSettings();
    fireEvent.click(button("Updates"));
    await waitFor(() => expect(mocks.getUpdateStatus).toHaveBeenCalled());
    pressB("Back", true);
    expect(button("Check for updates")).toBeTruthy();
    pressB("Back");
    expect(button("Updates")).toBeTruthy();
    pressB("Back");
    expect(button("Settings")).toBeTruthy();
  });

  it("uses B to cancel unlink, return to the subscription and exit to the profile", async () => {
    const subscription = {
      id: "premium-demo",
      country: "DE",
      locations: [],
      connection_id: connection.id,
    };
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [{ ...connection, premium_id: subscription.id }],
    });
    mocks.premiumSubscriptions.mockResolvedValue({
      success: true,
      code: "OK",
      subscriptions: [subscription],
    });
    mocks.premiumDevices.mockResolvedValue({
      success: true,
      code: "OK",
      subscription,
      devices: [
        {
          token: "1".repeat(32),
          os_version: "Linux",
          country: "DE",
          label: "ABCDEF",
          last_downloaded: null,
          current: false,
          can_revoke: true,
        },
      ],
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Premium subscription" }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Active devices" }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Unlink · ABCDEF" }),
    );
    pressB("Cancel", true);
    expect(button("Unlink device")).toBeTruthy();
    pressB("Cancel");
    expect(button("Refresh devices")).toBeTruthy();
    pressB("Back");
    expect(button("Refresh account")).toBeTruthy();
    pressB("Back");
    expect(button("Premium subscription")).toBeTruthy();
    expect(mocks.premiumDevices).toHaveBeenCalledExactlyOnceWith(
      subscription.id,
    );
    expect(mocks.premiumRevokeDevice).not.toHaveBeenCalled();
    expect(mocks.deleteConnection).not.toHaveBeenCalled();
  });

  it("returns to the import chooser from Premium and from an uncommitted profile", async () => {
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Add VPN" }));
    fireEvent.click(button("Amnezia Premium"));
    await waitFor(() => expect(mocks.premiumSubscriptions).toHaveBeenCalled());
    pressB("Back");
    fireEvent.click(button("AmneziaWG"));
    await screen.findByLabelText("Connection name");
    pressB("Cancel");
    expect(button("Choose configuration file")).toBeTruthy();
    expect(mocks.importConnection).not.toHaveBeenCalled();
    pressB("Back");
    expect(button("Add VPN")).toBeTruthy();
  });

  it("restores focus and scroll to the selected profile after returning from diagnostics", async () => {
    mocks.getSnapshot.mockResolvedValue({
      ...emptySnapshot,
      connections: [
        connection,
        { ...connection, id: "second", display_name: "Work" },
      ],
    });
    render(<DeckyHost plugin={createPlugin()} visible />);
    const cards = await screen.findAllByRole("button", { name: "Diagnostics" });
    fireEvent.click(cards[1]!);
    await screen.findByText(/Connect this profile/);
    pressB("Back");
    const second = screen.getAllByRole("button", { name: "Diagnostics" })[1]!;
    const scroll = vi.fn();
    second.scrollIntoView = scroll;
    await waitFor(() => expect(document.activeElement).toBe(second));
    expect(scroll).toHaveBeenCalledExactlyOnceWith({ block: "nearest" });
  });

  it("coalesces multiple session changes during one diagnostics request and drops its stale IP sample", async () => {
    const snapshot = { ...emptySnapshot, connections: [connection] };
    mocks.getSnapshot.mockResolvedValue(snapshot);
    let finish!: (response: unknown) => void;
    mocks.getDiagnostics.mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    render(<DeckyHost plugin={createPlugin()} visible />);
    fireEvent.click(await screen.findByRole("button", { name: "Diagnostics" }));
    for (const state of ["RECOVERING", "CONNECTED"]) {
      mocks.getSnapshot.mockResolvedValue({
        ...snapshot,
        runtime: { ...snapshot.runtime, state, connection_id: connection.id },
      });
      await act(async () => {
        document.dispatchEvent(new Event("visibilitychange"));
      });
    }
    expect(mocks.getDiagnostics).toHaveBeenCalledTimes(1);
    await act(async () =>
      finish({
        success: true,
        code: "OK",
        diagnostics: { checks: {} },
        external_ip_checks: { before: { ip: "1.1.1.1" } },
      }),
    );
    await screen.findByText(/Connect this profile/);
    expect(mocks.getDiagnostics).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("1.1.1.1")).toBeNull();
    expect(mocks.checkExternalIp).not.toHaveBeenCalled();
  });
});
