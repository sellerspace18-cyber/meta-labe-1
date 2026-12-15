export interface AppInfo {
  safety_mode: "READ_ONLY" | "DRY_RUN" | "LIVE";
  emergency_stop: boolean;
  mysql: {
    connected: boolean;
    table_counts: Record<string, number | null>;
  };
  active_providers: string[];
  ai_agent: {
    available: boolean;
    external_llm: "configured" | "unconfigured";
  };
  endpoints: Array<{ path: string; methods: string[] }>;
}
