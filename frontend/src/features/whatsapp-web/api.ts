import { baseRequest } from "@/services/api";
import type {
  WhatsAppActionResponse,
  WhatsAppAnalyzeRequest,
  WhatsAppApproveDraftRequest,
  WhatsAppCustomersResponse,
  WhatsAppSendMessageRequest,
  WhatsAppSession,
  WhatsAppSessionRequest,
  WhatsAppSessionsResponse,
  WhatsAppThreadResponse,
} from "./types";

export function fetchWhatsAppSessions(): Promise<WhatsAppSessionsResponse> {
  return baseRequest<unknown>("/api/whatsapp-web/sessions").then((value) =>
    Array.isArray(value) ? value as WhatsAppSessionsResponse : [],
  );
}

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

export function fetchWhatsAppCustomers(): Promise<WhatsAppCustomersResponse> {
  return baseRequest<unknown>("/api/whatsapp-web/customers").then((value) =>
    Array.isArray(value) ? value as WhatsAppCustomersResponse : [],
  );
}

export function fetchWhatsAppThread(phoneNumber: string): Promise<WhatsAppThreadResponse> {
  return baseRequest<WhatsAppThreadResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(phoneNumber)}/thread`,
  ).then((value) => ({
    ...value,
    messages: Array.isArray(value.messages) ? value.messages : [],
    drafts: Array.isArray(value.drafts) ? value.drafts : [],
  }));
}

export function analyzeWhatsAppCustomer(payload: WhatsAppAnalyzeRequest): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/customers/${encodeURIComponent(payload.phone_number)}/analyze`,
    { method: "POST" },
  );
}

export function approveWhatsAppDraft(
  draftId: number | string,
  payload: WhatsAppApproveDraftRequest,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/drafts/${encodeURIComponent(String(draftId))}/approve`,
    {
      method: "POST",
      body: JSON.stringify({ edited_text: payload.draft }),
    },
  );
}

export function discardWhatsAppDraft(draftId: number | string): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/drafts/${encodeURIComponent(String(draftId))}/discard`,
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
