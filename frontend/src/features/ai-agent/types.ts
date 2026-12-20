export interface ChatResponse {
  reply: string;
  mode: "mysql_summary" | "external_llm" | "deepseek";
  account_id: string | null;
  metrics_used: Record<string, unknown>;
  timestamp: string;
  model?: string | null;
  user_message_id?: number | null;
  assistant_message_id?: number | null;
}

export interface AccountOption {
  account_id: string;
  name: string;
}

export type AiChatMessageStatus = "SENT" | "RECEIVED" | "EDITED" | "FAILED";

export interface AiChatMessageResponse {
  id: number;
  provider_slug: string;
  model_name: string;
  role: "user" | "assistant" | "system";
  content: string;
  status: AiChatMessageStatus;
  error_detail: string | null;
  created_at: string;
  updated_at: string;
}

export interface AiChatMessage extends AiChatMessageResponse {
  model: string;
  is_edited: boolean;
}

export interface AiChatMessagesResponse {
  messages: AiChatMessageResponse[];
}

export interface AiChatMessages {
  messages: AiChatMessage[];
}

export interface SendAiChatPayload {
  message: string;
  account_id: string | null;
  provider_id: number | null;
}

export interface AiProviderOption {
  provider_id: number;
  slug: string;
  name: string;
  model: string;
  readiness: "ready" | "missing_secret";
  ready: boolean;
  message: string | null;
  legacy?: boolean;
}
