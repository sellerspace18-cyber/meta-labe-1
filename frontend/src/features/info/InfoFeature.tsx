"use client";

import { useEffect, useState } from "react";

import { EmptyState, ErrorMessage, MetricCard, PageHeading, Panel } from "@/components/ui";
import { useNotifications } from "@/features/notifications/NotificationProvider";
import { infoApi } from "./api";
import type { AppInfo } from "./types";

export function InfoFeature() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const { notifications } = useNotifications();

  async function load() {
    setLoading(true);
    setError("");
    try {
      setInfo(await infoApi.get());
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Diagnostics could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void infoApi.get()
      .then(setInfo)
      .catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "Diagnostics could not be loaded."));
  }, []);

  return (
    <>
      <PageHeading eyebrow="APP INFO" title="Diagnostics" description="Backend, database, provider, endpoint, and trace status." />
      <Panel title="Diagnostics" action={<button className="button button-secondary" type="button" onClick={load} disabled={loading}>{loading ? "Refreshing…" : "Refresh"}</button>}>
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {!info && !error && <EmptyState>Loading diagnostics…</EmptyState>}
      </Panel>
      {info && <>
        <div className="metrics-grid four-columns">
          <MetricCard label="MySQL" value={info.mysql.connected ? "Connected" : "Unavailable"} note={`${Object.values(info.mysql.table_counts).filter((value) => value !== null).length} tables reported`} />
          <MetricCard label="Safety mode" value={info.safety_mode.replace("_", "-")} note={info.emergency_stop ? "Emergency Stop active" : "Emergency Stop off"} />
          <MetricCard label="Providers" value={String(info.active_providers.length)} note={info.active_providers.join(", ") || "None"} />
          <MetricCard label="AI Agent" value={info.ai_agent.available ? "Available" : "Unavailable"} note={`External LLM ${info.ai_agent.external_llm}`} />
        </div>
        <div className="two-column-panels">
          <Panel title="MySQL table counts">
            <div className="config-grid">
              {Object.entries(info.mysql.table_counts).map(([name, count]) => <div className="config-item" key={name}><span>{name}</span><strong>{count === null ? "Unavailable" : count.toLocaleString("en")}</strong></div>)}
            </div>
          </Panel>
          <Panel title="Active providers">
            <div className="integration-list">
              {info.active_providers.map((provider) => <div className="integration-row" key={provider}><span>{provider}</span><span className="configured">Active</span></div>)}
              {!info.active_providers.length && <EmptyState>No active providers.</EmptyState>}
            </div>
          </Panel>
        </div>
        <Panel title="Registered endpoints" action={<span className="count-tag">{info.endpoints.length}</span>}>
          <div className="endpoint-list">
            {info.endpoints.map((endpoint) => <div className="endpoint-row" key={endpoint.path}><code>{endpoint.path}</code><span>{endpoint.methods.join(", ")}</span></div>)}
          </div>
        </Panel>
        <Panel title="Recent trace logs" action={<span className="count-tag">{notifications.length}</span>}>
          <div className="trace-list compact">
            {notifications.slice(0, 10).map((item) => (
              <article className={`trace-card ${item.status}`} key={item.id}>
                <div className="trace-card-top"><span className={`trace-status ${item.status}`}>{item.status}</span><time>{new Date(item.timestamp).toLocaleString()}</time></div>
                <dl>
                  <div><dt>Endpoint</dt><dd>{item.endpoint}</dd></div>
                  <div><dt>Layer</dt><dd>{item.layer}</dd></div>
                  <div><dt>Error code</dt><dd>{item.error_code}</dd></div>
                </dl>
                <p>{item.message}</p>
              </article>
            ))}
            {!notifications.length && <EmptyState>No trace activity has been captured in this session.</EmptyState>}
          </div>
        </Panel>
      </>}
    </>
  );
}
