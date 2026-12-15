export type MessagingPlatform = "WHATSAPP" | "FACEBOOK" | "INSTAGRAM";
export type MessagingDirection = "INBOUND" | "OUTBOUND";
export type MessagingChannelStatus = "ACTIVE" | "UNTESTED" | "FAILED";
export type MessagingMessageStatus = "RECEIVED" | "SENT" | "FAILED";

export interface MessagingChannel {
  id: number;
  provider_id: number | null;
  platform: MessagingPlatform;
  external_account_id: string | null;
  phone_number_id: string | null;
  display_name: string | null;
  status: MessagingChannelStatus;
  raw_json: unknown;
  created_at: string;
  updated_at: string;
}

export interface VerifyChannelRequest {
  platform: MessagingPlatform;
  external_account_id?: string;
  phone_number_id?: string;
  display_name?: string;
}

export interface MessagingMessage {
  id: number;
  channel_id: number | null;
  platform: MessagingPlatform;
  direction: MessagingDirection;
  external_message_id: string | null;
  sender_id: string | null;
  recipient_id: string | null;
  message_type: string | null;
  body: string | null;
  status: MessagingMessageStatus;
  raw_json: unknown;
  created_at: string;
}

export interface FetchMessagesParams {
  channelId?: number;
  direction?: MessagingDirection;
  platform?: MessagingPlatform;
  limit?: number;
}

export interface SendMessageRequest {
  platform: MessagingPlatform;
  recipient_id?: string;
  to_number?: string;
  text?: string;
  message?: string;
  template_name?: string;
  language_code?: string;
  channel_id?: number;
}

export interface SendMessageResponse {
  channel_id: number | null;
  platform: MessagingPlatform;
  message_id: string | null;
  stored: boolean;
  result: Record<string, unknown>;
}
