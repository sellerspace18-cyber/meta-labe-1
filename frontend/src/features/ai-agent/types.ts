export interface ChatResponse {
  reply: string;
  mode: "mysql_summary" | "external_llm";
  account_id: string | null;
  metrics_used: Record<string, unknown>;
  timestamp: string;
}

export interface AccountOption {
  account_id: string;
  name: string;
}
