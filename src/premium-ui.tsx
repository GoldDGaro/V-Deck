import {
  ButtonItem,
  PanelSection,
  PanelSectionRow,
  TextField,
} from "@decky/ui";
import {
  FileSelectionType,
  openFilePicker,
  useQuickAccessVisible,
} from "@decky/api";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  premiumDevices,
  premiumFavorite,
  premiumForget,
  premiumImport,
  premiumLocations,
  premiumRevokeDevice,
  premiumSelect,
  premiumSubscriptions,
} from "./api";
import { BackPanel } from "./back-panel";
import { t, type Language } from "./i18n";
import { pickerRpcPaths } from "./import-flow";
import { cardStyle, PanelAlert } from "./panel-ui";
import {
  AccountCard,
  canRevoke,
  DeviceCard,
  premiumError,
} from "./premium-account";
import type {
  PremiumDevice,
  PremiumResponse,
  PremiumSubscription,
} from "./types";

const usePanelVisible = useQuickAccessVisible ?? (() => true);

function Action({
  children,
  disabled,
  onClick,
}: {
  children: ReactNode;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <PanelSectionRow>
      <ButtonItem layout="below" disabled={disabled} onClick={onClick}>
        {children}
      </ButtonItem>
    </PanelSectionRow>
  );
}

class PremiumError extends Error {}

function check(response: PremiumResponse) {
  if (!response.success) {
    throw new PremiumError(
      /^PREMIUM_[A-Z_]{1,50}$/.test(response.code)
        ? response.code
        : "PREMIUM_OPERATION_FAILED",
    );
  }
  return response;
}

