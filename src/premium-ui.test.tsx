// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import type { ButtonItemProps } from "@decky/ui";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PremiumPage } from "./premium-ui";

const mocks = vi.hoisted(() => ({
  devices: vi.fn(),
  revoke: vi.fn(),
  visible: vi.fn(),
  forget: vi.fn(),
  list: vi.fn(),
  import: vi.fn(),
  locations: vi.fn(),
  select: vi.fn(),
  picker: vi.fn(),
}));
vi.mock("./api", () => ({
  premiumDevices: mocks.devices,
  premiumRevokeDevice: mocks.revoke,
  premiumForget: mocks.forget,
  premiumSubscriptions: mocks.list,
  premiumImport: mocks.import,
  premiumLocations: mocks.locations,
  premiumSelect: mocks.select,
}));
vi.mock("@decky/api", () => ({
  useQuickAccessVisible: mocks.visible,
  FileSelectionType: { FILE: 0 },
  openFilePicker: mocks.picker,
}));
vi.mock("@decky/ui", () => ({
  Focusable: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  TextField: () => null,
  ButtonItem: ({ children, disabled, onClick }: ButtonItemProps) => (
    <button
      disabled={disabled}
      onClick={(event) => onClick?.(event.nativeEvent)}
    >
      {children}
    </button>
  ),
  PanelSection: ({ children }: { children: ReactNode }) => (
    <section>{children}</section>
  ),
  PanelSectionRow: ({ children }: { children: ReactNode }) => (
    <div>{children}</div>
  ),
}));
const subscription = {
  id: "test-id",
  country: null,
  connection_id: null,
  locations: [{ code: "DE", name: "Germany" }],
};
beforeEach(() => {
  vi.resetAllMocks();
  mocks.list.mockResolvedValue({
    success: true,
    code: "OK",
    subscriptions: [],
  });
  mocks.picker.mockResolvedValue({
    path: "/home/deck/Downloads/premium.vpn",
    realpath: "/home/deck/Downloads/premium.vpn",
  });
  mocks.import.mockResolvedValue({ success: true, code: "OK", subscription });
  mocks.select.mockResolvedValue({ success: true, code: "OK" });
});
afterEach(cleanup);

it("imports subscription, shows API countries, selects once and refreshes parent", async () => {
  const imported = vi.fn().mockResolvedValue(undefined);
  render(<PremiumPage language="en" onBack={vi.fn()} onImported={imported} />);
  fireEvent.click(screen.getByText("Import subscription .vpn"));
  fireEvent.click(await screen.findByText("Germany (DE)"));
  expect(mocks.select).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Request configuration · DE"));
  await waitFor(() => expect(imported).toHaveBeenCalledTimes(1));
  expect(mocks.import).toHaveBeenCalledWith(
    "/home/deck/Downloads/premium.vpn",
    "/home/deck/Downloads/premium.vpn",
  );
  expect(mocks.select).toHaveBeenCalledExactlyOnceWith("test-id", "DE");
});

it("waits for explicit import of a subscription chosen by the automatic picker", async () => {
  const paths: [string, string] = ["/download/sub.vpn", "/real/sub.vpn"];
  render(
    <PremiumPage
      initialFile={paths}
      language="en"
      onBack={vi.fn()}
      onImported={vi.fn()}
    />,
  );
  expect(mocks.import).not.toHaveBeenCalled();
  fireEvent.click(
    await screen.findByRole("button", { name: "Import selected subscription" }),
  );
  await screen.findByText("Germany (DE)");
  expect(mocks.import).toHaveBeenCalledExactlyOnceWith(...paths);
  expect(mocks.picker).not.toHaveBeenCalled();
  expect(mocks.select).not.toHaveBeenCalled();
});

it("shows API error code instead of silent failure", async () => {
  mocks.import.mockResolvedValue({
    success: false,
    code: "PREMIUM_AUTH_FAILED",
  });
  render(<PremiumPage language="ru" onBack={vi.fn()} onImported={vi.fn()} />);
  fireEvent.click(screen.getByText("Импортировать подписку .vpn"));
  await screen.findByRole("alert");
  expect(screen.getByRole("alert").textContent).toContain(
    "PREMIUM_AUTH_FAILED",
  );
  expect(mocks.select).not.toHaveBeenCalled();
});

