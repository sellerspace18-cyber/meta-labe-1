"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AskAIButton, CopyButton, DataCard, DetailDrawer, EmptyState, Icon, PageHeading } from "@/components/ui";
import { metaHierarchyApi } from "./api";
import styles from "./MetaHierarchyFeature.module.css";
import type {
  MetaDiagnosticsResponse,
  MetaEnvironment,
  MetaEntityLevel,
  MetaHierarchyFilters,
  MetaPerformanceRow,
  MetaRecord,
} from "./types";

type HierarchyLevel = "businesses" | "accounts" | "campaigns" | "adsets" | "ads" | "diagnostics";
type StatusFilter = "all" | "active" | "paused" | "attention";

interface ExplorerData {
  businesses: MetaRecord[];
  adAccounts: MetaRecord[];
  campaigns: MetaRecord[];
  adsets: MetaRecord[];
  ads: MetaRecord[];
  performance: MetaPerformanceRow[];
  diagnostics: MetaDiagnosticsResponse | null;
}

interface Metrics {
  currency: string | null;
  currencyBreakdown: CurrencyMetrics[];
  spend: number | null;
  reach: number | null;
  impressions: number | null;
  clicks: number | null;
  linkClicks: number | null;
  messages: number | null;
  purchases: number | null;
  leads: number | null;
  frequency: number | null;
  ctr: number | null;
  cpc: number | null;
  cpm: number | null;
  costPerResult: number | null;
}

interface CurrencyMetrics {
  currency: string | null;
  spend: number | null;
  reach: number | null;
  impressions: number | null;
  clicks: number | null;
  linkClicks: number | null;
  messages: number | null;
  purchases: number | null;
  leads: number | null;
}

interface DisplayRow {
  entity: MetaRecord;
  metrics: Metrics;
  health: "good" | "waste" | "watch" | "neutral";
  status: string;
}

const EMPTY_DATA: ExplorerData = {
  businesses: [],
  adAccounts: [],
  campaigns: [],
  adsets: [],
  ads: [],
  performance: [],
  diagnostics: null,
};

const LEVELS: Array<{ key: HierarchyLevel; label: string }> = [
  { key: "businesses", label: "Businesses" },
  { key: "accounts", label: "Ad Accounts" },
  { key: "campaigns", label: "Campaigns" },
  { key: "adsets", label: "Ad Sets" },
  { key: "ads", label: "Ads & Creatives" },
];

