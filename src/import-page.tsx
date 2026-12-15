import {
  ButtonItem,
  PanelSection,
  PanelSectionRow,
  TextField,
} from "@decky/ui";
import { FileSelectionType, openFilePicker, toaster } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import { importConnection, validateImport } from "./api";
import { displayRpcError, t, type Language, type TranslationKey } from "./i18n";
import { DisplayedRpcError } from "./rpc-error";
import {
  pickerRpcPaths,
  prepareImport,
  snapshotContainsConnection,
  validateImportResponse,
} from "./import-flow";
import { importErrorCode, importErrorKind, logImport } from "./import-log";
import { ImportDebugLog } from "./import-debug-log";
import { BackPanel } from "./back-panel";
import { cardStyle, PanelAlert } from "./panel-ui";
import { protocolLabel } from "./model";
import type {
  Protocol,
  ImportValidation,
  RpcResponse,
  Snapshot,
} from "./types";

function unexpectedImportError(
  language: Language,
  code:
    | "VALIDATE_IMPORT_RPC_FAILED"
    | "IMPORT_RPC_FAILED"
    | "IMPORT_NOT_VISIBLE"
    | "IMPORT_FRONTEND_FAILED"
    | "IMPORT_REFRESH_FAILED",
): string {
  return `${t(language, "importFailed")}\n${code}`;
}

