export type AccountType = "PRODUCTION" | "SANDBOX";
export type ConnectionStatus =
  | "ACTIVE"
  | "TOKEN_EXPIRED"
  | "PERMISSION_MISSING"
  | "RATE_LIMITED"
  | "BANNED_RISK"
  | "PAUSED";
export type EventSeverity = "INFO" | "WARNING" | "CRITICAL";

export interface Permission {
  permission: string;
  status: string;
}

export interface MetaConnection {
  id: number;
  business_name: string;
  account_id: string;
  account_type: AccountType;
  app_id: string;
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
  business_name: string;
  account_id: string;
  account_type: AccountType;
  app_id: string;
  page_id: string;
  access_token: string;
  app_secret: string;
  rate_limit_per_hour: number;
  enabled: boolean;
}
