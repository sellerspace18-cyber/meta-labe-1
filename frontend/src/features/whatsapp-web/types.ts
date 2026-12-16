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

export interface WhatsAppSessionsResponse {
  sessions: WhatsAppSession[];
}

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

export interface WhatsAppCustomersResponse {
  customers: WhatsAppCustomer[];
}

export interface WhatsAppMessage {
  id: number | string;
  direction: "INBOUND" | "OUTBOUND";
  body: string | null;
  created_at: string;
  analysis_tags?: string[] | null;
  last_product?: string | null;
  last_intent?: string | null;
  last_tone?: string | null;
}

export interface WhatsAppDraft {
  id: number | string;
  original_draft: string | null;
}

export interface WhatsAppThreadResponse {
  customer: WhatsAppCustomer;
  messages: WhatsAppMessage[];
  pending_draft: WhatsAppDraft | null;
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
