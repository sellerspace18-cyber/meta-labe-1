import { API_BASE, baseRequest } from "@/services/api";
import type {
  WhatsAppActionResponse,
  WhatsAppAnalyzeRequest,
  WhatsAppApproveDraftRequest,
  WhatsAppCustomerProfile,
  WhatsAppCustomersResponse,
  WhatsAppDeleteSessionResponse,
  WhatsAppSendMessageRequest,
  WhatsAppSession,
  WhatsAppSessionRequest,
  WhatsAppSessionsResponse,
  WhatsAppThreadResponse,
  WhatsAppUpdateCustomerProfileRequest,
} from "./types";

export function fetchWhatsAppSessions(): Promise<WhatsAppSessionsResponse> {
  return baseRequest<unknown>("/api/whatsapp-web/sessions").then((value) => {
    if (!Array.isArray(value)) throw new Error("WhatsApp sessions returned an unexpected response.");
    return value.filter((session): session is WhatsAppSession =>
      typeof session?.session_id === "string" && typeof session?.status === "string",
    );
  });
}
export const listSessions = fetchWhatsAppSessions;

export function startWhatsAppSession(payload: WhatsAppSessionRequest): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(payload.session_id)}/start`,
    { method: "POST" },
  );
}

export function fetchWhatsAppSessionStatus(sessionId: string): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}/status`,
  );
}

export interface WhatsAppAutoReplyTrace {
  incoming_timestamp: string | null;
  step: string;
  status: string;
  reason: string | null;
  updated_at: string | null;
  steps?: Array<{ step: string; status: string; reason: string | null; updated_at: string }>;
}

export function fetchWhatsAppAutoReplyTrace(sessionId: string): Promise<WhatsAppAutoReplyTrace> {
  return baseRequest<WhatsAppAutoReplyTrace>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}/auto-reply-trace`,
  );
}

export function logoutWhatsAppSession(payload: WhatsAppSessionRequest): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(payload.session_id)}/logout`,
    { method: "POST" },
  );
}

export function updateWhatsAppSession(
  sessionId: string,
  displayName: string | null,
  adminPhone?: string | null,
  settings?: {
    auto_reply_enabled?: boolean;
    ai_system_prompt?: string | null;
    debounce_seconds?: number;
  },
): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({
        display_name: displayName,
        ...(adminPhone !== undefined ? { admin_phone: adminPhone } : {}),
        ...(settings ?? {}),
      }),
    },
  );
}

export function deleteWhatsAppSession(
  sessionId: string,
  deleteMessages: boolean,
): Promise<WhatsAppDeleteSessionResponse> {
  return baseRequest<WhatsAppDeleteSessionResponse>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}?delete_messages=${deleteMessages}`,
    { method: "DELETE" },
  );
}

export function fetchWhatsAppCustomers(sessionId: string): Promise<WhatsAppCustomersResponse> {
  return baseRequest<unknown>(
    `/api/whatsapp-web/customers?session_id=${encodeURIComponent(sessionId)}`,
  ).then((value) => {
    if (!Array.isArray(value)) throw new Error("WhatsApp conversations returned an unexpected response.");
    return value.filter((customer): customer is WhatsAppCustomerProfile =>
      typeof customer?.session_id === "string"
      && customer.session_id === sessionId
      && typeof customer.phone_number === "string",
    );
  });
}

export const listCustomers = fetchWhatsAppCustomers;

export function fetchWhatsAppThread(
  sessionId: string,
  phoneNumber: string,
): Promise<WhatsAppThreadResponse> {
  return baseRequest<unknown>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}/thread?session_id=${encodeURIComponent(sessionId)}`,
  ).then((value) => {
    if (typeof value !== "object" || value === null || Array.isArray(value)) {
      throw new Error("WhatsApp conversation returned an unexpected response.");
    }
    const thread = value as Partial<WhatsAppThreadResponse>;
    if (
      !thread.customer
      || thread.customer.session_id !== sessionId
      || thread.customer.phone_number !== phoneNumber
      || !Array.isArray(thread.messages)
      || !Array.isArray(thread.drafts)
    ) {
      throw new Error("WhatsApp conversation response did not match the selected number and customer.");
    }
    return {
      customer: thread.customer,
      messages: thread.messages,
      drafts: thread.drafts,
    };
  });
}

export const getCustomerThread = fetchWhatsAppThread;

export function sendWhatsAppMedia(
  sessionId: string,
  phoneNumber: string,
  file: File,
  caption?: string,
): Promise<WhatsAppActionResponse> {
  const maxMediaBytes = 16 * 1024 * 1024;
  if (file.size > maxMediaBytes) {
    return Promise.reject(new Error("Media file is too large (max 16 MB)."));
  }
  const form = new FormData();
  form.set("session_id", sessionId);
  form.set("phone_number", phoneNumber);
  const mediaType = file.type.startsWith("video/")
    ? "video"
    : file.type.startsWith("audio/")
      ? "audio"
      : file.type.startsWith("image/")
        ? "image"
        : "document";
  form.set("media_type", mediaType);
  if (caption) form.set("caption", caption);
  form.set("file", file);
  return baseRequest<WhatsAppActionResponse>(
    "/api/whatsapp-web/messages/send-media",
    { method: "POST", body: form },
  );
}

