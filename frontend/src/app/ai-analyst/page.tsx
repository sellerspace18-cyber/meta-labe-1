"use client";

import { FormEvent, useState } from "react";

import { DatePresetField, EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { AIAnalysis, api, DatePreset } from "@/services/api";

export default function AIAnalystPage() {
  const [datePreset, setDatePreset] = useState<DatePreset>("last_7d");
  const [accountId, setAccountId] = useState("");
  const [result, setResult] = useState<AIAnalysis | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function runAnalysis(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoading(true); setError(""); setResult(null);
    try { setResult(await api.analyze(datePreset, accountId.trim() || undefined)); }
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Analysis could not be completed."); }
    finally { setLoading(false); }
  }

  return <>
    <PageHeading eyebrow="AI ANALYST" title="Ask for a numbers-only readout" description="The analyst receives aggregate ad metrics only. It never receives Meta tokens or customer details." />
    <Panel title="Analysis controls"><form className="filter-row" onSubmit={runAnalysis}>
      <DatePresetField value={datePreset} onChange={setDatePreset} />
      <label className="field"><span>Ad account ID</span><input value={accountId} onChange={(event) => setAccountId(event.target.value)} placeholder="All accounts" /></label>
      <button className="button button-primary" disabled={loading}>{loading ? "Analyzing…" : "Run Analysis"}</button>
    </form>
      <div className="privacy-note"><span>◈</span><p><strong>Privacy guard active</strong><br />Only date range, record counts, spend, impressions, clicks, and alert totals are sent to the configured AI provider.</p></div>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </Panel>
    {result ? <Panel title="Analyst response" action={<span className="count-tag">{result.provider} · {result.model}</span>}>
      <div className="analysis-copy">{result.analysis.split("\n").map((line, index) => <p key={index}>{line || " "}</p>)}</div>
      <p className="muted">Estimated request cost: ${result.estimated_cost_usd.toFixed(4)}</p>
    </Panel> : <EmptyState>Choose a range, then select Run Analysis when you are ready.</EmptyState>}
  </>;
}
