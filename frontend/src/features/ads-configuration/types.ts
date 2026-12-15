export type AccountType = "PRODUCTION" | "SANDBOX";
export type ConnectionStatus =
  | "ACTIVE"
  | "TOKEN_EXPIRED"
  | "PERMISSION_MISSING"
  | "RATE_LIMITED"
  | "BANNED_RISK"
  | "PAUSED";
export type EventSeverity = "INFO" | "WARNING" | "CRITICAL";
export type VaultCategory = "META" | "AI" | "APP";
export type VaultStatus = "ACTIVE" | "FAILED" | "ROTATED" | "REVOKED";

export interface Permission {
  permission: string;
  status: string;
}

export interface MetaConnection {
  id: number;
  token_name: string;
  business_name: string;
  account_id: string;
  account_type: AccountType;
  app_id: string;
  api_version: string;
  page_id: string;
  token_last4: string;
  has_token: boolean;
  has_app_secret: boolean;
  permissions_json: Permission[];
  token_expires_at: string | null;
  status: ConnectionStatus;
  rate_limit_per_hour: number;
  enabled: boolean;
  last_verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MetaConnectionHistory {
  id: number;
  connection_id: number;
  token_name: string;
  business_name: string;
  account_id: string;
  account_type: AccountType;
  app_id: string;
  api_version: string;
  token_last4: string;
  status: ConnectionStatus;
  change_reason: string | null;
  last_error: string | null;
  changed_by: string | null;
  has_app_secret: boolean;
  created_at: string;
}

export interface MetaEvent {
  id: number;
  account_id: string;
  event_type: string;
  severity: EventSeverity;
  meta_error_code: string | null;
  message: string;
  created_at: string;
}

export interface ConnectionDraft {
  token_name: string;
  business_name: string;
  account_id: string;
  account_type: AccountType;
  app_id: string;
  api_version: string;
  page_id: string;
  access_token: string;
  app_secret: string;
  rate_limit_per_hour: number;
  enabled: boolean;
  change_reason: string;
}

export type AIProviderName = "GEMINI" | "OPENAI" | "ANTHROPIC" | "OPENROUTER" | "CUSTOM";
export type AIConnectionStatus = "ACTIVE" | "FAILED" | "RATE_LIMITED" | "PAUSED";

export interface AIConnection {
  id: number;
  provider_name: AIProviderName;
  token_name: string;
  model_name: string;
  base_url: string | null;
  key_last4: string;
  has_api_key: boolean;
  status: AIConnectionStatus;
  enabled: boolean;
  is_default: boolean;
  last_verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AIConnectionHistory {
  id: number;
  connection_id: number;
  provider_name: AIProviderName;
  token_name: string;
  model_name: string;
  base_url: string | null;
  key_last4: string;
  status: AIConnectionStatus;
  change_reason: string | null;
  last_error: string | null;
  changed_by: string | null;
  created_at: string;
}

export interface AIConnectionDraft {
  provider_name: AIProviderName;
  token_name: string;
  model_name: string;
  base_url: string;
  api_key: string;
  is_default: boolean;
  enabled: boolean;
  change_reason: string;
}

export interface VaultItem {
  id: number;
  config_key: string;
  category: VaultCategory;
  value: string;
  last4: string;
  is_secret: boolean;
  status: VaultStatus;
  note: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface VaultHistoryItem {
  id: number;
  config_key: string;
  category: VaultCategory;
  value: string;
  last4: string;
  status: VaultStatus;
  change_reason: string | null;
  last_error: string | null;
  changed_by: string | null;
  created_at: string;
}

export interface VaultDraft {
  config_key: string;
  category: VaultCategory;
  value: string;
  is_secret: boolean;
  note: string;
  change_reason: string;
}
