export type Protocol = "amneziawg" | "wireguard" | "openvpn" | "xray";
export type RuntimeStatus =
  | "DISCONNECTED"
  | "CONNECTING"
  | "CONNECTED"
  | "DISCONNECTING"
  | "RECOVERING"
  | "ERROR";

export interface Connection {
  id: string;
  display_name: string;
  protocol: Protocol;
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
  last_ping_ms: number | null;
  last_ping_at?: string | null;
  favorite?: boolean;
  source_format: string;
  requires_username_password: boolean;
  requires_key_passphrase: boolean;
  migration_source: string | null;
  import_error: string | null;
  premium_id?: string | null;
  premium_country?: string | null;
}

export interface PremiumDevice {
  token: string;
  os_version: string;
  country: string;
  last_downloaded: string | null;
  label: string;
  current: boolean;
  can_revoke: boolean;
}

export interface PremiumSubscription {
  id: string;
  subscription_status?: "active" | "expired" | "unknown";
  subscription_end_date?: string | null;
  active_device_count?: number | null;
  max_device_count?: number | null;
  account_checked_at?: string | null;
  account_stale?: boolean;
  // Lifetime of a VPN configuration, independent of the subscription.
  expires_at?: string | null;
  favorites?: string[] | null;
  latencies?: Record<string, { ms: number; at: string }> | null;
  locations: { code: string; name: string }[];
  country: string | null;
  connection_id: string | null;
}

export interface PremiumResponse extends RpcResponse {
  devices?: PremiumDevice[];
  subscriptions?: PremiumSubscription[];
  subscription?: PremiumSubscription;
}

export interface Settings {
  update_prereleases?: boolean;
  notifications?: "all" | "errors" | "off";
  desired_state: "ON" | "OFF";
  active_connection_id: string | null;
  last_active_connection_id: string | null;
  auto_connect: boolean;
  kill_switch: boolean;
  kill_switch_warning_seen: boolean;
  language: "automatic" | "ru" | "en";
}

export interface Runtime {
  state: RuntimeStatus;
  connection_id: string | null;
  interface: string | null;
  started_at: string | null;
  error_code: string | null;
  error_message: string | null;
  cleanup_items?: string[];
  can_reset_error?: boolean;
  firewall_active?: boolean;
  ipv6_guard?: boolean;
  ping_ms?: number;
  ping_at?: string;
  rx_bytes?: number;
  tx_bytes?: number;
  recovery_attempt: number;
  checking_network?: boolean;
  recovery_limit?: number;
  recovery_error_code?: string | null;
}

export interface ProfileEvent {
  id: string;
  connection_id: string;
  kind: string;
  at: string;
  code: string | null;
}

export interface Snapshot {
  managed?: boolean;
  version?: string;
  events?: ProfileEvent[];
  settings: Settings;
  runtime: Runtime;
  connections: Connection[];
  resolved_language: "ru" | "en";
  backend_versions: Record<string, string>;
}

export interface RpcResponse {
  success: boolean;
  code: string;
  message?: string;
  connection?: Connection;
  connections_count?: number;
  path?: string;
}

export type SnapshotResponse = RpcResponse & Snapshot;

export interface UpdateResponse extends RpcResponse {
  storage_area?: "managed" | "decky_cache" | "decky_plugin";
  needed_mib?: number;
  free_mib?: number;
  version?: string;
  prerelease?: boolean;
  sha256?: string;
  uri?: string;
  size?: number;
  downloading?: boolean;
  received?: number;
  installing?: boolean;
  failed_version?: string;
  updated_from?: string;
}

export interface ImportValidation extends RpcResponse {
  protocol?: Protocol;
  path: string;
  display_name: string;
  requires_username_password: boolean;
  requires_key_passphrase: boolean;
}

export interface DiagnosticCheck {
  status: "OK" | "WARNING" | "ERROR" | "NOT_APPLICABLE" | "UNKNOWN";
  detail: string;
}

export interface Diagnostics {
  external_ip_checks?: ExternalIpChecks;
  last_ping_ms?: number | null;
  last_ping_at?: string | null;
  overall: "NOT_APPLICABLE" | "OK" | "WARNING" | "ERROR";
  protocol: Protocol;
  checks: Record<string, DiagnosticCheck>;
  external_ip: string | null;
  ping_ms: number | null;
  session_seconds: number | null;
  rx_bytes: number;
  tx_bytes: number;
  interface: string | null;
  state: RuntimeStatus;
}

export interface DiagnosticsResponse extends RpcResponse {
  diagnostics: Diagnostics;
}

export interface ExternalIpSample {
  ip: string;
  family: "IPv4";
  provider: string;
  checked_at: string;
  vpn_state: RuntimeStatus;
  connection_id: string | null;
  connection_name: string | null;
}

export interface ExternalIpChecks {
  before: ExternalIpSample | null;
  after: ExternalIpSample | null;
}

export interface ExternalIpResponse extends RpcResponse {
  external_ip_checks: ExternalIpChecks;
}