export function PremiumPage({
  language,
  onBack,
  onImported,
  initialFile,
  initialId,
  disconnected = true,
}: {
  language: Language;
  onBack: () => void;
  onImported: () => Promise<void>;
  initialId?: string | null;
  disconnected?: boolean;
  initialFile?: [string, string];
}): React.ReactElement {
  const [selectedFile, setSelectedFile] = useState(initialFile);
  const ru = language === "ru";
  const [subscriptions, setSubscriptions] = useState<PremiumSubscription[]>([]);
  const [selectedId, setSelectedId] = useState(initialId);
  const selected = subscriptions.find((s) => s.id === selectedId);
  const [query, setQuery] = useState("");
  const [country, setCountry] = useState<string>();
  const [forget, setForget] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [devices, setDevices] = useState<PremiumDevice[] | null>(null);
  const [target, setTarget] = useState<PremiumDevice | null>(null);
  const [released, setReleased] = useState(false);
  const inFlight = useRef(false);
  const visible = usePanelVisible() !== false;

  useEffect(() => {
    let active = true;
    void premiumSubscriptions()
      .then((response) => {
        check(response);
        if (!active) return;
        const items = response.subscriptions ?? [];
        // An import may finish before the initial local read.
        setSubscriptions((old) => [
          ...old,
          ...items.filter((item) => !old.some((s) => s.id === item.id)),
        ]);
      })
      .catch(() => {
        if (active) setError("PREMIUM_LIST_FAILED");
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    // Reopening the panel must never resume an old destructive confirmation.
    if (!visible) {
      setTarget(null);
      setForget(false);
      setDevices(null);
    }
  }, [visible]);

  const replace = (item: PremiumSubscription) =>
    setSubscriptions((old) => old.map((s) => (s.id === item.id ? item : s)));

  const run = async (operation: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    setReleased(false);
    try {
      await operation();
    } catch (reason: unknown) {
      if (reason !== "User canceled") {
        const code =
          reason instanceof PremiumError
            ? reason.message
            : "PREMIUM_FRONTEND_FAILED";
        setError(code);
        if (selected) {
          const cached = { ...selected, account_stale: true };
          if (
            code === "PREMIUM_SUBSCRIPTION_EXPIRED" &&
            cached.subscription_status !== "expired"
          ) {
            cached.subscription_status = "expired";
            cached.subscription_end_date = null;
          }
          replace(cached);
        }
      }
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const update = (response: PremiumResponse) => {
    const item = check(response).subscription;
    if (!item || item.id !== selected?.id)
      throw new PremiumError("PREMIUM_RESPONSE_INVALID");
    replace(item);
  };

  const open = (id?: string) => {
    setSelectedId(id);
    setQuery("");
    setCountry(undefined);
    setError("");
    setReleased(false);
  };

  const importFile = async () => {
    const paths =
      selectedFile ??
      pickerRpcPaths(
        await openFilePicker(
          FileSelectionType.FILE,
          "/home/deck/Downloads",
          true,
          true,
          undefined,
          ["vpn"],
          false,
          false,
        ),
      );
    const item = check(await premiumImport(...paths)).subscription;
    if (!item) throw new PremiumError("PREMIUM_RESPONSE_INVALID");
    setSelectedFile(undefined);
    setSubscriptions((old) => [...old.filter((s) => s.id !== item.id), item]);
    open(item.id);
  };

  const refresh = async () => {
    if (!selected) return;
    update(await premiumLocations(selected.id));
  };

  const loadDevices = async (remove?: PremiumDevice) => {
    if (
      !selected ||
      (remove && (!canRevoke(remove) || !devices?.includes(remove) || !visible))
    )
      return;
    // Discard tokens before sending the request. A failure always requires a fresh list.
    setTarget(null);
    setDevices([]);
    try {
      const response = check(
        remove
          ? await premiumRevokeDevice(selected.id, remove.token)
          : await premiumDevices(selected.id),
      );
      const list = response.devices;
      if (!Array.isArray(list) || response.subscription?.id !== selected.id)
        throw new PremiumError(
          remove ? "PREMIUM_REQUEST_UNCERTAIN" : "PREMIUM_DEVICES_UNAVAILABLE",
        );
      update(response);
      setDevices((current) => (current ? list : null));
      setReleased(Boolean(remove));
    } catch (reason: unknown) {
      if (
        remove &&
        (!(reason instanceof PremiumError) ||
          reason.message === "PREMIUM_OPERATION_FAILED")
      )
        throw new PremiumError("PREMIUM_REQUEST_UNCERTAIN");
      throw reason;
    }
  };

  const favorite = (code: string) =>
    selected?.favorites?.includes(code) ?? false;
  const countries = selected?.locations
    .filter((l) =>
      (l.name + " " + l.code)
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
    )
    .sort((a, b) => Number(favorite(b.code)) - Number(favorite(a.code)));

  const back = () => {
    if (target) setTarget(null);
    else if (devices) {
      setDevices(null);
      setError("");
    } else if (forget) setForget(false);
    else if (country) setCountry(undefined);
    else if (selected && !initialId) open();
    else onBack();
  };

  const feedback = (
    <>
      {busy && (
        <PanelSectionRow>
          <div role="status">
            {ru
              ? "Запрос к Amnezia… Проверка одного шлюза может занять до 45 секунд."
              : "Contacting Amnezia… A gateway check may take up to 45 seconds."}
          </div>
        </PanelSectionRow>
      )}
      {error && (
        <PanelAlert message={premiumError(language, error) + "\n" + error} />
      )}
    </>
  );

  const page = (
    title: string,
    body: ReactNode,
    backTitle = t(language, "back"),
  ) => (
    <BackPanel key={title} language={language} busy={busy} onBack={back}>
      <PanelSection title={title}>
        {feedback}
        {body}
        <Action disabled={busy} onClick={back}>
          {backTitle}
        </Action>
      </PanelSection>
    </BackPanel>
  );

  if (!selected)
    return page(
      "Amnezia Premium",
      <>
        {!selectedFile &&
          subscriptions.map((subscription, index) => (
            <Action
              key={subscription.id}
              disabled={busy}
              onClick={() => open(subscription.id)}
            >
              {`${ru ? "Подписка" : "Subscription"} ${index + 1}${subscription.country ? " · " + subscription.country.toUpperCase() : ""}`}
            </Action>
          ))}
        <PanelSectionRow>
          <div style={{ fontSize: 13 }}>
            {ru
              ? "Выберите файл ключа подписки .vpn. V-Deck запросит у Amnezia данные подписки и список стран."
              : "Choose your .vpn subscription key. V-Deck will request subscription details and locations from Amnezia."}
          </div>
        </PanelSectionRow>
        <Action disabled={busy} onClick={() => void run(importFile)}>
          {selectedFile
            ? ru
              ? "Импортировать выбранную подписку"
              : "Import selected subscription"
            : ru
              ? "Импортировать подписку .vpn"
              : "Import subscription .vpn"}
        </Action>
      </>,
    );

  if (target)
    return (
      <BackPanel key="unlink" language={language} busy={busy} onBack={back}>
        <PanelSection
          title={ru ? "Отключить устройство?" : "Unlink this device?"}
        >
          <DeviceCard device={target} language={language} busy={busy} />
          <PanelSectionRow>
            <div>
              {ru
                ? "Amnezia отзовёт конфигурацию этого устройства. Его VPN может отключиться. Если ключ подписки остался на устройстве, оно сможет занять место снова."
                : "Amnezia will revoke this device’s configuration. Its VPN may disconnect. With the subscription key it can reconnect and use a slot again."}
            </div>
          </PanelSectionRow>
          <Action disabled={busy} onClick={back}>
            {t(language, "cancel")}
          </Action>
          <Action
            disabled={busy || !visible || !canRevoke(target)}
            onClick={() => void run(() => loadDevices(target))}
          >
            {ru ? "Отключить устройство" : "Unlink device"}
          </Action>
        </PanelSection>
      </BackPanel>
    );

  const summary = (
    <AccountCard
      subscription={selected}
      language={language}
      showLimitHint={!devices}
    />
  );
  const devicesTitle = ru ? "Активные устройства" : "Active devices";

  if (devices)
    return page(
      devicesTitle,
      <>
        {summary}
        {released && (
          <PanelSectionRow>
            <div role="status" style={{ ...cardStyle, color: "#71e5bc" }}>
              {ru
                ? "Конфигурация отозвана. При необходимости повторите выбор страны."
                : "Device unlinked. You can request a location again."}
            </div>
          </PanelSectionRow>
        )}
        {country && (
          <Action disabled={busy} onClick={back}>
            {ru ? "Вернуться к выбору" : "Return to location"} · {country}
          </Action>
        )}
        <Action disabled={busy} onClick={() => void run(() => loadDevices())}>
          {ru ? "Обновить список" : "Refresh devices"}
        </Action>
        {!busy && !error && (
          <>
            <PanelSectionRow>
              <div style={{ fontSize: 13 }}>
                {ru
                  ? "Здесь показаны выданные конфигурации. Устройства могут быть не в сети."
                  : "Listed devices hold a configuration and may be offline."}
                {(selected.active_device_count ?? 0) > devices.length &&
                  (ru
                    ? " Место могут занимать и отдельные файлы. Проверьте личный кабинет Amnezia."
                    : " Separate configuration files may also use slots. Check the Amnezia dashboard.")}
              </div>
            </PanelSectionRow>
            {!devices.length && (
              <PanelSectionRow>
                <div>
                  {ru
                    ? "Нет устройств для отображения."
                    : "No devices to show."}
                </div>
              </PanelSectionRow>
            )}
            {devices.map((device, index) => (
              <DeviceCard
                key={index}
                language={language}
                busy={busy}
                device={device}
                onChoose={
                  selected.account_stale
                    ? undefined
                    : () => {
                        setReleased(false);
                        setTarget(device);
                      }
                }
              />
            ))}
          </>
        )}
      </>,
    );

  if (forget)
    return page(
      ru ? "Удалить подписку с Deck?" : "Remove subscription from Deck?",
      <>
        <PanelSectionRow>
          <div>
            {ru
              ? "На этом Deck удалятся ключ и профиль. Это не отменит подписку и не освободит место у Amnezia. Для управления местами откройте «Активные устройства»."
              : "Removing the local key and profile does not cancel the subscription or free a slot. To manage slots, use Active devices."}
          </div>
        </PanelSectionRow>
        <Action
          disabled={busy || !disconnected}
          onClick={() =>
            void run(async () => {
              check(await premiumForget(selected.id));
              await onImported();
            })
          }
        >
          {ru ? "Удалить ключ и профиль" : "Delete key and profile"}
        </Action>
      </>,
      t(language, "cancel"),
    );

  return page(
    (ru ? "Подписка Premium" : "Premium subscription") +
      " " +
      (subscriptions.indexOf(selected) + 1),
    <>
      {summary}
      <Action disabled={busy} onClick={() => void run(() => loadDevices())}>
        {devicesTitle}
      </Action>
      <Action disabled={busy} onClick={() => void run(refresh)}>
        {ru ? "Обновить данные" : "Refresh account"}
      </Action>
      {!disconnected && (
        <PanelSectionRow>
          <div>
            {ru
              ? "Для смены страны или удаления подписки с Deck выключите VPN."
              : "Disconnect before changing location or removing the local subscription."}
          </div>
        </PanelSectionRow>
      )}
      {released && (
        <PanelSectionRow>
          <div role="status">
            {ru ? "Конфигурация отозвана." : "Device unlinked."}
          </div>
        </PanelSectionRow>
      )}
      {selected.locations.length > 0 && (
        <PanelSectionRow>
          <TextField
            label={ru ? "Найти страну" : "Search countries"}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setCountry(undefined);
            }}
          />
        </PanelSectionRow>
      )}
      {!countries?.length && (
        <PanelSectionRow>
          <div>
            {query
              ? ru
                ? "Страна не найдена"
                : "No match"
              : ru
                ? "Нет доступных стран AmneziaWG. Обновите данные."
                : "No AmneziaWG locations. Refresh the account."}
          </div>
        </PanelSectionRow>
      )}
      {countries?.map(({ name, code }) => {
        const sample = selected.latencies?.[code];
        return (
          <div key={code}>
            <Action
              disabled={busy}
              onClick={() => setCountry(country === code ? undefined : code)}
            >
              {favorite(code) ? "★ " : ""}
              {name} ({code}){code === selected.country ? " ✓" : ""}
            </Action>
            {country === code && (
              <>
                {sample && (
                  <PanelSectionRow>
                    <div>
                      {ru ? "Прошлый замер" : "Last sample"} · {sample.ms} ms ·{" "}
                      {new Date(sample.at).toLocaleString(language)}
                    </div>
                  </PanelSectionRow>
                )}
                {code === selected.country && selected.expires_at && (
                  <PanelSectionRow>
                    <div>
                      {ru ? "Обновление конфигурации" : "Configuration refresh"}{" "}
                      · {new Date(selected.expires_at).toLocaleString(language)}
                    </div>
                  </PanelSectionRow>
                )}
                <Action
                  disabled={busy}
                  onClick={() =>
                    void run(async () =>
                      update(
                        await premiumFavorite(
                          selected.id,
                          code,
                          !favorite(code),
                        ),
                      ),
                    )
                  }
                >
                  {favorite(code)
                    ? ru
                      ? "Убрать из избранного"
                      : "Remove favorite"
                    : ru
                      ? "В избранное"
                      : "Add favorite"}
                </Action>
                <PanelSectionRow>
                  <div>
                    {ru
                      ? "Новый запрос к провайдеру может занять место в подписке."
                      : "A new provider request may use a device slot."}
                  </div>
                </PanelSectionRow>
                {error === "PREMIUM_DEVICE_LIMIT" ? (
                  <Action
                    disabled={busy}
                    onClick={() => void run(() => loadDevices())}
                  >
                    {ru ? "Освободить место" : "Free a slot"}
                  </Action>
                ) : (
                  <Action
                    disabled={busy || !disconnected}
                    onClick={() =>
                      void run(async () => {
                        check(await premiumSelect(selected.id, code));
                        await onImported();
                      })
                    }
                  >
                    {ru ? "Запросить конфигурацию" : "Request configuration"} ·{" "}
                    {code}
                  </Action>
                )}
              </>
            )}
          </div>
        );
      })}
      <Action
        disabled={busy || !disconnected}
        onClick={() => {
          setError("");
          setForget(true);
        }}
      >
        {ru ? "Удалить подписку с Deck" : "Remove subscription from Deck"}
      </Action>
    </>,
  );
}
