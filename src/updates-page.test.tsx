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
import type { UpdateResponse } from "./types";

const rpc = vi.hoisted(() => ({
  getUpdateStatus: vi.fn(),
  checkUpdate: vi.fn(),
  downloadUpdate: vi.fn(),
  cancelUpdate: vi.fn(),
  prepareUpdate: vi.fn(),
  setUpdatePrereleases: vi.fn(),
}));
const decky = vi.hoisted(() => ({
  useQuickAccessVisible: vi.fn(),
  addEventListener: vi.fn(),
  removeEventListener: vi.fn(),
  hasInstaller: vi.fn(),
  requestInstall: vi.fn(),
}));
vi.mock("./api", () => rpc);
vi.mock("@decky/api", () => decky);
vi.mock("./decky-installer", () => decky);
vi.mock("@decky/ui", () => {
  const Row = ({ children }: { children: ReactNode }) => <div>{children}</div>;
  return {
    Focusable: Row,
    PanelSection: Row,
    PanelSectionRow: Row,
    ToggleField: ({
      checked,
      disabled,
      onChange,
    }: {
      checked: boolean;
      disabled: boolean;
      onChange: (enabled: boolean) => void;
    }) => (
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
    ),
    ButtonItem: ({ children, disabled, onClick }: ComponentProps<"button">) => (
      <button disabled={disabled} onClick={onClick}>
        {children}
      </button>
    ),
  };
});

import { UpdatesPage } from "./updates-page";

const ok = { success: true, code: "OK" };
const release = {
  ...ok,
  version: "0.4.1",
  size: 24 * 1024 ** 2,
  sha256: "a".repeat(64),
};
const prepared = {
  ...release,
  uri: `file:///tmp/vdeck-update-${release.sha256}.zip`,
};
const idle = {
  ...ok,
  settings: { desired_state: "OFF" },
  runtime: { state: "DISCONNECTED" },
};
const connected = {
  connectedId: "profile-1",
  startedAt: "2026-12-15T08:00:00Z",
  disconnected: false,
};
const refresh = vi.fn();
const props: ComponentProps<typeof UpdatesPage> = {
  version: "0.4.0",
  prereleases: false,
  disconnected: true,
  language: "en",
  notice: "",
  busy: false,
  run: async (operation) => {
    await operation();
  },
  refresh,
  onBack: vi.fn(),
};
function open(overrides: Partial<typeof props> = {}) {
  const renderPage = (changes: Partial<typeof props> = {}) => (
    <UpdatesPage {...props} {...overrides} {...changes} />
  );
  const mounted = render(renderPage());
  return {
    update: (changes?: Partial<typeof props>) =>
      mounted.rerender(renderPage(changes)),
    unmount: mounted.unmount,
  };
}
const button = (name: string) =>
  screen.getByRole("button", { name }) as HTMLButtonElement;
const click = (name: string) => fireEvent.click(button(name));
const check = () => click("Check for updates");
const download = "Download 0.4.1";
const install = "Install 0.4.1";
const waitButton = (name: string) => screen.findByRole("button", { name });
function pause(rpcCall: typeof rpc.prepareUpdate) {
  let finish!: (response: UpdateResponse) => void;
  rpcCall.mockReturnValueOnce(
    new Promise<UpdateResponse>((resolve) => (finish = resolve)),
  );
  return async (response: UpdateResponse) => act(async () => finish(response));
}