export function ImportPage({
  language,
  notice,
  refresh,
  onBack,
  onPremium,
}: {
  language: Language;
  notice: string;
  refresh: () => Promise<Snapshot>;
  onBack: () => void;
  onPremium: (paths?: [string, string]) => void;
}) {
  const [committedId, setCommittedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const importInFlight = useRef(false);
  const pickerInFlight = useRef(false);
  const [error, setError] = useState("");
  const [protocol, setProtocol] = useState<Protocol>("amneziawg");
  const [filePath, setFilePath] = useState("");
  const [validation, setValidation] = useState<ImportValidation | null>(null);
  const [name, setName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [passphrase, setPassphrase] = useState("");
  useEffect(() => {
    if (validation)
      logImport("import form rendered", {
        protocol,
        filePathPresent: Boolean(filePath),
        namePresent: Boolean(name.trim()),
        validationPresent: Boolean(validation),
        busy,
      });
  }, [protocol, filePath, name, validation, busy]);

  const importToast = (message: string, critical = false) => {
    try {
      toaster.toast({
        title: critical ? t(language, "importFailed") : "V-Deck",
        body: message,
        critical,
      });
    } catch (reason: unknown) {
      logImport("toast failed", { errorKind: importErrorKind(reason) });
    }
  };

  const checkImportResponse = (
    response: RpcResponse,
    heading: TranslationKey = "importFailed",
  ) => {
    if (!response.success)
      throw new DisplayedRpcError(
        displayRpcError(
          language,
          { code: importErrorCode(response.code) },
          heading,
        ),
      );
  };

  const beginImport = async (choice: Protocol | "auto") => {
    if (pickerInFlight.current || importInFlight.current) return;
    pickerInFlight.current = true;
    setBusy(true);
    const nextProtocol = choice === "auto" ? undefined : choice;
    setError("");
    logImport("protocol selected", { protocol: nextProtocol });
    const extensionsByProtocol = {
      amneziawg: ["conf", "vpn"],
      wireguard: ["conf"],
      openvpn: ["ovpn"],
      xray: ["json", "txt", "conf", "vless"],
    };
    const extensions = nextProtocol
      ? extensionsByProtocol[nextProtocol]
      : [...new Set(Object.values(extensionsByProtocol).flat())];
    let validationReturned = false;
    try {
      const picked = await openFilePicker(
        FileSelectionType.FILE,
        "/home/deck/Downloads",
        true,
        true,
        undefined,
        extensions,
        false,
        false,
      );
      const [pickedPath, pickedRealpath] = pickerRpcPaths(picked);
      logImport("file selected", {
        protocol: nextProtocol,
        filePathPresent: Boolean(pickedPath || pickedRealpath),
      });
      logImport("validate_import started", { protocol: nextProtocol });
      const checked = await validateImport(choice, pickedPath, pickedRealpath);
      validationReturned = true;
      if (!checked.success && checked.code === "PREMIUM_IMPORT_REQUIRED") {
        onPremium([pickedPath, pickedRealpath]);
        return;
      }
      checkImportResponse(checked, "validationFailed");
      validateImportResponse(checked);
      logImport("validate_import succeeded", { protocol: nextProtocol });
      const detected = nextProtocol ?? checked.protocol;
      if (!detected || !Object.keys(extensionsByProtocol).includes(detected))
        throw new Error("INVALID_IMPORT_PROTOCOL");
      setProtocol(detected);
      setFilePath(checked.path);
      setValidation(checked);
      setName(checked.display_name);
      setUsername("");
      setPassword("");
      setPassphrase("");
    } catch (reason: unknown) {
      if (reason === "User canceled") {
        logImport("file picker cancelled");
        return;
      }
      const code = validationReturned
        ? "IMPORT_FRONTEND_FAILED"
        : "VALIDATE_IMPORT_RPC_FAILED";
      logImport("validate_import failed", {
        protocol: nextProtocol,
        stage: "validation",
        code,
        errorKind: importErrorKind(reason),
      });
      const message =
        reason instanceof DisplayedRpcError
          ? reason.message
          : unexpectedImportError(language, code);
      setError(message);
      importToast(message, true);
    } finally {
      pickerInFlight.current = false;
      setBusy(false);
    }
  };

  const importSelected = async () => {
    if (importInFlight.current) {
      logImport("import blocked", { busy: true, rpcStarted: true });
      return;
    }
    let stage: "preflight" | "rpc" | "refresh" | "complete" = "preflight";
    let rpcReturned = false;
    try {
      logImport("importSelected entered", {
        protocol,
        filePathPresent: Boolean(filePath),
        namePresent: Boolean(name?.trim()),
        validationPresent: Boolean(validation),
        busy,
        rpcStarted: false,
      });
      importInFlight.current = true;
      setBusy(true);
      setError("");
      let id = committedId;
      if (!id) {
        const importName = prepareImport(protocol, filePath, name, validation);
        stage = "rpc";
        logImport("RPC import_connection starting", {
          protocol,
          rpcStarted: true,
        });
        const response = await importConnection(
          protocol,
          filePath,
          importName,
          username,
          password,
          passphrase,
        );
        rpcReturned = true;
        logImport(
          response.success
            ? "RPC import_connection returned success"
            : "RPC import_connection returned failure",
          {
            protocol,
            code: importErrorCode(response.code),
            rpcStarted: true,
          },
        );
        checkImportResponse(response);
        if (!response.connection?.id) {
          throw new DisplayedRpcError(
            unexpectedImportError(language, "IMPORT_RPC_FAILED"),
          );
        }
        id = response.connection.id;
        setCommittedId(id);
        setUsername("");
        setPassword("");
        setPassphrase("");
      }
      stage = "refresh";
      logImport("refresh after import started", { protocol, rpcStarted: true });
      const refreshed = await refresh();
      logImport("fresh snapshot", {
        connections: refreshed.connections.length,
        rpcStarted: true,
      });
      if (!snapshotContainsConnection(refreshed, id)) {
        throw new DisplayedRpcError(
          unexpectedImportError(language, "IMPORT_NOT_VISIBLE"),
        );
      }
      stage = "complete";
      onBack();
      logImport("import completed", { protocol, rpcStarted: true });
      importToast(t(language, "imported"));
    } catch (reason: unknown) {
      if (stage === "rpc" && !rpcReturned)
        logImport("RPC import_connection returned failure", {
          protocol,
          code: "IMPORT_RPC_FAILED",
          errorKind: importErrorKind(reason),
          rpcStarted: true,
        });
      const code =
        stage === "preflight"
          ? "IMPORT_FRONTEND_FAILED"
          : stage === "refresh"
            ? "IMPORT_REFRESH_FAILED"
            : "IMPORT_RPC_FAILED";
      logImport("import failed", {
        protocol,
        stage,
        code,
        errorKind: importErrorKind(reason),
        rpcStarted: stage !== "preflight",
      });
      const message =
        reason instanceof DisplayedRpcError
          ? reason.message
          : unexpectedImportError(language, code);
      setError(message);
      importToast(message, true);
    } finally {
      importInFlight.current = false;
      setBusy(false);
    }
  };

  const errorView = (
    <PanelAlert message={[notice, error].filter(Boolean).join("\n")} />
  );
  if (!validation) {
    return (
      <BackPanel language={language} busy={busy} onBack={onBack}>
        <PanelSection title={t(language, "addVpn")}>
          {errorView}
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() => void beginImport("auto")}
            >
              {t(language, "chooseFile")}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() => onPremium()}
            >
              Amnezia Premium
            </ButtonItem>
          </PanelSectionRow>
          {(["amneziawg", "wireguard", "openvpn", "xray"] as Protocol[]).map(
            (item) => (
              <PanelSectionRow key={item}>
                <ButtonItem
                  layout="below"
                  disabled={busy}
                  onClick={() => void beginImport(item)}
                >
                  {protocolLabel(item)}
                </ButtonItem>
              </PanelSectionRow>
            ),
          )}
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={onBack}>
              {t(language, "back")}
            </ButtonItem>
          </PanelSectionRow>
          <ImportDebugLog language={language} />
        </PanelSection>
      </BackPanel>
    );
  }

  const cancel = () => {
    if (committedId) return onBack();
    setValidation(null);
    setError("");
    setPassword("");
    setPassphrase("");
    setUsername("");
  };
  return (
    <BackPanel language={language} busy={busy} onBack={cancel}>
      <PanelSection
        title={`${t(language, "import")} · ${protocolLabel(protocol)}`}
      >
        {errorView}
        <PanelSectionRow>
          <div style={{ ...cardStyle, overflowWrap: "anywhere" }}>
            {filePath}
          </div>
        </PanelSectionRow>
        {!committedId && (
          <>
            <PanelSectionRow>
              <TextField
                label={t(language, "connectionName")}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </PanelSectionRow>
            {validation?.requires_username_password ? (
              <>
                <PanelSectionRow>
                  <TextField
                    label={t(language, "username")}
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                  />
                </PanelSectionRow>
                <PanelSectionRow>
                  <TextField
                    label={t(language, "password")}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    bIsPassword
                  />
                </PanelSectionRow>
              </>
            ) : null}
            {validation?.requires_key_passphrase ? (
              <PanelSectionRow>
                <TextField
                  label={t(language, "passphrase")}
                  value={passphrase}
                  onChange={(event) => setPassphrase(event.target.value)}
                  bIsPassword
                />
              </PanelSectionRow>
            ) : null}
          </>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy || !name.trim()}
            onClick={() => {
              logImport("import button pressed");
              void importSelected();
            }}
          >
            {t(language, committedId ? "showImported" : "import")}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          {busy
            ? t(language, "importWorking")
            : !name.trim()
              ? t(language, "importNameRequired")
              : null}
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={cancel}>
            {t(language, "cancel")}
          </ButtonItem>
        </PanelSectionRow>
        <ImportDebugLog language={language} />
      </PanelSection>
    </BackPanel>
  );
}
