import { baseRequest } from "@/services/api";
import type {
  FetchMessagesParams,
  MessagingChannel,
  MessagingDirection,
  MessagingMessage,
  SendMessageRequest,
  SendMessageResponse,
  VerifyChannelRequest,
} from "./types";

function queryString(values: Record<string, string | number | undefined>) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== "") params.set(key, String(value));
  });
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function fetchChannels() {
  return baseRequest<MessagingChannel[]>("/api/messaging/channels");
}

export function verifyChannels() {
  const request: VerifyChannelRequest = { platform: "WHATSAPP" };
  return baseRequest<MessagingChannel>("/api/messaging/channels/verify", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export async function fetchMessages(params: FetchMessagesParams = {}) {
  const messages = await baseRequest<MessagingMessage[]>(
    `/api/messaging/messages${queryString({
      channel_id: params.channelId,
      platform: params.platform,
      limit: params.limit,
    })}`,
  );
  const direction: MessagingDirection | undefined = params.direction;
  return direction
    ? messages.filter((message) => message.direction === direction)
    : messages;
}

export function sendMessage(payload: SendMessageRequest) {
  return baseRequest<SendMessageResponse>("/api/messaging/send", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
