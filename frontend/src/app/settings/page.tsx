"use client";

import { useState } from "react";

import { EmptyState, ErrorMessage, MetricCard, PageHeading, Panel } from "@/components/ui";
import { api, SettingsData } from "@/services/api";

export default function SettingsPage() {
  const [data, setData] = useState<SettingsData | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function loadSettings() {
    setLoading(true); setError("");
    try { setData(await api.settings()); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Settings could not be loaded."); }
    finally { setLoading(false); }
  }

  return <>
    <PageHeading eyebrow="SETTINGS & INFO" title="Configuration at a glance" description="Review safety settings, service status, and masked integration status." />
    <Panel title="Status controls"><button className="button button-primary" onClick={loadSettings} disabled={loading}>{loading ? "Loading…" : "Refresh Status"}</button>{error && <ErrorMessage>{error}</ErrorMessage>}</Panel>
    {data ? <>
      <div className="metrics-grid four-columns"><MetricCard label="Safety mode" value={data.safety_mode.replace("_", "-")} note={data.emergency_stop ? "Emergency stop active" : "Emergency stop off"} /><MetricCard label="AI provider" value={data.ai_provider} note={`Monthly cap $${data.ai_monthly_cap_usd.toFixed(2)}`} /><MetricCard label="Database" value={data.database_connected ? "Connected" : "Unavailable"} note="MySQL status" /><MetricCard label="Alert threshold" value={`CPA $${data.alert_max_cpa}`} note={`${data.low_data_clicks} clicks for low-data flag`} /></div>
      <div className="two-column-panels">
        <Panel title="Integration status"><div className="integration-list">{Object.entries(data.secret_status).map(([name, configured]) => <div className="integration-row" key={name}><span>{name.replaceAll("_", " ")}</span><span className={configured ? "configured" : "not-configured"}>{configured ? "Configured" : "Not configured"}</span></div>)}</div><p className="muted">Secret values are never returned by the API.</p></Panel>
        <Panel title="Ad accounts"><div className="account-list">{data.accounts.map((account) => <div className="account-row" key={account.id}><div><strong>{account.name || "Ad account"}</strong><small>{account.id}</small></div><span className={account.enabled ? "configured" : "not-configured"}>{account.enabled ? "Enabled" : "Disabled"}</span></div>)}{!data.accounts.length && <EmptyState>No account entries are configured.</EmptyState>}</div></Panel>
      </div>
    </> : <EmptyState>Refresh status to view configuration and integration availability.</EmptyState>}
  </>;
}
