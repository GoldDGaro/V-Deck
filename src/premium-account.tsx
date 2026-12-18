import { ButtonItem, PanelSectionRow } from "@decky/ui";
import { type Language, rpcErrorMessage } from "./i18n";
import { cardStyle, rowStyle } from "./panel-ui";
import type { PremiumDevice, PremiumSubscription } from "./types";

const row = {
  ...rowStyle,
  justifyContent: "space-between",
  flexWrap: "wrap" as const,
};
const card = {
  ...cardStyle,
  fontSize: 13,
  lineHeight: "21px",
  overflowWrap: "anywhere" as const,
};

function date(
  value: string | null | undefined,
  language: Language,
  time = false,
) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  return new Date(value).toLocaleDateString(language, {
    year: "numeric",
    month: "short",
    day: "numeric",
    ...(time ? { hour: "2-digit", minute: "2-digit" } : {}),
    ...(/^\d{4}-\d{2}-\d{2}$/.test(value) ? { timeZone: "UTC" } : {}),
  });
}

export function AccountCard({
  subscription,
  language,
  showLimitHint,
}: {
  subscription: PremiumSubscription;
  language: Language;
  showLimitHint: boolean;
}) {
  const ru = language === "ru";
  const {
    subscription_status: status,
    subscription_end_date,
    account_checked_at,
    active_device_count: count,
    max_device_count: max,
  } = subscription;
  const cached = subscription.account_stale;
  const full = count != null && max != null && max > 0 && count >= max;
  const active = status === "active";
  const expired = status === "expired";
  const color = cached
    ? "#ffce77"
    : active
      ? "#71e5bc"
      : expired
        ? "#ff9d9d"
        : "#b4c7d6";
  return (
    <PanelSectionRow>
      <div style={{ ...card, borderLeft: "3px solid " + color }}>
        <div style={row}>
          <strong>{ru ? "Статус подписки" : "Subscription"}</strong>
          <strong style={{ color }}>
            {active
              ? ru
                ? "Активна"
                : "Active"
              : expired
                ? ru
                  ? "Истекла"
                  : "Expired"
                : ru
                  ? "Нет данных"
                  : "Unknown"}
          </strong>
        </div>
        <div style={row}>
          <span>{ru ? "Действительна до" : "Valid until"}</span>
          <span>{date(subscription_end_date, language)}</span>
        </div>
        <div style={row}>
          <span>{ru ? "Занято мест" : "Slots used"}</span>
          <strong style={{ color: full ? "#ffce77" : undefined }}>
            {count ?? "—"} {ru ? "из" : "of"} {max ?? "—"}
          </strong>
        </div>
        <div
          style={{
            fontSize: 12,
            lineHeight: "17px",
            color: cached ? "#ffce77" : "#b4c7d6",
            marginTop: 4,
          }}
        >
          {account_checked_at ? (
            <>
              {cached
                ? ru
                  ? "Сохранено"
                  : "Cached"
                : ru
                  ? "Проверено"
                  : "Checked"}{" "}
              · {date(account_checked_at, language, true)}
            </>
          ) : ru ? (
            "Обновите данные подписки."
          ) : (
            "Refresh subscription details."
          )}
          {cached && account_checked_at && (
            <div>
              {ru ? "Данные могли измениться." : "Details may have changed."}
            </div>
          )}
        </div>
        {full && !cached && !expired && showLimitHint && (
          <div style={{ color: "#ffce77", marginTop: 4 }}>
            {ru
              ? "Для нового устройства освободите место в списке активных устройств."
              : "To add a new device, free a slot in Active devices."}
          </div>
        )}
      </div>
    </PanelSectionRow>
  );
}

export function canRevoke(device: PremiumDevice) {
  return (
    device.current === false &&
    device.can_revoke === true &&
    /^[a-f0-9]{32}$/.test(device.token)
  );
}

export function DeviceCard({
  device,
  language,
  onChoose,
  busy,
}: {
  device: PremiumDevice;
  language: Language;
  onChoose?: () => void;
  busy: boolean;
}) {
  const ru = language === "ru";
  const { os_version, country, last_downloaded, label, current } = device;
  return (
    <>
      <PanelSectionRow>
        <div style={card}>
          <div style={row}>
            <strong>
              {os_version || (ru ? "Устройство" : "Device")}
              {label && " · " + label}
            </strong>
            <span>{country.toUpperCase()}</span>
          </div>
          {current && (
            <strong style={{ color: "#71e5bc" }}>
              {ru ? "Этот Steam Deck" : "This Steam Deck"}
            </strong>
          )}
          <div style={{ ...row, color: "#b4c7d6" }}>
            <span>{ru ? "Выдача профиля" : "Profile fetched"}</span>
            <span>{date(last_downloaded, language, true)}</span>
          </div>
          {!current && !canRevoke(device) && (
            <div>
              {ru ? "Отключение недоступно" : "Cannot unlink this device"}
            </div>
          )}
        </div>
      </PanelSectionRow>
      {onChoose && canRevoke(device) && (
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={onChoose}>
            {ru ? "Отключить" : "Unlink"} · {label || os_version}
          </ButtonItem>
        </PanelSectionRow>
      )}
    </>
  );
}

export function premiumError(language: Language, code: string): string {
  const ru = language === "ru";
  switch (code) {
    case "PREMIUM_DEVICE_CHANGED":
      return ru
        ? "Список устройств изменился. Обновите его и выберите устройство заново."
        : "The devices changed. Refresh the list and choose the device again.";
    case "PREMIUM_DEVICE_PROTECTED":
      return ru
        ? "Это устройство защищено. Выберите другое."
        : "This device is protected. Select another one.";
    case "PREMIUM_DEVICES_UNAVAILABLE":
      return ru
        ? "Amnezia не предоставила список устройств. Повторите проверку позже."
        : "Amnezia did not return a device list. Check again later.";
    case "PREMIUM_AUTH_FAILED":
      return ru
        ? "Amnezia не приняла ключ. Проверьте ключ подписки."
        : "Amnezia rejected the key. Check your subscription key.";
    case "PREMIUM_SUBSCRIPTION_INVALID":
      return ru
        ? "Выберите ключ подписки Premium в файле .vpn."
        : "Select the Premium subscription key .vpn file.";
    case "PREMIUM_NO_AWG_LOCATIONS":
      return ru
        ? "У подписки сейчас нет доступных стран AmneziaWG."
        : "This subscription has no available AmneziaWG locations.";
    case "PREMIUM_NOT_FOUND":
    case "PREMIUM_LIST_FAILED":
      return ru
        ? "Не удалось открыть подписку. Откройте раздел Premium заново."
        : "Cannot load the subscription. Reopen Premium.";
    case "PREMIUM_NETWORK_FAILED":
    case "PREMIUM_HELPER_TIMEOUT":
      return ru
        ? "Нет ответа от Amnezia. Проверьте соединение."
        : "No reply from Amnezia. Check your connection.";
    case "PREMIUM_DISCONNECT_REQUIRED":
      return ru ? "Сначала отключите VPN." : "Disconnect the VPN first.";
    default:
      return rpcErrorMessage(language, code);
  }
}
