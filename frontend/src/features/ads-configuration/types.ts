export type ProviderCategory = "META" | "AI" | "MESSAGING" | "ANALYTICS" | "CUSTOM";
export type ProviderAuthMethod = "BEARER_HEADER" | "QUERY_PARAM" | "CUSTOM_HEADER" | "NONE";
export type ProviderStatus = "ACTIVE" | "UNTESTED" | "FAILED" | "RATE_LIMITED" | "DISABLED";
export type ProviderVariableType = "TOKEN" | "API_KEY" | "PASSWORD" | "ID" | "CONFIG";
export type ProviderVariableStatus = "ACTIVE" | "FAILED" | "ROTATED";
export type RotationStatus = "ROTATED" | "FAILED";
export type NoyauSeverity = "CRITICAL" | "WARNING" | "INFO";

export interface ProviderVariable {
  id: number;
  provider_id: number;
  var_key: string;
  var_type: ProviderVariableType;
  description: string | null;
  last4: string;
  masked_value: string;
  is_secret: boolean;
  status: ProviderVariableStatus;
  created_at: string;
  updated_at: string;
}

export interface Provider {
  id: number;
  slug: string;
  name: string;
  category: ProviderCategory;
  description: string | null;
  job: string | null;
  base_url: string | null;
  test_endpoint: string | null;
  auth_method: ProviderAuthMethod;
  auth_param_name: string | null;
  auth_var_key: string | null;
  status: ProviderStatus;
  enabled: boolean;
  last_tested_at: string | null;
  last_test_status: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
  variables: ProviderVariable[];
  capabilities: string[];
}

export interface ProviderDraft {
  slug: string;
  name: string;
  category: ProviderCategory;
  description: string;
  job: string;
  base_url: string;
  test_endpoint: string;
  auth_method: ProviderAuthMethod;
  auth_param_name: string;
  auth_var_key: string;
  enabled: boolean;
}

export interface ProviderPresetVariable {
  key: string;
  label: string;
  description: string;
  is_secret: boolean;
  required: boolean;
  default_value?: string;
  placeholder: string;
}

export interface ProviderPreset {
  slug: string;
  name: string;
  category: ProviderCategory;
  base_url: string;
  test_endpoint: string;
  auth_method: ProviderAuthMethod;
  auth_param_name: string;
  auth_var_key: string;
  variables: ProviderPresetVariable[];
}

export interface ConnectionPresetField {
  key: string;
  label: string;
  required?: boolean;
  secret?: boolean;
  advanced?: boolean;
  input_type?: "text" | "url" | "select";
  placeholder?: string;
  description?: string;
  helper?: string;
  default_value?: string;
  var_key?: string;
  var_type?: ProviderVariableType;
  options?: Array<{ value: string; label: string; base_url?: string }>;
}

export interface ConnectionPreset {
  id: string;
  family: "META" | "AI" | "CUSTOM";
  title: string;
  description: string;
  icon: string;
  icon_type?: "solid" | "brands";
  base_url: string;
  test_endpoint: string;
  auth_method: ProviderAuthMethod;
  auth_param_name: string;
  auth_var_key: string;
  fields: ConnectionPresetField[];
}

export interface ProviderVariableDraft {
  var_key: string;
  var_type: ProviderVariableType;
  value: string;
  is_secret: boolean;
  description: string;
  var_name?: string;
  placeholder?: string;
  status?: ProviderVariableStatus;
}

export interface ProviderHistoryEntry {
  id: number;
  provider_id: number;
  var_key: string | null;
  action: "CREATED" | "UPDATED" | "DELETED" | "TEST_PASS" | "TEST_FAIL" | "ENV_IMPORT" | "ROTATED";
  status: string | null;
  summary: string | null;
  error_detail: string | null;
  previous_status: string | null;
  changed_by: string | null;
  created_at: string;
}

export interface NoyauEvent {
  id: number;
  provider_id: number | null;
  provider_slug: string;
  var_key: string | null;
  source_layer: string;
  event_type: "ERROR" | "RATE_LIMIT" | "BAN_RISK" | "ROTATED" | "TEST_PASS" | "TEST_FAIL" | "INFO";
  severity: NoyauSeverity;
  error_code: string | null;
  message: string;
  created_at: string;
}

export interface NoyauSummary {
  total_providers: number;
  active_providers: number;
  failed_providers: number;
  rate_limited_providers: number;
  disabled_providers: number;
  critical_events: number;
  warning_events: number;
}

export interface RotateVariableDraft {
  new_value: string;
  reason: string;
  mark_old_status: RotationStatus;
  error_detail?: string;
}

export interface TrafficProviderSummary {
  provider_key: string;
  enabled: boolean;
  outbound_today: number;
  inbound_today: number;
  last_hour_outbound: number;
  errors_today: number;
  avg_latency_ms: number;
  max_per_minute: number;
  max_per_hour: number;
  circuit_open: boolean;
  consecutive_failures: number;
}

export interface TrafficLogEntry {
  id: number;
  provider_key: string;
  account_or_session: string | null;
  direction: "OUTBOUND" | "INBOUND";
  operation: string;
  http_status: number | null;
  latency_ms: number | null;
  success: boolean;
  error_code: string | null;
  error_summary: string | null;
  created_at: string;
}
