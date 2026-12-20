import { baseRequest } from "@/services/api";
import type {
  AiChatMessage,
  AiChatMessageResponse,
  AiChatMessages,
  AiChatMessagesResponse,
  AccountOption,
  AiProviderOption,
  ChatResponse,
  SendAiChatPayload,
} from "./types";

function mapMessage(message: AiChatMessageResponse): AiChatMessage {
  return {
    ...message,
    model: message.model_name,
    is_edited: message.status === "EDITED",
  };
}

export async function fetchAiMessages(): Promise<AiChatMessages> {
  const result = await baseRequest<AiChatMessagesResponse>("/api/ai-agent/messages");
  return { messages: result.messages.map(mapMessage) };
}

export function fetchAiProviders(): Promise<{ providers: AiProviderOption[] }> {
  return baseRequest<{ providers: AiProviderOption[] }>("/api/ai-connections/available");
}

export function sendAiChat(payload: SendAiChatPayload): Promise<ChatResponse> {
  return baseRequest<ChatResponse>("/api/ai-agent/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateAiMessage(
  messageId: number,
  content: string,
): Promise<AiChatMessage> {
  const result = await baseRequest<AiChatMessageResponse>(
    `/api/ai-agent/messages/${messageId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ content }),
    },
  );
  return mapMessage(result);
}

export function deleteAiMessage(messageId: number): Promise<{ deleted: boolean }> {
  return baseRequest<{ deleted: boolean }>(`/api/ai-agent/messages/${messageId}`, {
    method: "DELETE",
  });
}

export function fetchAiAccounts(): Promise<{ accounts: AccountOption[] }> {
  return baseRequest<Record<string, unknown>[]>(
    "/api/meta-hierarchy/ad-accounts?environment=production",
  ).then((records) => ({
    accounts: records.flatMap((record) => {
      const accountId = record.ad_account_id;
      if (typeof accountId !== "string" || !accountId) return [];
      return [{
        account_id: accountId,
        name: typeof record.name === "string" ? record.name : accountId,
      }];
    }),
  }));
}
