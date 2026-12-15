"use client";

import { useEffect, useState, type FormEvent } from "react";

import { DatePresetField, EmptyState, ErrorMessage, MetricCard, PageHeading, Panel, formatMoney } from "@/components/ui";
import { adsApi } from "./api";
import type { Account, AdsStatus, DatePreset } from "./types";

export function AdsFeature() {
  const [datePreset, setDatePreset] = useState<DatePreset>("last_7d");
  const [accountId, setAccountId] = useState("ALL");
  const [campaignStatus, setCampaignStatus] = useState("ALL");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [campaigns, setCampaigns] = useState<Array<Record<string, unknown>>>([]);
  const [adSets, setAdSets] = useState<Array<Record<string, unknown>>>([]);
  const [insights, setInsights] = useState<Array<Record<string, unknown>>>([]);
  const [status, setStatus] = useState<AdsStatus | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  async function loadData(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    setLoading(true);
    setError("");
    try {
      const [campaignRows, adSetRows, insightRows] = await Promise.all([
        adsApi.campaigns(datePreset, accountId, campaignStatus),
        adsApi.adSets(datePreset, accountId),
        adsApi.insights(datePreset, accountId),
      ]);
      setCampaigns(campaignRows);
      setAdSets(adSetRows);
      setInsights(insightRows);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Ads data could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  async function syncMeta() {
    if (status?.emergency_stop) return;
    setError("");
    setNotice("");
    setLoading(true);
    try {
      const result = await adsApi.sync(datePreset);
      setNotice(`${result.message} ${result.accounts_synced} accounts · ${result.campaigns_saved} campaigns.`);
      await loadData();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Meta sync failed.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void Promise.all([adsApi.accounts(), adsApi.status()])
      .then(([accountResult, statusResult]) => {
        setAccounts(accountResult.accounts);
        setStatus(statusResult);
      })
      .catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "Accounts could not be loaded."));
  }, []);

  useEffect(() => {
    void Promise.all([
      adsApi.campaigns(datePreset, accountId, campaignStatus),
      adsApi.adSets(datePreset, accountId),
      adsApi.insights(datePreset, accountId),
    ]).then(([campaignRows, adSetRows, insightRows]) => {
      setCampaigns(campaignRows);
      setAdSets(adSetRows);
      setInsights(insightRows);
    }).catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "Ads data could not be loaded."));
  }, [datePreset, accountId, campaignStatus]);

  const source = insights.length ? insights : campaigns;
  const totalSpend = sumRows(source, "spend");
  const totalImpressions = sumRows(source, "impressions");
  const totalClicks = sumRows(source, "clicks");

  return (
    <>
      <PageHeading eyebrow="ADS & INSIGHTS" title="Campaign performance" description="Review Meta ads and insights stored in MySQL." />
      <Panel title="Filters and actions">
        <form className="filter-row" onSubmit={loadData}>
          <DatePresetField value={datePreset} onChange={setDatePreset} />
          <label className="field"><span>Ad account</span><select value={accountId} onChange={(event) => setAccountId(event.target.value)}>
            <option value="ALL">All accounts</option>
            {accounts.map((account) => <option key={account.account_id} value={account.account_id}>{account.name || account.account_id}</option>)}
          </select></label>
          <label className="field"><span>Campaign status</span><select value={campaignStatus} onChange={(event) => setCampaignStatus(event.target.value)}>
            <option value="ALL">All statuses</option><option value="ACTIVE">Active</option><option value="PAUSED">Paused</option><option value="ARCHIVED">Archived</option>
          </select></label>
          <button className="button button-primary" disabled={loading} type="submit">{loading ? "Working…" : "Apply Filters"}</button>
        </form>
        <div className="action-row">
          <button className="button button-secondary" onClick={syncMeta} disabled={loading || status?.emergency_stop} title={status?.emergency_stop ? "Sync is blocked by Emergency Stop" : "Sync enabled accounts from Meta"}>Sync from Meta</button>
          {status?.emergency_stop && <span className="muted">Sync blocked by Emergency Stop.</span>}
        </div>
        {notice && <p className="success-message">{notice}</p>}
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </Panel>
      <div className="metrics-grid three-columns">
        <MetricCard label="Total spend" value={formatMoney(totalSpend)} note="Selected date range" />
        <MetricCard label="Impressions" value={totalImpressions.toLocaleString("en")} note="Stored delivery" />
        <MetricCard label="Clicks" value={totalClicks.toLocaleString("en")} note="Stored traffic" />
      </div>
      <Panel title="Campaigns" action={<span className="count-tag">{campaigns.length}</span>}>
        {campaigns.length ? <AdsTable rows={campaigns} /> : <EmptyState>No campaign records match these filters.</EmptyState>}
      </Panel>
      <div className="two-column-panels">
        <Panel title="Ad sets" action={<span className="count-tag">{adSets.length}</span>}>
          {adSets.length ? <AdSetTable rows={adSets} /> : <EmptyState>No ad sets found.</EmptyState>}
        </Panel>
        <Panel title="Daily insights" action={<span className="count-tag">{insights.length}</span>}>
          {insights.length ? <InsightsTable rows={insights} /> : <EmptyState>No daily insights found.</EmptyState>}
        </Panel>
      </div>
    </>
  );
}

function sumRows(rows: Array<Record<string, unknown>>, key: string) {
  return rows.reduce((sum, row) => sum + (Number(row[key]) || 0), 0);
}

function AdsTable({ rows }: { rows: Array<Record<string, unknown>> }) {
  return <div className="table-wrap"><table><thead><tr><th>Name</th><th>Status</th><th>Spend</th><th>Impressions</th><th>Clicks</th></tr></thead><tbody>
    {rows.slice(0, 30).map((row, index) => <tr key={String(row.campaign_id ?? index)}><td>{String(row.name ?? "—")}</td><td><span className="status-tag">{String(row.effective_status ?? row.status ?? "—")}</span></td><td>{formatMoney(row.spend, String(row.currency || "USD"))}</td><td>{Number(row.impressions || 0).toLocaleString("en")}</td><td>{Number(row.clicks || 0).toLocaleString("en")}</td></tr>)}
  </tbody></table></div>;
}

function AdSetTable({ rows }: { rows: Array<Record<string, unknown>> }) {
  return <div className="table-wrap"><table><thead><tr><th>Name</th><th>Status</th><th>Spend</th><th>Impressions</th><th>Clicks</th></tr></thead><tbody>
    {rows.slice(0, 30).map((row, index) => <tr key={String(row.ad_set_id ?? index)}><td>{String(row.name ?? "—")}</td><td><span className="status-tag">{String(row.effective_status ?? row.status ?? "—")}</span></td><td>{formatMoney(row.spend, String(row.currency || "USD"))}</td><td>{Number(row.impressions || 0).toLocaleString("en")}</td><td>{Number(row.clicks || 0).toLocaleString("en")}</td></tr>)}
  </tbody></table></div>;
}

function InsightsTable({ rows }: { rows: Array<Record<string, unknown>> }) {
  return <div className="table-wrap"><table><thead><tr><th>Date</th><th>Spend</th><th>Impressions</th><th>Clicks</th></tr></thead><tbody>
    {rows.slice(0, 30).map((row, index) => <tr key={String(row.date_start ?? row.date_stop ?? index)}><td>{String(row.date_start ?? row.date ?? "—")}</td><td>{formatMoney(row.spend, String(row.currency || "USD"))}</td><td>{Number(row.impressions || 0).toLocaleString("en")}</td><td>{Number(row.clicks || 0).toLocaleString("en")}</td></tr>)}
  </tbody></table></div>;
}