export function whatsappMediaUrl(filename: string, sessionId?: string): string {
  const sessionQuery = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return `${API_BASE}/api/whatsapp-web/media/${encodeURIComponent(filename)}${sessionQuery}`;
}

export function updateCustomerProfile(
  sessionId: string,
  phoneNumber: string,
  payload: WhatsAppUpdateCustomerProfileRequest,
): Promise<WhatsAppCustomerProfile> {
  return baseRequest<WhatsAppCustomerProfile>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}?session_id=${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function deleteCustomerThread(
  sessionId: string,
  phoneNumber: string,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}?session_id=${encodeURIComponent(sessionId)}`,
    { method: "DELETE" },
  );
}

export function deleteMessage(
  sessionId: string,
  messageId: number | string,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/messages/${encodeURIComponent(String(messageId))}?session_id=${encodeURIComponent(sessionId)}`,
    { method: "DELETE" },
  );
}

export function analyzeWhatsAppCustomer(payload: WhatsAppAnalyzeRequest): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(payload.phone_number)}/analyze?session_id=${encodeURIComponent(payload.session_id)}`,
    { method: "POST" },
  );
}

export function approveWhatsAppDraft(
  draftId: number | string,
  payload: WhatsAppApproveDraftRequest,
  sessionId: string,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/drafts/${encodeURIComponent(String(draftId))}/approve`,
    {
      method: "POST",
      body: JSON.stringify({ edited_text: payload.draft, session_id: sessionId }),
    },
  );
}

export function discardWhatsAppDraft(
  draftId: number | string,
  sessionId: string,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/drafts/${encodeURIComponent(String(draftId))}/discard?session_id=${encodeURIComponent(sessionId)}`,
    { method: "POST" },
  );
}

export function sendWhatsAppMessage(
  sessionId: string,
  payload: WhatsAppSendMessageRequest,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>("/api/whatsapp-web/messages/send", {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      phone_number: payload.phone_number,
      text: payload.message,
    }),
  });
}

export function pauseWhatsAppAI(
  sessionId: string,
  phoneNumber: string,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}/ai/pause?session_id=${encodeURIComponent(sessionId)}`,
    { method: "POST" },
  );
}

export function resumeWhatsAppAI(
  sessionId: string,
  phoneNumber: string,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}/ai/resume?session_id=${encodeURIComponent(sessionId)}`,
    { method: "POST" },
  );
}

export function pauseWhatsAppSessionAI(sessionId: string): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}/ai/pause`,
    { method: "POST" },
  );
}

export function resumeWhatsAppSessionAI(sessionId: string): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}/ai/resume`,
    { method: "POST" },
  );
}

export interface WhatsAppQuickReply {
  id: number;
  title: string;
  body: string;
}

export function fetchWhatsAppQuickReplies(): Promise<WhatsAppQuickReply[]> {
  return baseRequest<WhatsAppQuickReply[]>("/api/whatsapp-web/quick-replies");
}

export function createWhatsAppQuickReply(title: string, body: string): Promise<WhatsAppQuickReply> {
  return baseRequest<WhatsAppQuickReply>("/api/whatsapp-web/quick-replies", {
    method: "POST",
    body: JSON.stringify({ title, body }),
  });
}

export function deleteWhatsAppQuickReply(replyId: number): Promise<{ deleted: boolean }> {
  return baseRequest<{ deleted: boolean }>(
    `/api/whatsapp-web/quick-replies/${encodeURIComponent(String(replyId))}`,
    { method: "DELETE" },
  );
}

export function updateWhatsAppQuickReply(
  replyId: number,
  title: string,
  body: string,
): Promise<WhatsAppQuickReply> {
  return baseRequest<WhatsAppQuickReply>(
    `/api/whatsapp-web/quick-replies/${encodeURIComponent(String(replyId))}`,
    {
      method: "PATCH",
      body: JSON.stringify({ title, body }),
    },
  );
}

export interface WhatsAppAISocketStatus {
  configured: boolean;
  connected: boolean;
  provider: string | null;
  preset: string | null;
  slug: string | null;
  reason?: string;
}

export function fetchWhatsAppAISocketStatus(): Promise<WhatsAppAISocketStatus> {
  return baseRequest<WhatsAppAISocketStatus>("/api/whatsapp-web/ai/socket-status");
}

export interface WhatsAppBulkRecipient {
  phone_number: string;
  name?: string;
  status: "Pending" | "Sent" | "Failed";
  reason?: string | null;
}

export interface WhatsAppBulkJob {
  id: string;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "CANCELLED";
  recipients: WhatsAppBulkRecipient[];
  delay_min: number;
  delay_max: number;
}

export function createWhatsAppBulkSend(payload: {
  session_id: string;
  recipients: string[];
  text: string;
  delay_min: number;
  delay_max: number;
}): Promise<WhatsAppBulkJob> {
  return baseRequest<WhatsAppBulkJob>("/api/whatsapp-web/bulk-send", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchWhatsAppBulkSend(jobId: string): Promise<WhatsAppBulkJob> {
  return baseRequest<WhatsAppBulkJob>(
    `/api/whatsapp-web/bulk-send/${encodeURIComponent(jobId)}`,
  );
}

export function cancelWhatsAppBulkSend(jobId: string): Promise<WhatsAppBulkJob> {
  return baseRequest<WhatsAppBulkJob>(
    `/api/whatsapp-web/bulk-send/${encodeURIComponent(jobId)}/cancel`,
    { method: "POST" },
  );
}
