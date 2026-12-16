import { API_BASE, baseRequest } from "@/services/api";
import type {
  WhatsAppActionResponse,
  WhatsAppAnalyzeRequest,
  WhatsAppApproveDraftRequest,
  WhatsAppCustomerProfile,
  WhatsAppCustomersResponse,
  WhatsAppSendMessageRequest,
  WhatsAppSession,
  WhatsAppSessionRequest,
  WhatsAppSessionsResponse,
  WhatsAppThreadResponse,
  WhatsAppUpdateCustomerProfileRequest,
} from "./types";

export function fetchWhatsAppSessions(): Promise<WhatsAppSessionsResponse> {
  return baseRequest<unknown>("/api/whatsapp-web/sessions").then((value) =>
    Array.isArray(value) ? value as WhatsAppSessionsResponse : [],
  );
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

export function logoutWhatsAppSession(payload: WhatsAppSessionRequest): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(payload.session_id)}/logout`,
    { method: "POST" },
  );
}

export function updateWhatsAppSession(
  sessionId: string,
  displayName: string | null,
): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(
    `/api/whatsapp-web/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ display_name: displayName }),
    },
  );
}

export function fetchWhatsAppCustomers(sessionId: string): Promise<WhatsAppCustomersResponse> {
  return baseRequest<unknown>(
    `/api/whatsapp-web/customers?session_id=${encodeURIComponent(sessionId)}`,
  ).then((value) =>
    Array.isArray(value) ? value as WhatsAppCustomersResponse : [],
  );
}

export const listCustomers = fetchWhatsAppCustomers;

export function fetchWhatsAppThread(
  sessionId: string,
  phoneNumber: string,
): Promise<WhatsAppThreadResponse> {
  return baseRequest<WhatsAppThreadResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}/thread?session_id=${encodeURIComponent(sessionId)}`,
  ).then((value) => ({
    ...value,
    messages: Array.isArray(value.messages) ? value.messages : [],
    drafts: Array.isArray(value.drafts) ? value.drafts : [],
  }));
}

export const getCustomerThread = fetchWhatsAppThread;

export function sendWhatsAppMedia(
  sessionId: string,
  phoneNumber: string,
  file: File,
  caption?: string,
): Promise<WhatsAppActionResponse> {
  const form = new FormData();
  form.set("session_id", sessionId);
  form.set("phone_number", phoneNumber);
  form.set("media_type", file.type.startsWith("audio/") ? "audio" : "image");
  if (caption) form.set("caption", caption);
  form.set("file", file);
  return baseRequest<WhatsAppActionResponse>(
    "/api/whatsapp-web/messages/send-media",
    { method: "POST", body: form },
  );
}

export function whatsappMediaUrl(filename: string): string {
  return `${API_BASE}/api/whatsapp-web/media/${encodeURIComponent(filename)}`;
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
