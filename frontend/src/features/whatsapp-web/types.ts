export type WhatsAppSessionStatus =
  | "CONNECTED"
  | "DISCONNECTED"
  | "LOGGED_OUT"
  | "QR_READY"
  | "STARTING"
  | "ERROR"
  | string;

export interface WhatsAppSession {
  session_id: string;
  status: WhatsAppSessionStatus;
  qr: string | null;
  last_error: string | null;
}

export type WhatsAppSessionsResponse = WhatsAppSession[];

export interface WhatsAppSessionRequest {
  session_id: string;
}

export interface WhatsAppCustomer {
  phone_number: string;
  extracted_name: string | null;
  last_product: string | null;
  last_intent: string | null;
  last_tone: string | null;
  anomaly_flag: boolean;
  total_messages: number;
}

export type WhatsAppCustomersResponse = WhatsAppCustomer[];

export interface WhatsAppMessage {
  id: number | string;
  direction: "INBOUND" | "OUTBOUND";
  text: string;
  message_timestamp: string;
  extracted_product?: string | null;
  extracted_intent?: string | null;
  extracted_tone?: string | null;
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
  phone_number: string;
}

export interface WhatsAppApproveDraftRequest {
  draft: string;
}

export interface WhatsAppSendMessageRequest {
  phone_number: string;
  message: string;
}

export interface WhatsAppActionResponse {
  success: boolean;
  message?: string;
}