it("loads saved subscription countries without importing key again", async () => {
  mocks.list.mockResolvedValue({
    success: true,
    code: "OK",
    subscriptions: [subscription],
  });
  mocks.locations.mockResolvedValue({
    success: true,
    code: "OK",
    subscription,
  });
  render(<PremiumPage language="en" onBack={vi.fn()} onImported={vi.fn()} />);
  fireEvent.click(await screen.findByText("Subscription 1"));
  await screen.findByText("Germany (DE)");
  expect(mocks.locations).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Refresh account"));
  expect(mocks.locations).toHaveBeenCalledExactlyOnceWith("test-id");
  expect(mocks.import).not.toHaveBeenCalled();
});

it("blocks repeated clicks while configuration request is pending", async () => {
  let finish!: (value: { success: boolean; code: string }) => void;
  mocks.select.mockReturnValue(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  render(<PremiumPage language="en" onBack={vi.fn()} onImported={vi.fn()} />);
  fireEvent.click(screen.getByText("Import subscription .vpn"));
  const country = await screen.findByText("Germany (DE)");
  fireEvent.click(country);
  const submit = screen.getByText("Request configuration · DE");
  fireEvent.click(submit);
  fireEvent.click(submit);
  expect(mocks.select).toHaveBeenCalledTimes(1);
  expect((country as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByRole("status").textContent).toContain("45");
  await act(async () =>
    finish({ success: false, code: "PREMIUM_NETWORK_FAILED" }),
  );
  expect(screen.getByRole("alert").textContent).toContain(
    "PREMIUM_NETWORK_FAILED",
  );
  expect(screen.queryByRole("status")).toBeNull();
});

it("explains uncertain config delivery without automatically replaying it", async () => {
  mocks.select.mockResolvedValue({
    success: false,
    code: "PREMIUM_REQUEST_UNCERTAIN",
  });
  render(<PremiumPage language="en" onBack={vi.fn()} onImported={vi.fn()} />);
  fireEvent.click(screen.getByText("Import subscription .vpn"));
  fireEvent.click(await screen.findByText("Germany (DE)"));
  expect(mocks.select).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Request configuration · DE"));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("PREMIUM_REQUEST_UNCERTAIN");
  expect(alert.textContent).toContain("Automatic replay is disabled");
  expect(mocks.select).toHaveBeenCalledExactlyOnceWith("test-id", "DE");
});

it("opens the saved subscription locally and confirms removal separately", async () => {
  const done = vi.fn().mockResolvedValue(undefined);
  mocks.list.mockResolvedValue({
    success: true,
    code: "OK",
    subscriptions: [subscription],
  });
  mocks.forget.mockResolvedValue({ success: true, code: "OK" });
  render(
    <PremiumPage
      initialId={subscription.id}
      language="en"
      onBack={vi.fn()}
      onImported={done}
    />,
  );
  fireEvent.click(await screen.findByText("Remove subscription from Deck"));
  expect(mocks.forget).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Delete key and profile"));
  await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
  expect(mocks.forget).toHaveBeenCalledExactlyOnceWith(subscription.id);
  expect(mocks.select).not.toHaveBeenCalled();
  expect(mocks.locations).not.toHaveBeenCalled();
});

const account = {
  ...subscription,
  id: "1".repeat(32),
  subscription_status: "active",
  subscription_end_date: "2028-09-15",
  expires_at: "2026-09-01T12:00:00Z",
  account_checked_at: "2026-11-10T09:00:00Z",
  active_device_count: 7,
  max_device_count: 7,
};
const phone = {
  token: "a".repeat(32),
  os_version: "Android 14",
  label: "8e40a2",
  country: "de",
  last_downloaded: "2026-11-01T08:00:00Z",
  current: false,
  can_revoke: true,
};
const deck = {
  ...phone,
  token: "b".repeat(32),
  os_version: "Linux",
  label: "ff1122",
  current: true,
};
const devices = {
  success: true,
  code: "OK",
  subscription: account,
  devices: [phone, deck],
};

function savedAccount(
  overrides = {},
  language: "en" | "ru" = "en",
  disconnected = true,
) {
  mocks.list.mockResolvedValue({
    success: true,
    code: "OK",
    subscriptions: [{ ...account, ...overrides }],
  });
  mocks.devices.mockResolvedValue(devices);
  const props = {
    language,
    initialId: account.id,
    onBack: vi.fn(),
    onImported: vi.fn(),
    disconnected,
  };
  const view = render(<PremiumPage {...props} />);
  return { ...view, props };
}

it("distinguishes provider expiry, capacity and configuration lifetime", async () => {
  savedAccount({ country: "DE" }, "ru");
  expect(await screen.findByText("Активна")).toBeTruthy();
  expect(screen.getByText("7 из 7")).toBeTruthy();
  expect(screen.getByText(/15 .*2028/)).toBeTruthy();
  expect(screen.queryByText(/Обновление конфигурации/)).toBeNull();
  fireEvent.click(screen.getByText("Germany (DE) ✓"));
  expect(screen.getByText(/Обновление конфигурации/).textContent).toContain(
    "2026",
  );
  expect(mocks.locations).not.toHaveBeenCalled();
  expect(mocks.devices).not.toHaveBeenCalled();
});

it("shows unknown account fields without guessing from an existing config, then refreshes", async () => {
  savedAccount({
    subscription_status: "unknown",
    subscription_end_date: null,
    account_checked_at: null,
    active_device_count: null,
    max_device_count: null,
    locations: [],
  });
  expect(await screen.findByText("Unknown")).toBeTruthy();
  expect(screen.getByText("— of —")).toBeTruthy();
  expect(screen.queryByText(/2026/)).toBeNull();
  mocks.locations.mockResolvedValue({
    success: true,
    code: "OK",
    subscription: {
      ...account,
      subscription_status: "expired",
      active_device_count: 0,
    },
  });
  fireEvent.click(screen.getByText("Refresh account"));
  expect(await screen.findByText("Expired")).toBeTruthy();
  expect(screen.getByText("0 of 7")).toBeTruthy();
  expect(screen.getByText("Germany (DE)")).toBeTruthy();
  expect(mocks.select).not.toHaveBeenCalled();
});

it("retains the cached date and shows an explicit stale notice on refresh failure", async () => {
  savedAccount();
  mocks.locations.mockResolvedValue({
    success: false,
    code: "PREMIUM_NETWORK_FAILED",
    message: "PRIVATE",
  });
  fireEvent.click(await screen.findByText("Refresh account"));
  expect(await screen.findByText("Details may have changed.")).toBeTruthy();
  expect(screen.getByText(/2028/)).toBeTruthy();
  expect(screen.queryByText(/PRIVATE/)).toBeNull();
});

it("drops a conflicting cached renewal date when Amnezia reports expiration", async () => {
  savedAccount();
  mocks.locations.mockResolvedValue({
    success: false,
    code: "PREMIUM_SUBSCRIPTION_EXPIRED",
  });
  fireEvent.click(await screen.findByText("Refresh account"));
  expect(await screen.findByText("Expired")).toBeTruthy();
  expect(screen.queryByText(/2028/)).toBeNull();
  expect(screen.getByRole("alert").textContent).toContain("Renew");
});

it("can manage devices after importing a key with no available countries", async () => {
  const item = { ...account, locations: [], active_device_count: 0 };
  mocks.import.mockResolvedValue({
    success: true,
    code: "OK",
    subscription: item,
  });
  mocks.devices.mockResolvedValue({
    success: true,
    code: "OK",
    subscription: item,
    devices: [],
  });
  render(<PremiumPage language="en" onBack={vi.fn()} onImported={vi.fn()} />);
  fireEvent.click(screen.getByText("Import subscription .vpn"));
  fireEvent.click(await screen.findByText("Active devices"));
  expect(await screen.findByText("No devices to show.")).toBeTruthy();
  expect(screen.getByText("0 of 7")).toBeTruthy();
  expect(mocks.select).not.toHaveBeenCalled();
});

it("loads issued configurations only on demand and protects this Steam Deck and non-revocable devices", async () => {
  savedAccount({}, "ru", false);
  mocks.devices.mockResolvedValue({
    ...devices,
    devices: [
      phone,
      deck,
      { ...phone, token: "e".repeat(32), can_revoke: false, label: "abd123" },
    ],
  });
  fireEvent.click(await screen.findByText("Активные устройства"));
  expect(await screen.findByText("Этот Steam Deck")).toBeTruthy();
  expect(screen.getByText(/личный кабинет/)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^Отключить/ })).toHaveLength(1);
  expect(document.body.innerHTML).not.toContain(phone.token);
  expect(document.body.innerHTML).not.toContain(account.id);
  fireEvent.click(screen.getByText("Отключить · 8e40a2"));
  expect(screen.getByText("Android 14 · 8e40a2")).toBeTruthy();
  expect(screen.getByText(/сможет занять место снова/)).toBeTruthy();
  fireEvent.click(screen.getByText("Отмена"));
  expect(mocks.devices).toHaveBeenCalledExactlyOnceWith(account.id);
  expect(mocks.revoke).not.toHaveBeenCalled();
  expect(mocks.forget).not.toHaveBeenCalled();
  expect(screen.getByText("Этот Steam Deck")).toBeTruthy();
});

