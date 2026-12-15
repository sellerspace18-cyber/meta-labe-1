export type PagePlatform = "FACEBOOK" | "INSTAGRAM";

export interface MetaPage {
  id: number;
  provider_id: number;
  page_id: string;
  name: string | null;
  category: string | null;
  about: string | null;
  fan_count: number | null;
  followers_count: number | null;
  website: string | null;
  ig_account_id: string | null;
  ig_username: string | null;
  ig_followers_count: number | null;
  raw_json: unknown;
  synced_at: string;
  updated_at: string;
}

export interface PagePost {
  id: number;
  page_id: string;
  post_id: string;
  platform: PagePlatform;
  message: string | null;
  media_type: string | null;
  permalink_url: string | null;
  created_time: string | null;
  likes_count: number | null;
  comments_count: number | null;
  shares_count: number | null;
  raw_json: unknown;
  synced_at: string;
}

export interface PageComment {
  id: number;
  page_id: string;
  post_id: string;
  comment_id: string;
  platform: PagePlatform;
  author_name: string | null;
  author_id: string | null;
  message: string | null;
  created_time: string | null;
  parent_comment_id: string | null;
  is_replied: boolean;
  raw_json: unknown;
  synced_at: string;
}

export interface PageInsight {
  id: number;
  page_id: string;
  platform: PagePlatform;
  metric_name: string | null;
  period: string | null;
  value_json: unknown;
  end_time: string | null;
  synced_at: string;
}

export interface PageSyncResponse {
  pages_synced: number;
  posts_synced: number;
  comments_synced: number;
  insights_synced: number;
  message: string;
}

export interface PageMessageRequest {
  message: string;
}

export interface PagePostPublishResponse {
  page_id: string;
  post_id: string;
  platform: "FACEBOOK";
}

export interface PageReplyResponse {
  comment_id: string;
  replied: boolean;
}
