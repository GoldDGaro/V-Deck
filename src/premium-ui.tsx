import {
  TextField,
  ButtonItem,
  PanelSection,
  PanelSectionRow,
} from "@decky/ui";
import { FileSelectionType, openFilePicker } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import {
  premiumForget,
  premiumFavorite,
  premiumImport,
  premiumLocations,
  premiumSelect,
  premiumSubscriptions,
} from "./api";
import { BackPanel } from "./back-panel";
import { pickerRpcPaths } from "./import-flow";
import type { PremiumResponse, PremiumSubscription } from "./types";

export function PremiumPage({
  language,
  onBack,
  onImported,
  initialFile,
  initialId,
  disconnected = true,
}: {
  language: "ru" | "en";
  onBack: () => void;
  onImported: () => Promise<void>;
  initialId?: string | null;
  disconnected?: boolean;
  initialFile?: [string, string];
}): React.ReactElement {
  const [selectedFile, setSelectedFile] = useState(initialFile);
  const ru = language === "ru";
  const [subscriptions, setSubscriptions] = useState<PremiumSubscription[]>([]);
  const [selected, setSelected] = useState<PremiumSubscription | null>(null);
  const [query, setQuery] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const check = (response: PremiumResponse) => {
    if (!response.success) {
      const code = /^PREMIUM_[A-Z_]+$/.test(response.code)
        ? response.code
        : "PREMIUM_OPERATION_FAILED";
      throw new Error(code);
    }
    return response;
  };
  useEffect(() => {
    let active = true;
    void premiumSubscriptions()
      .then((response) => {
        check(response);
        if (active) {
          const items = response.subscriptions ?? [];
          setSubscriptions((old) => (old.length ? old : items));
          setSelected(
            (old) => old ?? items.find((s) => s.id === initialId) ?? null,
          );
        }
      })
      .catch(() => {
        if (active) setError("PREMIUM_LIST_FAILED");
      });
    return () => {
      active = false;
    };
  }, [initialId]);
  const run = async (operation: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      await operation();
    } catch (reason: unknown) {
      if (reason !== "User canceled") {
        const message = reason instanceof Error ? reason.message : "";
        setError(
          /^PREMIUM_[A-Z_]+$/.test(message)
            ? message
            : "PREMIUM_FRONTEND_FAILED",
        );
      }
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };
  const update = (response: PremiumResponse) => {
    const item = check(response).subscription;
    if (!item) throw new Error("PREMIUM_RESPONSE_INVALID");
    setSelected(item);
    setSubscriptions((old) => old.map((s) => (s.id === item.id ? item : s)));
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
    if (confirm) setConfirm(null);
    else onBack();
  };
  const content = (
    <PanelSection title="Amnezia Premium">
      {busy && (
        <PanelSectionRow>
          <div role="status">
            {ru
              ? "Получение данных Premium… Проверка резервных шлюзов может занять до 45 секунд."
              : "Fetching Premium data… Checking fallback gateways may take up to 45 seconds."}
          </div>
        </PanelSectionRow>
      )}
      {error && (
        <PanelSectionRow>
          <div role="alert">
            {ru ? "Не удалось выполнить операцию" : "Operation failed"}: {error}
            {error === "PREMIUM_REQUEST_UNCERTAIN" && (
              <div>
                {ru
                  ? "Запрос отправлен, но ответ не получен. Автоматический повтор отключён, чтобы не выпускать конфигурацию повторно."
                  : "The request was sent but no response arrived. Automatic replay is disabled to avoid issuing the configuration twice."}
              </div>
            )}
          </div>
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <div style={{ fontSize: 12 }}>
          {ru
            ? "Импортируйте файл ключа подписки .vpn. Выбор страны получает конфигурацию из API и использует слот устройства. Для смены страны сначала выключите VPN. Затем включите профиль в главном списке."
            : "Import the subscription key .vpn file. Selecting a country obtains a configuration from the API and uses a device slot. Disconnect VPN before changing country. Then enable the profile in the main list."}
        </div>
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          disabled={busy}
          onClick={() =>
            void run(async () => {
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
              const response = check(await premiumImport(...paths));
              if (!response.subscription)
                throw new Error("PREMIUM_RESPONSE_INVALID");
              setQuery("");
              setConfirm(null);
              setSelectedFile(undefined);
              setSelected(response.subscription);
              setSubscriptions((previous) => [
                ...previous.filter(
                  (item) => item.id !== response.subscription!.id,
                ),
                response.subscription!,
              ]);
            })
          }
        >
          {selectedFile
            ? ru
              ? "Импортировать выбранную подписку"
              : "Import selected subscription"
            : ru
              ? "Импортировать подписку .vpn"
              : "Import subscription .vpn"}
        </ButtonItem>
      </PanelSectionRow>
      {subscriptions.map((subscription, index) => (
        <PanelSectionRow key={subscription.id}>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() => {
              setSelected(subscription);
              setConfirm(null);
              setQuery("");
            }}
          >{`${ru ? "Подписка" : "Subscription"} ${index + 1}${subscription.country ? " · " + subscription.country : ""}${selected?.id === subscription.id ? " ✓" : ""}`}</ButtonItem>
        </PanelSectionRow>
      ))}
      {selected && (
        <>
          {selected.expires_at && (
            <PanelSectionRow>
              <div>
                {ru ? "Обновление конфигурации" : "Configuration refresh"} ·{" "}
                {new Date(selected.expires_at).toLocaleString(language)}
              </div>
            </PanelSectionRow>
          )}
          {!disconnected && (
            <PanelSectionRow>
              <div>
                {ru
                  ? "Для изменения страны или удаления подписки выключите VPN."
                  : "Turn VPN off to change location or remove this subscription."}
              </div>
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  setConfirm(null);
                  update(await premiumLocations(selected.id));
                })
              }
            >
              {ru ? "Обновить страны через API" : "Refresh countries via API"}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={!disconnected || busy}
              onClick={() => setConfirm("forget")}
            >
              {ru ? "Удалить подписку с Deck" : "Remove subscription from Deck"}
            </ButtonItem>
          </PanelSectionRow>
          {confirm === "forget" && (
            <>
              <PanelSectionRow>
                <div>
                  {ru
                    ? "Удалить ключ и профиль с этого устройства? Подписка у провайдера сохранится."
                    : "Delete the local key and profile? Your provider subscription stays active."}
                </div>
              </PanelSectionRow>
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  disabled={busy || !disconnected}
                  onClick={() =>
                    void run(async () => {
                      check(await premiumForget(selected.id));
                      await onImported();
                    })
                  }
                >
                  {ru ? "Удалить ключ и профиль" : "Delete key and profile"}
                </ButtonItem>
              </PanelSectionRow>
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  disabled={busy}
                  onClick={() => setConfirm(null)}
                >
                  {ru ? "Отмена" : "Cancel"}
                </ButtonItem>
              </PanelSectionRow>
            </>
          )}
          <PanelSectionRow>
            <TextField
              label={ru ? "Найти страну" : "Search countries"}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setConfirm(null);
              }}
            />
          </PanelSectionRow>
          {countries?.map(({ name, code }) => {
            const sample = selected.latencies?.[code];
            return (
              <div key={code}>
                <PanelSectionRow>
                  <ButtonItem
                    layout="below"
                    disabled={busy}
                    onClick={() => setConfirm(confirm === code ? null : code)}
                  >
                    {favorite(code) ? "★ " : ""}
                    {name} ({code}){code === selected.country ? " ✓" : ""}
                  </ButtonItem>
                </PanelSectionRow>
                {confirm === code && (
                  <>
                    {sample && (
                      <PanelSectionRow>
                        <div>
                          {ru ? "Прошлый замер" : "Last sample"} · {sample.ms}{" "}
                          ms · {new Date(sample.at).toLocaleString(language)}
                        </div>
                      </PanelSectionRow>
                    )}
                    <PanelSectionRow>
                      <ButtonItem
                        layout="below"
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
                      </ButtonItem>
                    </PanelSectionRow>
                    <PanelSectionRow>
                      <div>
                        {ru
                          ? "Новый запрос к провайдеру может занять слот устройства."
                          : "A new provider request may use a device slot."}
                      </div>
                    </PanelSectionRow>
                    <PanelSectionRow>
                      <ButtonItem
                        layout="below"
                        disabled={busy || !disconnected}
                        onClick={() =>
                          void run(async () => {
                            check(await premiumSelect(selected.id, code));
                            await onImported();
                          })
                        }
                      >
                        {ru
                          ? "Запросить конфигурацию"
                          : "Request configuration"}{" "}
                        · {code}
                      </ButtonItem>
                    </PanelSectionRow>
                  </>
                )}
              </div>
            );
          })}
        </>
      )}
      <PanelSectionRow>
        <ButtonItem layout="below" disabled={busy} onClick={back}>
          {ru ? "Назад" : "Back"}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
  return (
    <BackPanel language={language} busy={busy} onBack={back}>
      {content}
    </BackPanel>
  );
}