it("confirms the selected token once, refreshes slots, and lets the user retry the country manually", async () => {
  const { props } = savedAccount();
  mocks.select.mockResolvedValueOnce({
    success: false,
    code: "PREMIUM_DEVICE_LIMIT",
  });
  fireEvent.click(await screen.findByText("Germany (DE)"));
  fireEvent.click(screen.getByText("Request configuration · DE"));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Active devices",
  );
  fireEvent.click(screen.getByText("Free a slot"));
  fireEvent.click(await screen.findByText("Unlink · 8e40a2"));
  expect(mocks.revoke).not.toHaveBeenCalled();
  let finish!: () => void;
  mocks.revoke.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = () =>
        resolve({
          ...devices,
          devices: [deck],
          subscription: { ...account, active_device_count: 6 },
        });
    }),
  );
  const submit = screen.getByText("Unlink device");
  fireEvent.click(submit);
  fireEvent.click(submit);
  expect(mocks.revoke).toHaveBeenCalledExactlyOnceWith(account.id, phone.token);
  expect(mocks.forget).not.toHaveBeenCalled();
  await act(async () => finish());
  expect(await screen.findByText("6 of 7")).toBeTruthy();
  expect(screen.queryByText(/Android 14/)).toBeNull();
  fireEvent.click(screen.getByText("Return to location · DE"));
  expect(mocks.select).toHaveBeenCalledTimes(1);
  expect(props.onImported).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Request configuration · DE"));
  await waitFor(() => expect(props.onImported).toHaveBeenCalledTimes(1));
  expect(mocks.select).toHaveBeenCalledTimes(2);
});

