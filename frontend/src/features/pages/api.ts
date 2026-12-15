import { baseRequest } from "@/services/api";
import type {
  MetaPage,
  PageComment,
  PageInsight,
  PageMessageRequest,
  PagePost,
  PagePostPublishResponse,
  PageReplyResponse,
  PageSyncResponse,
} from "./types";

export function fetchPages() {
  return baseRequest<MetaPage[]>("/api/pages");
}

export function syncPages() {
  return baseRequest<PageSyncResponse>("/api/pages/sync", { method: "POST" });
}

export function fetchPagePosts(pageId: string) {
  return baseRequest<PagePost[]>(`/api/pages/${encodeURIComponent(pageId)}/posts`);
}

export function fetchPageComments(pageId: string) {
  return baseRequest<PageComment[]>(`/api/pages/${encodeURIComponent(pageId)}/comments`);
}

export function fetchPageInsights(pageId: string) {
  return baseRequest<PageInsight[]>(`/api/pages/${encodeURIComponent(pageId)}/insights`);
}

export function publishPagePost(pageId: string, payload: PageMessageRequest) {
  return baseRequest<PagePostPublishResponse>(
    `/api/pages/${encodeURIComponent(pageId)}/posts`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function replyToComment(commentId: string, payload: PageMessageRequest) {
  return baseRequest<PageReplyResponse>(
    `/api/pages/comments/${encodeURIComponent(commentId)}/reply`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}
