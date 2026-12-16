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

function sessionQuery(sessionId: string) {
  return `?session_id=${encodeURIComponent(sessionId)}`;
}

export function fetchWhatsAppSessions(): Promise<WhatsAppSessionsResponse> {
  return baseRequest<unknown>("/api/whatsapp-web/sessions").then((value) =>
    Array.isArray(value) ? value as WhatsAppSessionsResponse : [],
  );
}

export function startWhatsAppSession(payload: WhatsAppSessionRequest): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>("/api/whatsapp-web/start", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchWhatsAppSessionStatus(sessionId: string): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>(`/api/whatsapp-web/status${sessionQuery(sessionId)}`);
}

export function logoutWhatsAppSession(payload: WhatsAppSessionRequest): Promise<WhatsAppSession> {
  return baseRequest<WhatsAppSession>("/api/whatsapp-web/logout", {
    method: "POST",
    body: JSON.stringify(payload),
  });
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
  return baseRequest<WhatsAppActionResponse>("/api/whatsapp-web/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function approveWhatsAppDraft(
  draftId: number | string,
  payload: WhatsAppApproveDraftRequest,
): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/drafts/${encodeURIComponent(String(draftId))}/approve`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function discardWhatsAppDraft(draftId: number | string): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>(
    `/api/whatsapp-web/drafts/${encodeURIComponent(String(draftId))}/discard`,
    { method: "POST" },
  );
}

export function sendWhatsAppMessage(payload: WhatsAppSendMessageRequest): Promise<WhatsAppActionResponse> {
  return baseRequest<WhatsAppActionResponse>("/api/whatsapp-web/messages/send", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