it.each([
  "PREMIUM_REQUEST_UNCERTAIN",
  "PREMIUM_DEVICE_CHANGED",
  "PREMIUM_DEVICE_PROTECTED",
  "rpc_error",
])(
  "invalidates device tokens after %s and requires an explicit refresh",
  async (code) => {
    savedAccount();
    if (code === "rpc_error")
      mocks.revoke.mockRejectedValue(new Error("PRIVATE"));
    else mocks.revoke.mockResolvedValue({ success: false, code });
    fireEvent.click(await screen.findByText("Active devices"));
    fireEvent.click(await screen.findByText("Unlink · 8e40a2"));
    fireEvent.click(screen.getByText("Unlink device"));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(
      code === "rpc_error" ? "PREMIUM_REQUEST_UNCERTAIN" : code,
    );
    expect(alert.textContent).not.toContain("PRIVATE");
    expect(screen.queryByText("Unlink · 8e40a2")).toBeNull();
    expect(mocks.devices).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByText("Refresh devices"));
    await screen.findByText("Unlink · 8e40a2");
    expect(mocks.devices).toHaveBeenCalledTimes(2);
    expect(mocks.revoke).toHaveBeenCalledTimes(1);
  },
);

it("does not reuse confirmation after hiding the Decky panel", async () => {
  const { props, rerender } = savedAccount();
  fireEvent.click(await screen.findByText("Active devices"));
  fireEvent.click(await screen.findByText("Unlink · 8e40a2"));
  mocks.visible.mockReturnValue(false);
  rerender(<PremiumPage {...props} />);
  mocks.visible.mockReturnValue(true);
  rerender(<PremiumPage {...props} />);
  expect(screen.queryByText("Unlink device")).toBeNull();
  expect(mocks.revoke).not.toHaveBeenCalled();
  expect(mocks.devices).toHaveBeenCalledTimes(1);
});
