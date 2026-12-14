"use client";

import { FormEvent, useState } from "react";

import { DatePresetField, EmptyState, ErrorMessage, PageHeading, Panel, formatMoney } from "@/components/ui";
import { AdsData, api, DatePreset } from "@/services/api";

export default function AdsPage() {
  const [datePreset, setDatePreset] = useState<DatePreset>("last_7d");
  const [accountId, setAccountId] = useState("");
  const [status, setStatus] = useState("ALL");
  const [data, setData] = useState<AdsData | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  async function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoading(true); setError(""); setNotice("");
    try { setData(await api.ads(datePreset, accountId.trim() || undefined, status)); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Ads data could not be loaded."); }
    finally { setLoading(false); }
  }
  async function syncMeta() {
    setError(""); setNotice(""); setLoading(true);
    try { const result = await api.syncMeta(datePreset); setNotice(`${result.message} ${result.accounts_synced} accounts · ${result.campaigns_saved} campaigns.`); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Meta sync failed."); }
    finally { setLoading(false); }
  }
  async function discoverMeta() {
    setError(""); setNotice(""); setLoading(true);
    try { const result = await api.discoverMeta(); setNotice(`Discovery complete. ${result.accounts.length} accounts found; ${result.new_accounts} added disabled.`); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Meta discovery failed."); }
    finally { setLoading(false); }
  }

  return <>
    <PageHeading eyebrow="ADS & INSIGHTS" title="Campaign performance" description="Review stored insights and run Meta syncs only when you choose." />
    <Panel title="Filters and actions">
      <form className="filter-row" onSubmit={applyFilters}>
        <DatePresetField value={datePreset} onChange={setDatePreset} />
        <label className="field"><span>Ad account ID</span><input value={accountId} onChange={(event) => setAccountId(event.target.value)} placeholder="All accounts" /></label>
        <label className="field"><span>Campaign status</span><select value={status} onChange={(event) => setStatus(event.target.value)}><option value="ALL">All statuses</option><option value="ACTIVE">Active</option><option value="PAUSED">Paused</option><option value="ARCHIVED">Archived</option></select></label>
        <button className="button button-primary" disabled={loading}>{loading ? "Working…" : "Apply Filters"}</button>
      </form>
      <div className="action-row"><button className="button button-secondary" onClick={syncMeta} disabled={loading}>Sync from Meta</button><button className="button button-quiet" onClick={discoverMeta} disabled={loading}>Discover Accounts</button><span className="muted">Meta actions are read-only.</span></div>
      {notice && <p className="success-message">{notice}</p>}{error && <ErrorMessage>{error}</ErrorMessage>}
    </Panel>
    {data ? <>
      <Panel title="Campaigns" action={<span className="count-tag">{data.campaigns.length}</span>}>
        {data.campaigns.length ? <DataTable rows={data.campaigns} type="campaign" /> : <EmptyState>No campaign records match these filters.</EmptyState>}
      </Panel>
      <div className="two-column-panels">
        <Panel title="Ad sets" action={<span className="count-tag">{data.ad_sets.length}</span>}>{data.ad_sets.length ? <DataTable rows={data.ad_sets} type="ad set" /> : <EmptyState>No ad sets found.</EmptyState>}</Panel>
        <Panel title="Ads" action={<span className="count-tag">{data.ads.length}</span>}>{data.ads.length ? <DataTable rows={data.ads} type="ad" /> : <EmptyState>No ads found.</EmptyState>}</Panel>
      </div>
    </> : <EmptyState>Set filters and choose Apply Filters to view stored insights.</EmptyState>}
  </>;
}

function DataTable({ rows, type }: { rows: Array<Record<string, unknown>>; type: string }) {
  return <div className="table-wrap"><table><thead><tr><th>{type}</th><th>Status</th><th>Spend</th><th>Impressions</th><th>Clicks</th><th>CTR</th></tr></thead><tbody>
    {rows.slice(0, 30).map((row, index) => <tr key={String(row.campaign_id ?? row.ad_set_id ?? row.ad_id ?? index)}><td>{String(row.name ?? "—")}</td><td><span className="status-tag">{String(row.effective_status ?? row.status ?? "—")}</span></td><td>{formatMoney(row.spend, String(row.currency || "USD"))}</td><td>{Number(row.impressions || 0).toLocaleString("en")}</td><td>{Number(row.clicks || 0).toLocaleString("en")}</td><td>{`${Number(row.ctr || 0).toFixed(2)}%`}</td></tr>)}
  </tbody></table></div>;
}
