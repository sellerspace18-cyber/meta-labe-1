"use client";

import { FormEvent, useState } from "react";

import { DatePresetField, EmptyState, ErrorMessage, MetricCard, PageHeading, Panel, formatMoney } from "@/components/ui";
import { api, CodWaste, DatePreset } from "@/services/api";

export default function CodWastePage() {
  const [datePreset, setDatePreset] = useState<DatePreset>("last_7d");
  const [accountId, setAccountId] = useState("");
  const [data, setData] = useState<CodWaste | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function runRadar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoading(true); setError("");
    try { setData(await api.codWaste(datePreset, accountId.trim() || undefined)); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Radar data could not be loaded."); }
    finally { setLoading(false); }
  }

  return <>
    <PageHeading eyebrow="COD & WASTE RADAR" title="Find spend that needs a closer look" description="Review unattributed spend and campaign alerts from saved Meta insights." />
    <Panel title="Radar controls"><form className="filter-row" onSubmit={runRadar}>
      <DatePresetField value={datePreset} onChange={setDatePreset} />
      <label className="field"><span>Ad account ID</span><input value={accountId} onChange={(event) => setAccountId(event.target.value)} placeholder="All accounts" /></label>
      <button className="button button-primary" disabled={loading}>{loading ? "Scanning…" : "Run Radar"}</button>
    </form>{error && <ErrorMessage>{error}</ErrorMessage>}</Panel>
    {data && <>
      <div className="metrics-grid two-columns"><MetricCard label="Spend without results" value={formatMoney(data.wasted_spend)} note="Based on stored ads insights" /><MetricCard label="COD order tracking" value={data.cod_tracking_available ? "Connected" : "Not connected"} note="Order source status" /></div>
      {!data.cod_tracking_available && <div className="info-banner">{data.cod_note}</div>}
      <Panel title="Waste alerts" action={<span className="count-tag">{data.waste_alerts.length}</span>}>
        {data.waste_alerts.length ? <AlertRows rows={data.waste_alerts} /> : <EmptyState>No waste alerts for this date range.</EmptyState>}
      </Panel>
      <Panel title="Other alerts" action={<span className="count-tag">{data.other_alerts.length}</span>}>
        {data.other_alerts.length ? <AlertRows rows={data.other_alerts} /> : <EmptyState>No other alerts for this date range.</EmptyState>}
      </Panel>
    </>}
    {!data && !error && <EmptyState>Choose a range and run the radar to view stored insights.</EmptyState>}
  </>;
}

function AlertRows({ rows }: { rows: Array<Record<string, unknown>> }) {
  return <div className="alert-list">{rows.map((row, index) => <div className="alert-row" key={`${String(row.kind)}-${index}`}><span className="alert-icon">!</span><div><strong>{String(row.kind).replaceAll("_", " ")} · {String(row.name ?? row.level ?? "Campaign")}</strong><p>{String(row.message ?? "Review this record.")}</p></div><span className="alert-spend">{formatMoney(row.spend)}</span></div>)}</div>;
}