const NUMBER_FORMAT = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const INTEGER_FORMAT = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function numericValue(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function sum(rows: MetaPerformanceRow[], key: keyof MetaPerformanceRow): number | null {
  const values = rows.map((row) => numericValue(row[key])).filter((value): value is number => value !== null);
  return values.length ? values.reduce((total, value) => total + value, 0) : null;
}

function nonAdditiveValue(rows: MetaPerformanceRow[], key: keyof MetaPerformanceRow): number | null {
  return rows.length === 1 ? numericValue(rows[0][key]) : null;
}

function sumValues(values: Array<number | null>): number | null {
  const present = values.filter((value): value is number => value !== null);
  return present.length ? present.reduce((total, value) => total + value, 0) : null;
}

function nonAdditiveTotal(values: Array<number | null>): number | null {
  const present = values.filter((value): value is number => value !== null);
  return present.length === 1 ? present[0] : null;
}

function formatNumber(value: number | null, integer = false): string {
  if (value === null) return "—";
  return (integer ? INTEGER_FORMAT : NUMBER_FORMAT).format(value);
}

function formatPercent(value: number | null): string {
  return value === null ? "—" : `${NUMBER_FORMAT.format(value)}%`;
}

function formatMoney(value: number | null, currency: string | null): string {
  if (value === null) return "—";
  if (!currency) return NUMBER_FORMAT.format(value);
  try {
    return new Intl.NumberFormat("en", {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${NUMBER_FORMAT.format(value)} ${currency}`;
  }
}

function currencyGroups(metrics: Metrics): CurrencyMetrics[] {
  return metrics.currencyBreakdown.length ? metrics.currencyBreakdown : [{
    currency: metrics.currency,
    spend: metrics.spend,
    reach: metrics.reach,
    impressions: metrics.impressions,
    clicks: metrics.clicks,
    linkClicks: metrics.linkClicks,
    messages: metrics.messages,
    purchases: metrics.purchases,
    leads: metrics.leads,
  }];
}

function formatMultiCurrency(rows: DisplayRow[], valueFor: (metrics: CurrencyMetrics) => number | null): string {
  const groups = new Map<string, { currency: string | null; values: number[] }>();
  rows.forEach(({ metrics }) => {
    currencyGroups(metrics).forEach((currencyMetrics) => {
      const value = valueFor(currencyMetrics);
      if (value === null) return;
      const key = currencyMetrics.currency ?? "";
      const group = groups.get(key) ?? { currency: currencyMetrics.currency, values: [] };
      group.values.push(value);
      groups.set(key, group);
    });
  });
  if (groups.size === 0) return "—";
  return [...groups.values()]
    .map(({ currency, values }) => formatMoney(values.reduce((total, value) => total + value, 0), currency))
    .join(" · ");
}

function formatGroupedRatio(
  rows: DisplayRow[],
  numerator: (metrics: CurrencyMetrics) => number | null,
  denominator: (metrics: CurrencyMetrics) => number | null,
  multiplier = 1,
): string {
  const groups = new Map<string, { currency: string | null; top: number; bottom: number }>();
  rows.forEach(({ metrics }) => {
    currencyGroups(metrics).forEach((currencyMetrics) => {
      const top = numerator(currencyMetrics);
      const bottom = denominator(currencyMetrics);
      if (top === null || bottom === null) return;
      const key = currencyMetrics.currency ?? "";
      const group = groups.get(key) ?? { currency: currencyMetrics.currency, top: 0, bottom: 0 };
      group.top += top;
      group.bottom += bottom;
      groups.set(key, group);
    });
  });
  if (groups.size === 0) return "—";
  return [...groups.values()].map(({ currency, top, bottom }) => (
    bottom === 0 ? "—" : formatMoney((top / bottom) * multiplier, currency)
  )).join(" · ");
}

function formatMetricMoney(metrics: Metrics, key: "spend" | "cpc" | "cpm" | "costPerResult"): string {
  const groups = currencyGroups(metrics).map((group) => {
    let value: number | null;
    if (key === "spend") {
      value = group.spend;
    } else if (key === "cpc") {
      value = group.spend !== null && group.clicks !== null && group.clicks !== 0 ? group.spend / group.clicks : null;
    } else if (key === "cpm") {
      value = group.spend !== null && group.impressions !== null && group.impressions !== 0
        ? (group.spend / group.impressions) * 1000
        : null;
    } else {
      const results = group.messages === null && group.purchases === null ? null : (group.messages ?? 0) + (group.purchases ?? 0);
      value = group.spend !== null && results !== null && results > 0 ? group.spend / results : null;
    }
    return value === null ? null : formatMoney(value, group.currency);
  }).filter((value): value is string => value !== null);
  return groups.length ? [...new Set(groups)].join(" · ") : "—";
}

function recordId(row: MetaRecord): string {
  const keys = ["business_id", "ad_account_id", "campaign_id", "adset_id", "ad_id", "entity_id"];
  const key = keys.find((candidate) => row[candidate] !== null && row[candidate] !== undefined);
  return key ? displayValue(row[key]) : "Record";
}

function recordName(row: MetaRecord): string {
  return displayValue(row.name ?? row.campaign_name ?? row.adset_name ?? row.ad_name ?? recordId(row));
}

function statusValue(row: MetaRecord): string {
  const raw = row.effective_status ?? row.status ?? row.account_status;
  if (raw === null || raw === undefined) return "—";
  const status = String(raw);
  if (status === "1") return "Active";
  if (status === "2") return "Disabled";
  return status.replaceAll("_", " ");
}

function isPaused(status: string): boolean {
  return status.toLowerCase().includes("paused");
}

function levelOf(level: HierarchyLevel): MetaEntityLevel | null {
  if (level === "accounts") return "account";
  if (level === "campaigns") return "campaign";
  if (level === "adsets") return "adset";
  if (level === "ads") return "ad";
  return null;
}

function rowPerformance(row: MetaRecord, level: HierarchyLevel, all: MetaPerformanceRow[]): MetaPerformanceRow[] {
  if (level === "businesses") {
    return all.filter((item) => item.entity_level === "account" && item.business_id === row.business_id);
  }
  if (level === "diagnostics") return [];
  const entityLevel = levelOf(level);
  if (!entityLevel) return [];
  const idKey = level === "accounts" ? "ad_account_id"
    : level === "campaigns" ? "campaign_id"
      : level === "adsets" ? "adset_id" : "ad_id";
  const entityId = row[idKey] ?? row.entity_id;
  if (entityId === null || entityId === undefined) return [];
  return all.filter((item) => item.entity_level === entityLevel && item.entity_id === String(entityId));
}

function metricsFor(row: MetaRecord, level: HierarchyLevel, all: MetaPerformanceRow[]): Metrics {
  const rows = rowPerformance(row, level, all);
  const spend = sum(rows, "spend");
  const reach = nonAdditiveValue(rows, "reach");
  const impressions = sum(rows, "impressions");
  const clicks = sum(rows, "clicks");
  const messages = sum(rows, "messaging_conversations_started");
  const purchases = sum(rows, "purchases");
  const results = (messages ?? 0) + (purchases ?? 0);
  const fallbackCurrency = typeof row.currency === "string" ? row.currency : null;
  const groupedRows = new Map<string, MetaPerformanceRow[]>();
  rows.forEach((item) => {
    const currency = item.currency ?? fallbackCurrency;
    const key = currency ?? "";
    const group = groupedRows.get(key) ?? [];
    group.push(item);
    groupedRows.set(key, group);
  });
  const currencyBreakdown: CurrencyMetrics[] = [...groupedRows.entries()].map(([key, group]) => ({
    currency: key || null,
    spend: sum(group, "spend"),
    reach: nonAdditiveValue(group, "reach"),
    impressions: sum(group, "impressions"),
    clicks: sum(group, "clicks"),
    linkClicks: sum(group, "link_clicks"),
    messages: sum(group, "messaging_conversations_started"),
    purchases: sum(group, "purchases"),
    leads: sum(group, "leads"),
  }));
  return {
    currency: fallbackCurrency ?? rows.find((item) => item.currency)?.currency ?? null,
    currencyBreakdown,
    spend,
    reach,
    impressions,
    clicks,
    linkClicks: sum(rows, "link_clicks"),
    messages,
    purchases,
    leads: sum(rows, "leads"),
    frequency: reach !== null && reach !== 0 && impressions !== null ? impressions / reach : null,
    ctr: impressions !== null && impressions !== 0 && clicks !== null ? (clicks / impressions) * 100 : null,
    cpc: clicks !== null && clicks !== 0 && spend !== null ? spend / clicks : null,
    cpm: impressions !== null && impressions !== 0 && spend !== null ? (spend / impressions) * 1000 : null,
    costPerResult: results > 0 && spend !== null ? spend / results : null,
  };
}

function getHealth(metrics: Metrics, status: string): DisplayRow["health"] {
  if (isPaused(status)) return "neutral";
  const hasResults = metrics.messages !== null || metrics.purchases !== null;
  const results = (metrics.messages ?? 0) + (metrics.purchases ?? 0);
  if (results > 0) return "good";
  if (hasResults && metrics.spend !== null && metrics.spend > 0 && results === 0) return "waste";
  if (metrics.spend === null || metrics.spend <= 0) return "neutral";
  if ((metrics.frequency !== null && metrics.frequency > 4)
    || (metrics.impressions !== null && metrics.impressions >= 1000 && metrics.ctr !== null && metrics.ctr < 0.8)) {
    return "watch";
  }
  return "neutral";
}

function matchesStatus(row: DisplayRow, filter: StatusFilter): boolean {
  if (filter === "all") return true;
  if (filter === "active") return row.status.toLowerCase() === "active";
  if (filter === "paused") return isPaused(row.status);
  return row.health === "waste" || row.health === "watch";
}

function csvCell(value: unknown): string {
  let text = value === null || value === undefined ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);
  if (/^[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

function downloadCsv(rows: DisplayRow[], filename: string) {
  const columns = [
    "Entity", "ID", "Status", "Health", "Currency", "Spend", "Reach", "Impressions",
    "Clicks", "Link clicks", "CTR %", "CPC", "CPM", "Messages", "Purchases", "Cost / result",
    "Raw entity",
  ];
  const lines = rows.map(({ entity, metrics, status, health }) => [
    recordName(entity), recordId(entity), status, health, metrics.currency,
    metrics.spend, metrics.reach, metrics.impressions, metrics.clicks, metrics.linkClicks,
    metrics.ctr, metrics.cpc, metrics.cpm, metrics.messages, metrics.purchases,
    metrics.costPerResult, entity,
  ].map(csvCell).join(","));
  const blob = new Blob([[columns.map(csvCell).join(","), ...lines].join("\r\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function ErrorMessage({ children }: { children: string }) {
  return <p className={styles.error} role="alert">{children}</p>;
}

export function MetaHierarchyFeature() {
  const [environmentDraft, setEnvironmentDraft] = useState<MetaEnvironment>("demo");
  const [environment, setEnvironment] = useState<MetaEnvironment>("demo");
  const [businessDraft, setBusinessDraft] = useState("");
  const [accountDraft, setAccountDraft] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [statusDraft, setStatusDraft] = useState<StatusFilter>("all");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [filters, setFilters] = useState<MetaHierarchyFilters>({});
  const [level, setLevel] = useState<HierarchyLevel>("businesses");
  const [data, setData] = useState<ExplorerData>(EMPTY_DATA);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedRecord, setSelectedRecord] = useState<MetaRecord | null>(null);
  const requestId = useRef(0);

  const loadData = useCallback(async (nextEnvironment: MetaEnvironment, nextFilters: MetaHierarchyFilters) => {
    const currentRequest = ++requestId.current;
    setLoading(true);
    setError("");
    const results = await Promise.allSettled([
      metaHierarchyApi.businesses(nextEnvironment),
      metaHierarchyApi.adAccounts(nextEnvironment, nextFilters.business_id),
      metaHierarchyApi.campaigns(nextEnvironment, nextFilters),
      metaHierarchyApi.adsets(nextEnvironment, nextFilters),
      metaHierarchyApi.ads(nextEnvironment, nextFilters),
      metaHierarchyApi.performance(nextEnvironment, nextFilters, "account"),
      metaHierarchyApi.performance(nextEnvironment, nextFilters, "campaign"),
      metaHierarchyApi.performance(nextEnvironment, nextFilters, "adset"),
      metaHierarchyApi.performance(nextEnvironment, nextFilters, "ad"),
      metaHierarchyApi.diagnostics(nextEnvironment),
    ]);
    if (currentRequest !== requestId.current) return;

    const failures: string[] = [];
    results.forEach((result, index) => {
      if (result.status === "rejected") {
        failures.push(`${["businesses", "ad accounts", "campaigns", "ad sets", "ads", "account metrics", "campaign metrics", "ad set metrics", "ad metrics", "diagnostics"][index]}: ${result.reason instanceof Error ? result.reason.message : "The request failed."}`);
      }
    });
    const valueAt = <T,>(index: number, fallback: T): T => {
      const result = results[index];
      return result.status === "fulfilled" ? result.value as T : fallback;
    };
    setData({
      businesses: valueAt(0, []),
      adAccounts: valueAt(1, []),
      campaigns: valueAt(2, []),
      adsets: valueAt(3, []),
      ads: valueAt(4, []),
      performance: [
        ...valueAt(5, []),
        ...valueAt(6, []),
        ...valueAt(7, []),
        ...valueAt(8, []),
      ],
      diagnostics: valueAt(9, null),
    });
    setError(failures.join(" "));
    setLoading(false);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadData("demo", {}), 0);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  const accountsForBusiness = useMemo(
    () => data.adAccounts.filter((row) => !businessDraft || row.business_id === businessDraft),
    [businessDraft, data.adAccounts],
  );

  const levelEntities = useMemo((): MetaRecord[] => {
    switch (level) {
      case "businesses": return data.businesses;
      case "accounts": return data.adAccounts.filter((row) => !filters.business_id || row.business_id === filters.business_id);
      case "campaigns": return data.campaigns;
      case "adsets": return data.adsets;
      case "ads": return data.ads;
      case "diagnostics": return [];
    }
  }, [data, filters.business_id, level]);

  const displayRows = useMemo(() => levelEntities.map((entity) => {
    const metrics = metricsFor(entity, level, data.performance);
    const status = statusValue(entity);
    return { entity, metrics, status, health: getHealth(metrics, status) };
  }).filter((row) => matchesStatus(row, statusFilter))
    .filter(({ entity }) => !search || Object.values(entity).some((value) => displayValue(value).toLowerCase().includes(search.toLowerCase()))),
  [data.performance, level, levelEntities, search, statusFilter]);

  const totalReach = nonAdditiveTotal(displayRows.map(({ metrics }) => metrics.reach));
  const totalImpressions = sumValues(displayRows.map(({ metrics }) => metrics.impressions));
  const totalClicks = sumValues(displayRows.map(({ metrics }) => metrics.clicks));
  const totalMessages = sumValues(displayRows.map(({ metrics }) => metrics.messages));
  const totalPurchases = sumValues(displayRows.map(({ metrics }) => metrics.purchases));
  const totalSpend = formatMultiCurrency(displayRows, (metrics) => metrics.spend);
  const totalCpm = formatGroupedRatio(displayRows, (metrics) => metrics.spend, (metrics) => metrics.impressions, 1000);
  const totalCpc = formatGroupedRatio(displayRows, (metrics) => metrics.spend, (metrics) => metrics.clicks);
  const totalCostPerResult = formatGroupedRatio(
    displayRows,
    (metrics) => metrics.spend,
    (metrics) => metrics.messages === null && metrics.purchases === null ? null : (metrics.messages ?? 0) + (metrics.purchases ?? 0),
  );
  const frequency = totalReach !== null && totalReach !== 0 && totalImpressions !== null ? totalImpressions / totalReach : null;
  const ctr = totalImpressions !== null && totalImpressions !== 0 && totalClicks !== null ? (totalClicks / totalImpressions) * 100 : null;
  const funnelResultCount = totalMessages === null && totalPurchases === null ? null : (totalMessages ?? 0) + (totalPurchases ?? 0);
  const resultTone = funnelResultCount === 0 && displayRows.some(({ metrics }) => metrics.spend !== null && metrics.spend > 0) ? "bad" : "results";

  async function applyFilters() {
    const nextFilters: MetaHierarchyFilters = {};
    if (businessDraft) nextFilters.business_id = businessDraft;
    if (accountDraft) nextFilters.ad_account_id = accountDraft;
    const nextLevel: HierarchyLevel = accountDraft ? "campaigns" : businessDraft ? "accounts" : "businesses";
    setEnvironment(environmentDraft);
    setFilters(nextFilters);
    setLevel(nextLevel);
    setSearch(searchDraft.trim());
    setStatusFilter(statusDraft);
    setNotice("");
    await loadData(environmentDraft, nextFilters);
  }

  async function resetFilters() {
    setBusinessDraft("");
    setAccountDraft("");
    setSearchDraft("");
    setSearch("");
    setStatusDraft("all");
    setStatusFilter("all");
    setFilters({});
    setLevel("businesses");
    setNotice("");
    await loadData(environment, {});
  }

  async function navigateTo(nextLevel: HierarchyLevel) {
    if (nextLevel === "diagnostics") {
      setLevel(nextLevel);
      return;
    }
    const levelIndex = LEVELS.findIndex((item) => item.key === nextLevel);
    const nextFilters: MetaHierarchyFilters = {};
    if (levelIndex >= 1 && filters.business_id) nextFilters.business_id = filters.business_id;
    if (levelIndex >= 2 && filters.ad_account_id) nextFilters.ad_account_id = filters.ad_account_id;
    if (levelIndex >= 3 && filters.campaign_id) nextFilters.campaign_id = filters.campaign_id;
    if (levelIndex >= 4 && filters.adset_id) nextFilters.adset_id = filters.adset_id;
    setFilters(nextFilters);
    setBusinessDraft(nextFilters.business_id ?? "");
    setAccountDraft(nextFilters.ad_account_id ?? "");
    setLevel(nextLevel);
    await loadData(environment, nextFilters);
  }

  async function drillDown(row: MetaRecord) {
    let nextFilters = { ...filters };
    let nextLevel: HierarchyLevel | null = null;
    if (level === "businesses" && row.business_id !== undefined) {
      nextFilters = { business_id: String(row.business_id) };
      nextLevel = "accounts";
    } else if (level === "accounts" && row.ad_account_id !== undefined) {
      nextFilters = { ...filters, ad_account_id: String(row.ad_account_id) };
      nextLevel = "campaigns";
    } else if (level === "campaigns" && row.campaign_id !== undefined) {
      nextFilters = { ...filters, campaign_id: String(row.campaign_id) };
      nextLevel = "adsets";
    } else if (level === "adsets" && row.adset_id !== undefined) {
      nextFilters = { ...filters, adset_id: String(row.adset_id) };
      nextLevel = "ads";
    }
    if (!nextLevel) return;
    setFilters(nextFilters);
    setLevel(nextLevel);
    setBusinessDraft(nextFilters.business_id ?? "");
    setAccountDraft(nextFilters.ad_account_id ?? "");
    await loadData(environment, nextFilters);
  }

  async function runDemoAction(action: "seed" | "reset") {
    setBusyAction(action);
    setError("");
    setNotice("");
    try {
      if (action === "seed") {
        const result = await metaHierarchyApi.seedDemo();
        setNotice(`Demo data seeded: ${Object.entries(result.counts).map(([key, count]) => `${key} ${count}`).join(", ")}.`);
      } else {
        const result = await metaHierarchyApi.resetDemo();
        setNotice(`Demo data reset. ${result.deleted_rows} stored rows removed.`);
      }
      await loadData(environment, filters);
    } catch (actionError) {
      setError(actionError instanceof Error ? actionError.message : "The action failed.");
    } finally {
      setBusyAction("");
    }
  }

  function showDetails(row: DisplayRow) {
    const performance = rowPerformance(row.entity, level, data.performance);
    const extractedActions = {
      messaging_conversations_started: row.metrics.messages,
      purchases: row.metrics.purchases,
      link_clicks: row.metrics.linkClicks,
      leads: row.metrics.leads,
    };
    setSelectedRecord({
      ...row.entity,
      performance_metrics: row.metrics,
      performance_records: performance,
      extracted_actions: extractedActions,
      raw_json: row.entity.raw_json ?? performance.find((item) => item.raw_json !== undefined)?.raw_json ?? null,
    });
  }

  const businessName = data.businesses.find((row) => row.business_id === filters.business_id)?.name;
  const accountName = data.adAccounts.find((row) => row.ad_account_id === filters.ad_account_id)?.name;
  const campaignName = data.campaigns.find((row) => row.campaign_id === filters.campaign_id)?.name;
  const adsetName = data.adsets.find((row) => row.adset_id === filters.adset_id)?.name;
  const breadcrumb = [
    { key: "business_id", name: businessName, nextLevel: "accounts" as const },
    { key: "ad_account_id", name: accountName, nextLevel: "campaigns" as const },
    { key: "campaign_id", name: campaignName, nextLevel: "adsets" as const },
    { key: "adset_id", name: adsetName, nextLevel: "ads" as const },
  ].filter((item): item is typeof item & { name: string } => typeof item.name === "string");
  const diagnostics = data.diagnostics;

  return (
    <div className={styles.feature}>
      <PageHeading eyebrow="META ADS" title="Performance overview" description="A clear path from spend to outcomes, with the numbers shown beside each part of your ad account." />

      <DataCard title="Smart filters" description="Choose what to review, then apply your filters.">
        <div className={styles.filterBar}>
          <label className={styles.filterField}>
            <span>Environment</span>
            <select value={environmentDraft} onChange={(event) => setEnvironmentDraft(event.target.value as MetaEnvironment)}>
              <option value="demo">Demo</option>
              <option value="production">Production</option>
              <option value="sandbox">Sandbox</option>
            </select>
          </label>
          <label className={styles.filterField}>
            <span>Business</span>
            <select value={businessDraft} onChange={(event) => {
              setBusinessDraft(event.target.value);
              setAccountDraft("");
            }}>
              <option value="">All businesses</option>
              {data.businesses.map((row, index) => <option key={`${recordId(row)}-${index}`} value={String(row.business_id ?? "")}>{recordName(row)}</option>)}
            </select>
          </label>
          <label className={styles.filterField}>
            <span>Ad Account</span>
            <select value={accountDraft} onChange={(event) => setAccountDraft(event.target.value)} disabled={accountsForBusiness.length === 0}>
              <option value="">All ad accounts</option>
              {accountsForBusiness.map((row, index) => <option key={`${recordId(row)}-${index}`} value={String(row.ad_account_id ?? "")}>{recordName(row)}</option>)}
            </select>
          </label>
          <label className={styles.filterField}>
            <span>Status</span>
            <select value={statusDraft} onChange={(event) => setStatusDraft(event.target.value as StatusFilter)}>
              <option value="all">All</option>
              <option value="active">Active</option>
              <option value="paused">Paused</option>
              <option value="attention">Waste / Needs Attention</option>
            </select>
          </label>
          <label className={`${styles.filterField} ${styles.searchField}`}>
            <span>Search</span>
            <input value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search names or IDs" />
          </label>
          <div className={styles.filterActions}>
            <button className={styles.primaryButton} type="button" disabled={loading || Boolean(busyAction)} onClick={() => void applyFilters()}>Apply</button>
            <button className={styles.secondaryButton} type="button" disabled={loading || Boolean(busyAction)} onClick={() => void resetFilters()}>Reset Filters</button>
          </div>
          {environment === "demo" && (
            <div className={styles.demoTools} aria-label="Demo tools">
              <span>Demo tools</span>
              <button className={styles.secondaryButton} type="button" disabled={loading || Boolean(busyAction)} onClick={() => void runDemoAction("seed")}>
                {busyAction === "seed" ? "Seeding…" : "Seed"}
              </button>
              <button className={styles.secondaryButton} type="button" disabled={loading || Boolean(busyAction)} onClick={() => void runDemoAction("reset")}>
                {busyAction === "reset" ? "Resetting…" : "Reset"}
              </button>
            </div>
          )}
        </div>
        {notice && <p className={styles.notice} role="status">{notice}</p>}
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </DataCard>

      <section className={styles.kpiGrid} aria-label="Performance summary">
        <article className={`${styles.kpiCard} ${styles.spendCard}`}>
          <div className={styles.kpiHeading}><span className={styles.kpiIcon}><Icon name="money-bill-wave" /></span><span>Spend</span></div>
          <strong className={styles.kpiValue}>{totalSpend}</strong>
          <span className={styles.kpiArabic}>الإنفاق · Amount Spent</span>
          <small>CPM <b>{totalCpm}</b></small>
        </article>
        <article className={`${styles.kpiCard} ${styles.reachCard}`}>
          <div className={styles.kpiHeading}><span className={styles.kpiIcon}><Icon name="users" /></span><span>Reach</span></div>
          <strong className={styles.kpiValue}>{formatNumber(totalReach, true)}</strong>
          <span className={styles.kpiArabic}>الوصول · Unique People</span>
          <small>Impressions <b>{formatNumber(totalImpressions, true)}</b><i>·</i> Frequency <b>{formatNumber(frequency)}</b></small>
        </article>
        <article className={`${styles.kpiCard} ${styles.clicksCard}`}>
          <div className={styles.kpiHeading}><span className={styles.kpiIcon}><Icon name="arrow-pointer" /></span><span>Clicks</span></div>
          <strong className={styles.kpiValue}>{formatNumber(totalClicks, true)}</strong>
          <span className={styles.kpiArabic}>النقرات · Engagement</span>
          <small>Link clicks <b>{formatNumber(sumValues(displayRows.map(({ metrics }) => metrics.linkClicks)), true)}</b><i>·</i> CTR <b>{formatPercent(ctr)}</b><i>·</i> CPC <b>{totalCpc}</b></small>
        </article>
        <article className={`${styles.kpiCard} ${resultTone === "bad" ? styles.badResultsCard : styles.resultsCard}`}>
          <div className={styles.kpiHeading}><span className={styles.kpiIcon}><Icon name="bullseye" /></span><span>Results</span></div>
          <strong className={styles.kpiValue}>{formatNumber(funnelResultCount, true)}</strong>
          <span className={styles.kpiArabic}>النتائج · Outcomes</span>
          <small>Messages <b>{formatNumber(totalMessages, true)}</b><i>·</i> Purchases <b>{formatNumber(totalPurchases, true)}</b><i>·</i> Cost / result <b>{totalCostPerResult}</b></small>
        </article>
      </section>

      <section className={styles.funnel} aria-label="Performance funnel">
        <div className={`${styles.funnelStep} ${styles.spendStep}`}><strong>Spend</strong><span>{totalSpend}</span></div>
        <span className={styles.funnelArrow} aria-hidden="true">→</span>
        <div className={`${styles.funnelStep} ${styles.reachStep}`}><strong>Reach</strong><span>{formatNumber(totalReach, true)} people</span><small>{totalImpressions !== null && totalImpressions !== 0 && totalReach !== null ? formatPercent((totalReach / totalImpressions) * 100) : "—"} of impressions unique</small></div>
        <span className={styles.funnelArrow} aria-hidden="true">→</span>
        <div className={`${styles.funnelStep} ${styles.clickStep}`}><strong>Clicks</strong><span>{formatNumber(totalClicks, true)}</span><small>CTR {formatPercent(ctr)}</small></div>
        <span className={styles.funnelArrow} aria-hidden="true">→</span>
        <div className={`${styles.funnelStep} ${styles.resultStep}`}><strong>Results</strong><span>{formatNumber(funnelResultCount, true)}</span><small>Cost / result {totalCostPerResult}</small></div>
      </section>

      <section className={styles.diagnosticsStrip}>
        <div>
          <strong>Diagnostics</strong>
          <span>{diagnostics ? `${diagnostics.alert_count} item${diagnostics.alert_count === 1 ? "" : "s"} to review` : "Summary unavailable"}</span>
        </div>
        {diagnostics?.alerts.slice(0, 2).map((alert, index) => (
          <button type="button" className={styles.diagnosticItem} key={`${alert.type}-${index}`} onClick={() => setSelectedRecord(alert)}>
            <span>{displayValue(alert.severity)}</span>{displayValue(alert.message)}
          </button>
        ))}
        <button type="button" className={styles.diagnosticLink} onClick={() => setLevel("diagnostics")}>View diagnostics <Icon name="arrow-right" /></button>
      </section>

      <DataCard title="Your ad hierarchy" description="Follow the levels from business to individual ads. Performance and health are shown on every row." action={<div className={styles.cardActions}>
        <AskAIButton
          scope="meta_ads"
          title="Campaign Analysis"
          data={{
            environment,
            level,
            rows: displayRows.slice(0, 20).map((row) => ({
              entity: recordName(row.entity),
              entity_id: recordId(row.entity),
              status: row.status,
              performance: {
                currency: row.metrics.currency,
                spend: row.metrics.spend,
                reach: row.metrics.reach,
                impressions: row.metrics.impressions,
                clicks: row.metrics.clicks,
                messages: row.metrics.messages,
                purchases: row.metrics.purchases,
                ctr: row.metrics.ctr,
                cpc: row.metrics.cpc,
                cpm: row.metrics.cpm,
                cost_per_result: row.metrics.costPerResult,
              },
              source_records: rowPerformance(row.entity, level, data.performance)
                .slice(0, 5)
                .map((item) => ({
                  date_start: item.date_start,
                  date_stop: item.date_stop,
                  currency: item.currency,
                  spend: item.spend,
                  reach: item.reach,
                  impressions: item.impressions,
                  clicks: item.clicks,
                  messaging_conversations_started: item.messaging_conversations_started,
                  purchases: item.purchases,
                  link_clicks: item.link_clicks,
                  leads: item.leads,
                })),
            })),
          }}
        />
        <button className={styles.exportButton} type="button" disabled={loading || displayRows.length === 0 || level === "diagnostics"} onClick={() => downloadCsv(displayRows, `meta-${level}.csv`)}><Icon name="download" /> Export CSV</button>
      </div>}>
        <nav className={styles.levelPath} aria-label="Hierarchy levels">
          {LEVELS.map((item, index) => (
            <span className={styles.pathItem} key={item.key}>
              {index > 0 && <Icon name="chevron-right" className={styles.pathChevron} />}
              <button type="button" className={level === item.key ? styles.currentLevel : ""} onClick={() => void navigateTo(item.key)}>{item.label}</button>
            </span>
          ))}
          <span className={styles.pathDivider} />
          <button type="button" className={level === "diagnostics" ? styles.currentLevel : ""} onClick={() => setLevel("diagnostics")}>Diagnostics</button>
        </nav>

        {breadcrumb.length > 0 && level !== "diagnostics" && (
          <div className={styles.breadcrumb}>
            <span>You are viewing:</span>
            <button type="button" onClick={() => void navigateTo("businesses")}>Businesses</button>
            {breadcrumb.map(({ key, name, nextLevel }) => (
              <span className={styles.breadcrumbPart} key={key}>
                <Icon name="chevron-right" />
                <button type="button" onClick={() => void navigateTo(nextLevel)}>{name}</button>
              </span>
            ))}
            <button className={styles.clearPath} type="button" onClick={() => void resetFilters()}>Clear path</button>
          </div>
        )}

        {loading && <p className={styles.loading} role="status">Loading Meta performance…</p>}
        {!loading && level !== "diagnostics" && displayRows.length === 0 && <EmptyState>No rows match these filters.</EmptyState>}
        {!loading && level !== "diagnostics" && displayRows.length > 0 && (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead><tr>
                <th>Entity</th><th>Status</th><th>Spend</th><th>Reach</th><th>Impressions</th>
                <th>Clicks</th><th>CTR</th><th>CPC</th><th>CPM</th><th>Results<br /><small>Messages / Purchases</small></th><th>Cost / result</th><th>Copy</th>
              </tr></thead>
              <tbody>
                {displayRows.map((row, index) => {
                  const rawJson = row.entity.raw_json ?? rowPerformance(row.entity, level, data.performance).find((item) => item.raw_json !== undefined)?.raw_json ?? null;
                  return (
                    <tr
                      key={`${recordId(row.entity)}-${index}`}
                      className={styles[row.health]}
                      onClick={() => showDetails(row)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          showDetails(row);
                        }
                      }}
                      tabIndex={0}
                      aria-label={`View details for ${recordName(row.entity)}`}
                    >
                      <td className={styles.entityCell}>
                        <span className={styles.healthDot} />
                        <span><strong>{recordName(row.entity)}</strong><small>{recordId(row.entity)}</small></span>
                        {level !== "ads" && <button className={styles.drillButton} type="button" title={`Open ${LEVELS[LEVELS.findIndex((item) => item.key === level) + 1]?.label ?? "details"}`} aria-label={`Explore ${recordName(row.entity)}`} onClick={(event) => { event.stopPropagation(); void drillDown(row.entity); }}><Icon name="arrow-right" /></button>}
                      </td>
                      <td><span className={`${styles.statusBadge} ${isPaused(row.status) ? styles.statusPaused : ""}`}>{row.status}</span><small className={`${styles.healthLabel} ${styles[`health_${row.health}`]}`}>{row.health === "good" ? "Good" : row.health === "waste" ? "Waste" : row.health === "watch" ? "Watch" : "Neutral"}</small></td>
                      <td>{formatMetricMoney(row.metrics, "spend")}</td>
                      <td>{formatNumber(row.metrics.reach, true)}</td>
                      <td>{formatNumber(row.metrics.impressions, true)}</td>
                      <td>{formatNumber(row.metrics.clicks, true)}</td>
                      <td>{formatPercent(row.metrics.ctr)}</td>
                      <td>{formatMetricMoney(row.metrics, "cpc")}</td>
                      <td>{formatMetricMoney(row.metrics, "cpm")}</td>
                      <td>{formatNumber(row.metrics.messages, true)} / {formatNumber(row.metrics.purchases, true)}</td>
                      <td>{formatMetricMoney(row.metrics, "costPerResult")}</td>
                      <td><CopyButton value={JSON.stringify({
                        entity: row.entity,
                        metrics: row.metrics,
                        performance_records: rowPerformance(row.entity, level, data.performance),
                        extracted_actions: {
                          messaging_conversations_started: row.metrics.messages,
                          purchases: row.metrics.purchases,
                          link_clicks: row.metrics.linkClicks,
                          leads: row.metrics.leads,
                        },
                        raw_json: rawJson,
                      }, null, 2)} stopPropagation /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {!loading && level === "diagnostics" && (
          diagnostics?.alerts.length
            ? <div className={styles.alertList}>{diagnostics.alerts.map((alert, index) => <button className={styles.alertRow} key={`${alert.type}-${index}`} type="button" onClick={() => setSelectedRecord(alert)}><span>{displayValue(alert.severity)}</span><strong>{displayValue(alert.type).replaceAll("_", " ")}</strong><span>{displayValue(alert.message)}</span><Icon name="chevron-right" /></button>)}</div>
            : <EmptyState>{diagnostics ? "No current issues need attention." : "Diagnostics are unavailable for this environment."}</EmptyState>
        )}
      </DataCard>

      <DetailDrawer
        title={selectedRecord ? `Details · ${recordId(selectedRecord)}` : "Details"}
        open={Boolean(selectedRecord)}
        onOpenChange={(open) => {
          if (!open) setSelectedRecord(null);
        }}
      >
        {selectedRecord && (
          <dl className={styles.detailFields}>
            {Object.entries(selectedRecord).map(([field, value]) => {
              const isJson = field.endsWith("_json") || (typeof value === "object" && value !== null);
              let formatted = displayValue(value);
              if (isJson) {
                try {
                  formatted = JSON.stringify(typeof value === "string" ? JSON.parse(value) : value, null, 2);
                } catch {
                  formatted = String(value);
                }
              }
              return <div className={styles.detailField} key={field}><dt>{field}</dt><dd><span className={isJson ? styles.jsonValue : undefined}>{formatted}</span>{value !== null && value !== undefined && <CopyButton value={formatted} />}</dd></div>;
            })}
          </dl>
        )}
      </DetailDrawer>
    </div>
  );
}