beforeEach(() => {
  vi.resetAllMocks();
  decky.useQuickAccessVisible.mockReturnValue(true);
  decky.hasInstaller.mockReturnValue(true);
  decky.requestInstall.mockResolvedValue(undefined);
  rpc.getUpdateStatus.mockResolvedValue(ok);
  rpc.checkUpdate.mockResolvedValue(release);
  rpc.setUpdatePrereleases.mockResolvedValue(ok);
  rpc.downloadUpdate.mockResolvedValue(release);
  rpc.cancelUpdate.mockResolvedValue(ok);
  rpc.prepareUpdate.mockResolvedValue(prepared);
  refresh.mockResolvedValue(idle);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("GitHub updates through the shared service", () => {
  const installing = { ...release, installing: true };

  it("downloads all components and schedules the update without Decky's ZIP installer", async () => {
    const finish = pause(rpc.downloadUpdate);
    decky.hasInstaller.mockReturnValue(false);
    rpc.prepareUpdate.mockResolvedValueOnce(installing);
    open({ managed: true });
    check();
    await waitButton(download);
    expect(screen.getByText("All installed components · 24.0 MB")).toBeTruthy();
    expect(screen.getByText(/Decky will restart/)).toBeTruthy();
    click(download);
    const progress = decky.addEventListener.mock.calls[0]?.[1];
    act(() => progress({ ...release, received: release.size / 2 }));
    expect(screen.getByText("Downloading · 50%")).toBeTruthy();
    await finish(release);
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
    click(install);
    await screen.findByText(/Installing V-Deck 0.4.1/);
    expect(button("Check for updates").disabled).toBe(true);
    expect(screen.queryByText(install)).toBeNull();
    expect(refresh).not.toHaveBeenCalled();
    expect(rpc.prepareUpdate).toHaveBeenCalledExactlyOnceWith(
      release.version,
      release.sha256,
      "",
      "",
    );
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it("requires explicit consent to disconnect before applying a shared download", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    rpc.prepareUpdate.mockResolvedValueOnce(installing);
    open({ ...connected, managed: true, language: "ru" });
    const disconnect = "Отключить VPN и установить";
    fireEvent.click(await waitButton(disconnect));
    expect(
      screen.getByText(/Трафик пойдёт напрямую.*Decky перезапустится/),
    ).toBeTruthy();
    expect(screen.queryByText(/Если отменить установку в Decky/)).toBeNull();
    click("Отмена");
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
    click(disconnect);
    click("Подтвердить отключение VPN");
    await screen.findByText(/Устанавливаем V-Deck 0.4.1/);
    expect(rpc.prepareUpdate).toHaveBeenCalledExactlyOnceWith(
      release.version,
      release.sha256,
      connected.connectedId,
      connected.startedAt,
    );
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it("never requests a plugin-only install even if a ZIP URI is returned", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    open({ managed: true });
    fireEvent.click(await waitButton(install));
    await screen.findByRole("alert");
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it.each([
    ["UPDATE_SIGNATURE", "signature"],
    ["UPDATE_INSTALL_FAILED", "start the installer"],
    ["UPDATE_PERMISSIONS", "permissions"],
    ["UPDATE_IO", "read or write"],
  ])("handles %s without exposing service details", async (code, detail) => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    rpc.prepareUpdate.mockResolvedValueOnce({
      success: false,
      code,
      message: "private failure",
    });
    open({ managed: true });
    fireEvent.click(await waitButton(install));
    expect((await screen.findByRole("alert")).textContent).toContain(detail);
    expect(document.body.textContent).not.toContain("private failure");
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it("explains system space at 100% and allows retrying the managed download", async () => {
    const finish = pause(rpc.downloadUpdate);
    open({ managed: true, language: "ru" });
    click("Проверить обновления");
    fireEvent.click(await waitButton("Скачать 0.4.1"));
    const progress = decky.addEventListener.mock.calls[0]?.[1];
    act(() => progress({ ...release, received: release.size }));
    await finish({
      success: false,
      code: "UPDATE_STORAGE",
      message: "/private/path",
      storage_area: "managed",
      needed_mib: 84,
      free_mib: 68,
    });
    const warning = (await screen.findByRole("alert")).textContent;
    expect(warning).toContain("системном разделе /var");
    expect(warning).toContain("Игры хранятся отдельно");
    expect(warning).toContain("Нужно 84 МиБ, свободно 68 МиБ.");
    expect(warning).not.toContain("/private/path");
    click("Скачать 0.4.1");
    await waitButton("Установить 0.4.1");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows space needed at the install step and keeps the verified package", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    rpc.prepareUpdate.mockResolvedValueOnce({
      success: false,
      code: "UPDATE_STORAGE",
      storage_area: "managed",
      needed_mib: 23,
      free_mib: 0,
    });
    open({ managed: true });
    fireEvent.click(await waitButton(install));
    const warning = (await screen.findByRole("alert")).textContent;
    expect(warning).toContain("system partition /var");
    expect(warning).toContain("Requires 23 MiB, 0 MiB free.");
    expect(button(install).disabled).toBe(false);
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
  });

  it("observes a shared installation across an outage and reports a rollback", async () => {
    vi.useFakeTimers();
    rpc.getUpdateStatus
      .mockResolvedValueOnce(installing)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue({ ...ok, failed_version: release.version });
    open({ managed: true });
    await act(async () => {});
    expect(button("Check for updates").disabled).toBe(true);
    await act(async () => vi.advanceTimersByTimeAsync(2000));
    expect(button("Check for updates").disabled).toBe(true);
    await act(async () => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByRole("alert").textContent).toContain(
      "Could not install V-Deck 0.4.1",
    );
    expect(button("Check for updates").disabled).toBe(false);
    const count = rpc.getUpdateStatus.mock.calls.length;
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(rpc.getUpdateStatus).toHaveBeenCalledTimes(count);
    expect(rpc.checkUpdate).not.toHaveBeenCalled();
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
  });
});

describe("GitHub update workflow in Gaming Mode", () => {
  it.each([
    ["decky_cache", 10, 5, "Decky download cache", true],
    ["decky_plugin", 10, "5", "install the Decky plugin", false],
    [undefined, undefined, 5, "space for the update", false],
    ["/private/path", 10, 12, "space for the update", false],
  ])(
    "identifies standalone storage without leaking %s",
    async (area, needed, free, expected, numbers) => {
      rpc.downloadUpdate.mockResolvedValueOnce({
        success: false,
        code: "UPDATE_STORAGE",
        storage_area: area,
        message: "/private/path",
        needed_mib: needed,
        free_mib: free,
      });
      open();
      check();
      fireEvent.click(await waitButton(download));
      const warning = (await screen.findByRole("alert")).textContent;
      expect(warning).toContain(expected);
      expect(warning).not.toContain("/var");
      expect(warning).not.toContain("/private/path");
      expect(warning?.includes("MiB")).toBe(numbers);
    },
  );

  it("reads only local status on entry and checks GitHub on demand", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce({ ...ok, updated_from: "0.3.1" });
    rpc.checkUpdate.mockResolvedValueOnce(ok);
    open();
    await screen.findByText("Updated from 0.3.1");
    expect(rpc.checkUpdate).not.toHaveBeenCalled();
    check();
    await screen.findByText("No new stable versions found.");
    fireEvent.click(screen.getByRole("checkbox"));
    expect(rpc.setUpdatePrereleases).toHaveBeenCalledExactlyOnceWith(true);
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
    expect(decky.addEventListener).not.toHaveBeenCalled();
  });

  it("keeps downloading and installing separate, reports matching progress and revalidates on retry", async () => {
    const finish = pause(rpc.downloadUpdate);
    open();
    check();
    await waitButton(download);
    expect(screen.getByText("ZIP · 24.0 MB")).toBeTruthy();
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
    click(download);
    expect(rpc.downloadUpdate).toHaveBeenCalledExactlyOnceWith(
      release.version,
      release.sha256,
    );
    expect(button("Check for updates").disabled).toBe(true);
    const progress = decky.addEventListener.mock.calls[0]?.[1];
    expect(decky.addEventListener).toHaveBeenCalledWith(
      "update_progress",
      progress,
    );
    act(() => {
      progress({ ...release, received: release.size / 2 });
      progress({ ...release, received: 1 });
      progress({ ...release, sha256: "b".repeat(64), received: release.size });
    });
    expect((screen.getByRole("progressbar") as HTMLProgressElement).value).toBe(
      50,
    );
    expect(screen.getByText("12.0 / 24.0 MB")).toBeTruthy();
    await finish(release);
    expect(decky.removeEventListener).toHaveBeenCalledWith(
      "update_progress",
      progress,
    );
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
    expect(decky.requestInstall).not.toHaveBeenCalled();
    click(install);
    await waitButton("Retry installation");
    expect(rpc.prepareUpdate).toHaveBeenCalledExactlyOnceWith(
      release.version,
      release.sha256,
      "",
      "",
    );
    expect(decky.requestInstall).toHaveBeenCalledExactlyOnceWith(
      prepared.uri,
      release.version,
      release.sha256,
    );
    click("Retry installation");
    await waitFor(() => expect(decky.requestInstall).toHaveBeenCalledTimes(2));
    expect(rpc.prepareUpdate).toHaveBeenCalledTimes(2);
    expect(rpc.downloadUpdate).toHaveBeenCalledTimes(1);
  });

  it("cancels a transfer and offers a retry after losing Wi-Fi", async () => {
    const finish = pause(rpc.downloadUpdate);
    open();
    check();
    await waitButton(download);
    click(download);
    click("Cancel download");
    expect(rpc.cancelUpdate).toHaveBeenCalledTimes(1);
    await finish({ success: false, code: "UPDATE_CANCELLED" });
    expect(screen.getByText("Download cancelled.")).toBeTruthy();
    rpc.downloadUpdate.mockResolvedValueOnce({
      success: false,
      code: "UPDATE_NETWORK",
      message: "private reply",
    });
    click(download);
    expect((await screen.findByRole("alert")).textContent).toContain("Wi-Fi");
    expect(document.body.textContent).not.toContain("private reply");
    click(download);
    await waitButton(install);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it("downloads over VPN but requires separate consent to disconnect the current session", async () => {
    rpc.checkUpdate.mockResolvedValueOnce({ ...release, prerelease: true });
    open({ ...connected, language: "ru", prereleases: true });
    click("Проверить обновления");
    await screen.findByText("Предварительная версия 0.4.1");
    expect(screen.getByText("ZIP · 24,0 МБ")).toBeTruthy();
    click("Скачать 0.4.1");
    const disconnect = "Отключить VPN и установить";
    await waitButton(disconnect);
    click(disconnect);
    expect(screen.getByText(/Трафик пойдёт напрямую/)).toBeTruthy();
    click("Отмена");
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
    click(disconnect);
    click("Подтвердить отключение VPN");
    await waitFor(() => expect(decky.requestInstall).toHaveBeenCalledTimes(1));
    expect(rpc.prepareUpdate).toHaveBeenCalledExactlyOnceWith(
      release.version,
      release.sha256,
      connected.connectedId,
      connected.startedAt,
    );
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("invalidates consent after reconnect, even for the same VPN profile", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    const page = open(connected);
    fireEvent.click(await waitButton("Disconnect VPN and install"));
    page.update({ startedAt: "2026-12-15T08:05:00Z" });
    expect(screen.queryByText("Confirm VPN disconnection")).toBeNull();
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it.each(["UPDATE_SESSION_CHANGED", "UPDATE_DISCONNECT_FAILED"])(
    "does not hand off after %s",
    async (code) => {
      rpc.getUpdateStatus.mockResolvedValueOnce(release);
      rpc.prepareUpdate.mockResolvedValueOnce({ success: false, code });
      open(connected);
      fireEvent.click(await waitButton("Disconnect VPN and install"));
      click("Confirm VPN disconnection");
      await screen.findByRole("alert");
      expect(decky.requestInstall).not.toHaveBeenCalled();
    },
  );

  it("restores a verified ZIP after returning to the panel, including offline", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    rpc.checkUpdate.mockResolvedValueOnce({
      success: false,
      code: "UPDATE_NETWORK",
    });
    open();
    await waitButton(install);
    check();
    await screen.findByRole("alert");
    click(install);
    await waitButton("Retry installation");
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
    expect(rpc.prepareUpdate).toHaveBeenCalledTimes(1);
    expect(decky.requestInstall).toHaveBeenCalledTimes(1);
  });

  it("resumes status for a transfer started earlier and stops polling on completion", async () => {
    vi.useFakeTimers();
    const active = {
      ...release,
      downloading: true,
      received: release.size / 4,
    };
    rpc.getUpdateStatus
      .mockResolvedValueOnce(active)
      .mockResolvedValue(release);
    open();
    await act(async () => {});
    expect((screen.getByRole("progressbar") as HTMLProgressElement).value).toBe(
      25,
    );
    await act(async () => vi.advanceTimersByTimeAsync(1000));
    expect(button(install).disabled).toBe(false);
    const count = rpc.getUpdateStatus.mock.calls.length;
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(rpc.getUpdateStatus).toHaveBeenCalledTimes(count);
    expect(rpc.checkUpdate).not.toHaveBeenCalled();
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
  });

  it.each(["hidden", "reopened", "unmounted"])(
    "prevents a late prompt if the panel was %s",
    async (reason) => {
      const finish = pause(rpc.prepareUpdate);
      rpc.getUpdateStatus.mockResolvedValueOnce(release);
      const page = open();
      fireEvent.click(await waitButton(install));
      if (reason === "unmounted") page.unmount();
      else {
        decky.useQuickAccessVisible.mockReturnValue(false);
        page.update();
        if (reason === "reopened") {
          decky.useQuickAccessVisible.mockReturnValue(true);
          page.update();
        }
      }
      await finish(prepared);
      expect(decky.requestInstall).not.toHaveBeenCalled();
    },
  );

  it.each([
    { state: "RECOVERING" },
    { state: "CONNECTED" },
    { connection_id: "previous-profile" },
    { checking_network: true },
    { firewall_active: true },
    { ipv6_guard: true },
    { cleanup_items: ["routes"] },
    { error_code: "CLEANUP_PENDING" },
  ])("blocks a late prompt while VPN resources remain %o", async (runtime) => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    refresh.mockResolvedValueOnce({
      ...idle,
      runtime: { ...idle.runtime, ...runtime },
    });
    open();
    fireEvent.click(await waitButton(install));
    await screen.findByRole("alert");
    expect(decky.requestInstall).not.toHaveBeenCalled();
  });

  it("retains the local package if refreshing VPN status fails", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    refresh.mockRejectedValueOnce(new Error("private RPC failure"));
    open();
    fireEvent.click(await waitButton(install));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "VPN status unavailable",
    );
    expect(decky.requestInstall).not.toHaveBeenCalled();
    click(install);
    await waitButton("Retry installation");
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
  });

  it("allows an offline retry if opening Decky's prompt fails", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    decky.requestInstall.mockRejectedValueOnce(new Error("bridge unavailable"));
    open();
    fireEvent.click(await waitButton(install));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Decky installer",
    );
    click(install);
    await waitButton("Retry installation");
    expect(rpc.prepareUpdate).toHaveBeenCalledTimes(2);
    expect(rpc.checkUpdate).not.toHaveBeenCalled();
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
  });

  it("does not disconnect when VPN state is unknown", async () => {
    rpc.getUpdateStatus.mockResolvedValueOnce(release);
    open({ disconnected: false });
    await waitButton(install);
    expect(button(install).disabled).toBe(true);
    expect(rpc.prepareUpdate).not.toHaveBeenCalled();
  });

  it.each(["download", "apply"])(
    "rejects a changed release during %s",
    async (phase) => {
      const changed = { ...prepared, sha256: "b".repeat(64) };
      if (phase === "download")
        rpc.downloadUpdate.mockResolvedValueOnce(changed);
      else rpc.prepareUpdate.mockResolvedValueOnce(changed);
      open();
      check();
      fireEvent.click(await waitButton(download));
      if (phase === "apply") fireEvent.click(await waitButton(install));
      expect((await screen.findByRole("alert")).textContent).toContain(
        "The release changed",
      );
      expect(decky.requestInstall).not.toHaveBeenCalled();
    },
  );

  it("declines malformed releases or a preview from a disabled channel", async () => {
    rpc.checkUpdate
      .mockResolvedValueOnce({ ...release, prerelease: true })
      .mockResolvedValueOnce({ ...release, size: -1 });
    open();
    check();
    await screen.findByRole("alert");
    check();
    await screen.findByRole("alert");
    expect(screen.queryByText(download)).toBeNull();
  });

  it("shows the ZIP fallback when Decky has no installer bridge", async () => {
    decky.hasInstaller.mockReturnValue(false);
    open();
    check();
    await screen.findByText(/V-Deck-v0\.4\.1\.zip/);
    expect(screen.queryByText(download)).toBeNull();
    expect(rpc.downloadUpdate).not.toHaveBeenCalled();
  });
});
