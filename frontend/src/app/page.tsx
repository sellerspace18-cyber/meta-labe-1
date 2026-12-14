"use client";

import { FormEvent, useState } from "react";

import { EmptyState, ErrorMessage, MetricCard, PageHeading, Panel, DatePresetField, formatMoney } from "@/components/ui";
import { api, DatePreset, Overview } from "@/services/api";

export default function OverviewPage() {
  const [datePreset, setDatePreset] = useState<DatePreset>("last_7d");
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true); setError("");
    try { setData(await api.overview(datePreset)); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Overview could not be loaded."); }
    finally { setLoading(false); }
  }

  const summary = data?.summary;
  return <>
    <PageHeading eyebrow="OVERVIEW" title="Your performance, at a glance" description="A clear view of campaign delivery and account health." />
    <Panel title="Report controls">
      <form className="filter-row" onSubmit={applyFilters}>
        <DatePresetField value={datePreset} onChange={setDatePreset} />
        <button className="button button-primary" disabled={loading}>{loading ? "Loading…" : "Apply Filters"}</button>
        {data && <span className="muted">Showing {datePreset.replace("_", " ")}</span>}
      </form>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </Panel>
    {summary ? <>
      <div className="metrics-grid four-columns">
        <MetricCard label="Total spend" value={formatMoney(summary.campaigns.spend)} note="Across campaigns" />
        <MetricCard label="Impressions" value={Number(summary.campaigns.impressions || 0).toLocaleString("en")} note="Campaign delivery" />
        <MetricCard label="Link clicks" value={Number(summary.campaigns.clicks || 0).toLocaleString("en")} note="Campaign traffic" />
        <MetricCard label="Active records" value={`${summary.campaign_count} campaigns`} note={`${summary.ad_set_count} ad sets · ${summary.ad_count} ads`} />
      </div>
      <Panel title="Campaign highlights" action={<span className="count-tag">{summary.campaign_rows.length} rows</span>}>
        {summary.campaign_rows.length ? <div className="table-wrap"><table><thead><tr><th>Campaign</th><th>Status</th><th>Spend</th><th>Results</th><th>Cost / result</th></tr></thead>
          <tbody>{summary.campaign_rows.slice(0, 8).map((row) => <tr key={String(row.campaign_id)}><td>{String(row.name ?? "—")}</td><td><span className="status-tag">{String(row.effective_status ?? row.status ?? "—")}</span></td><td>{formatMoney(row.spend, String(row.currency || "USD"))}</td><td>{Number(row.results || 0).toLocaleString("en")}</td><td>{formatMoney(row.cost_per_result, String(row.currency || "USD"))}</td></tr>)}</tbody></table></div>
          : <EmptyState>No campaigns for this range. Use Ads & Insights to sync Meta data.</EmptyState>}
      </Panel>
      <Panel title="Alerts" action={<span className="count-tag">{data.alerts.length}</span>}>
        {data.alerts.length ? <div className="alert-list">{data.alerts.slice(0, 5).map((alert, index) => <div className="alert-row" key={`${String(alert.kind)}-${index}`}><span className="alert-icon">!</span><div><strong>{String(alert.kind).replaceAll("_", " ")}</strong><p>{String(alert.message)}</p></div><span className="alert-spend">{formatMoney(alert.spend)}</span></div>)}</div> : <EmptyState>No alerts in this report.</EmptyState>}
      </Panel>
    </> : <EmptyState>Choose a date range, then apply filters to load a report.</EmptyState>}
  </>;
}
