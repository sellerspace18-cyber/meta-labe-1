export type WhatsAppSessionStatus =
  | "CONNECTED"
  | "DISCONNECTED"
  | "LOGGED_OUT"
  | "BANNED"
  | "REPLACED"
  | "QR_READY"
  | "STARTING"
  | "ERROR"
  | string;

export interface WhatsAppSession {
  session_id: string;
  status: WhatsAppSessionStatus;
  qr: string | null;
  last_error: string | null;
  phone_number: string | null;
  display_name: string | null;
  admin_phone?: string | null;
  ai_system_prompt?: string | null;
  debounce_seconds?: number;
  ai_paused?: boolean;
  auto_reply_enabled?: boolean;
}

export type WhatsAppSessionsResponse = WhatsAppSession[];

export interface WhatsAppSessionRequest {
  session_id: string;
}

export interface WhatsAppDeleteSessionResponse {
  deleted: boolean;
  session_id: string;
  deleted_messages: number;
  deleted_drafts: number;
  bridge_disconnected: boolean;
}

export interface WhatsAppCustomerProfile {
  session_id: string;
  phone_number: string;
  extracted_name: string | null;
  display_name?: string | null;
  avatar_url?: string | null;
  last_message_preview?: string | null;
  last_message_at?: string | null;
  unread_count?: number;
  last_product: string | null;
  last_intent: string | null;
  last_tone: string | null;
  anomaly_flag: boolean;
  anomaly_reason: string | null;
  ai_paused?: boolean;
  last_session_id?: string | null;
  total_messages: number;
  pending_drafts_count: number | null;
}

export type WhatsAppCustomer = WhatsAppCustomerProfile;

export type WhatsAppCustomersResponse = WhatsAppCustomer[];

export interface WhatsAppMessage {
  id: number | string;
  direction: "INBOUND" | "OUTBOUND";
  text: string;
  message_type?: "text" | "image" | "video" | "audio" | "document";
  media_filename?: string | null;
  media_mime?: string | null;
  message_timestamp: string;
  extracted_product?: string | null;
  extracted_intent?: string | null;
  extracted_tone?: string | null;
  button_reply?: { title?: string | null; text?: string | null } | null;
  list_reply?: { title?: string | null; text?: string | null } | null;
  interactive_reply?: string | {
    button_reply?: { title?: string | null; text?: string | null } | null;
    list_reply?: { title?: string | null; text?: string | null } | null;
    text?: string | null;
  } | null;
}

export interface WhatsAppDraft {
  id: number | string;
  original_draft: string | null;
  edited_draft?: string | null;
  status: string;
}

export interface WhatsAppThreadResponse {
  customer: WhatsAppCustomer;
  messages: WhatsAppMessage[];
  drafts: WhatsAppDraft[];
}

export interface WhatsAppAnalyzeRequest {
  session_id: string;
  phone_number: string;
}

export interface WhatsAppApproveDraftRequest {
  draft: string;
}

export interface WhatsAppSendMessageRequest {
  phone_number: string;
  message: string;
}

export interface WhatsAppUpdateCustomerProfileRequest {
  extracted_name?: string | null;
  last_product?: string | null;
  last_intent?: string | null;
  last_tone?: string | null;
  anomaly_flag?: boolean;
  anomaly_reason?: string | null;
}

export interface WhatsAppActionResponse {
  success: boolean;
  message?: string;
}
