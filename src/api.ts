import { callable } from "@decky/api";
import type {
  DiagnosticsResponse,
  ExternalIpResponse,
  ImportValidation,
  PremiumResponse,
  Protocol,
  RpcResponse,
  SnapshotResponse,
  UpdateResponse,
} from "./types";

export const favoriteConnection = callable<[string, boolean], RpcResponse>(
  "favorite_connection",
);
export const premiumFavorite = callable<
  [string, string, boolean],
  PremiumResponse
>("premium_favorite");
export const premiumForget = callable<[string], PremiumResponse>(
  "premium_forget",
);
export const getSnapshot = callable<[], SnapshotResponse>("get_snapshot");
export const setUpdatePrereleases = callable<[enabled: boolean], RpcResponse>(
  "set_update_prereleases",
);
export const checkUpdate = callable<[], UpdateResponse>("check_update");
export const getUpdateStatus = callable<[], UpdateResponse>(
  "get_update_status",
);
export const downloadUpdate = callable<
  [version: string, sha256: string],
  UpdateResponse
>("download_update");
export const cancelUpdate = callable<[], RpcResponse>("cancel_update");
export const prepareUpdate = callable<
  [version: string, sha256: string, disconnectId: string, startedAt: string],
  UpdateResponse
>("prepare_update");
export const premiumSubscriptions = callable<[], PremiumResponse>(
  "premium_subscriptions",
);
export const premiumImport = callable<
  [path: string, realpath: string],
  PremiumResponse
>("premium_import");
export const premiumLocations = callable<[id: string], PremiumResponse>(
  "premium_locations",
);
export const premiumDevices = callable<[id: string], PremiumResponse>(
  "premium_devices",
);
export const premiumRevokeDevice = callable<
  [id: string, token: string],
  PremiumResponse
>("premium_revoke_device");
export const premiumSelect = callable<
  [id: string, country: string],
  PremiumResponse
>("premium_select");
export const logImportEvent = callable<
  [event: string, details: Record<string, string | number | boolean>],
  RpcResponse
>("log_import_event");
export const validateImport = callable<
  [protocol: Protocol | "auto", path: string, realpath: string],
  ImportValidation
>("validate_import");
export const importConnection = callable<
  [
    protocol: Protocol,
    path: string,
    name: string,
    username: string,
    password: string,
    passphrase: string,
  ],
  RpcResponse
>("import_connection");
export const connect = callable<[connectionId: string], RpcResponse>("connect");
export const retryRecovery = callable<[connectionId: string], RpcResponse>(
  "retry_recovery",
);
export const disconnect = callable<[pendingCleanupOnly?: boolean], RpcResponse>(
  "disconnect",
);
export const renameConnection = callable<
  [connectionId: string, name: string],
  RpcResponse
>("rename_connection");
export const deleteConnection = callable<[connectionId: string], RpcResponse>(
  "delete_connection",
);
export const saveCredentials = callable<
  [
    connectionId: string,
    username: string,
    password: string,
    passphrase: string,
  ],
  RpcResponse
>("save_credentials");
export const updateSettings = callable<
  [
    autoConnect: boolean,
    killSwitch: boolean,
    language: string,
    warningSeen: boolean,
    notifications?: string,
  ],
  RpcResponse
>("update_settings");
export const getDiagnostics = callable<
  [connectionId: string],
  DiagnosticsResponse
>("get_diagnostics");
export const checkExternalIp = callable<[], ExternalIpResponse>(
  "check_external_ip",
);
export const exportDiagnostics = callable<
  [connectionId: string, deckyVersion: string],
  RpcResponse
>("export_diagnostics");
