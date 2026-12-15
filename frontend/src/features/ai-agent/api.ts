import { baseRequest } from "@/services/api";
import type { ChatResponse } from "./types";

export const aiAgentApi = {
  chat: (message: string, accountId?: string) =>
    baseRequest<ChatResponse>("/api/ai-agent/chat", {
      method: "POST",
      body: JSON.stringify({ message, account_id: accountId || null }),
    }),
  accounts: () =>
    baseRequest<{ accounts: Array<{ account_id: string; name: string }> }>("/api/accounts"),
};
