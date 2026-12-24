"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AskAIButton, CopyButton, DataCard, DetailDrawer, EmptyState, Icon, Modal, PageHeading } from "@/components/ui";
import { metaHierarchyApi } from "./api";
import styles from "./MetaHierarchyFeature.module.css";
import type {
  MetaDiagnosticsResponse,
  MetaBreakdownGroup,
  MetaBreakdownRow,
  MetaEnvironment,
  MetaEntityLevel,
  MetaExtractRun,
  MetaHierarchyFilters,
  MetaCrudNodeType,
  MetaLocalNodeFields,
  MetaPerformanceRow,
  MetaRecord,
  MetaSnapshotComparison,
  MetaTreeResponse,
} from "./types";

type HierarchyLevel = "businesses" | "accounts" | "campaigns" | "adsets" | "ads" | "diagnostics";
type StatusFilter = "all" | "active" | "paused" | "attention";
type ResultsFilter = "all" | "has_results" | "no_results";
type HealthFilter = "all" | "warnings";
type Verdict = "Scale" | "Watch" | "Stop / Fix" | "No Data";

interface ExplorerData {
  businesses: MetaRecord[];
  adAccounts: MetaRecord[];
  campaigns: MetaRecord[];
  adsets: MetaRecord[];
  ads: MetaRecord[];
  pages: MetaRecord[];
  performance: MetaPerformanceRow[];
  diagnostics: MetaDiagnosticsResponse | null;
}

interface NodeDialogState {
  mode: "add" | "edit";
  nodeType: MetaCrudNodeType;
  record: MetaRecord | null;
  fields: MetaLocalNodeFields & { parent_id?: string };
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
  ctr: number | null;
  cpc: number | null;
  cpm: number | null;
  costPerResult: number | null;
}

interface DisplayRow {
  entity: MetaRecord;
  metrics: Metrics;
  health: "good" | "waste" | "watch" | "neutral";
  status: string;
  verdict: Verdict;
}

const EMPTY_DATA: ExplorerData = {
  businesses: [],
  adAccounts: [],
  campaigns: [],
  adsets: [],
  ads: [],
  pages: [],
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
const INSPECTOR_BREAKDOWN_TABS: Array<{ value: MetaBreakdownGroup; label: string }> = [
  { value: "demographics", label: "Age/Gender" },
  { value: "geo", label: "Geo" },
  { value: "placement", label: "Placement" },
  { value: "device", label: "Device" },
  { value: "hourly", label: "Hourly" },
];

const NUMBER_FORMAT = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const INTEGER_FORMAT = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });
const TARGET_CPR_KEY = "meta-hierarchy-target-cpr";

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function comparisonCell(value: string | null) {
  return value === null
    ? <span title="Not returned by Meta">—</span>
    : value;
}

function comparisonDelta(value: string | null, money: boolean) {
  if (value === null) return <span title="Not returned by Meta">—</span>;
  if (/^-?0(?:\.0+)?$/.test(value)) return "0";
  return `${value.startsWith("-") ? "-" : "+"}${money ? "$" : ""}${value.replace(/^-/, "")}`;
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

function missingValue(label = "Not returned by Meta") {
  return <span title={label}>—</span>;
}

function formatNumber(value: number | null, integer = false) {
  if (value === null) return missingValue();
  return (integer ? INTEGER_FORMAT : NUMBER_FORMAT).format(value);
}

function formatPercent(value: number | null) {
  return value === null ? missingValue() : `${NUMBER_FORMAT.format(value)}%`;
}

function formatMoney(value: number | null, currency: string | null) {
  if (value === null) return missingValue();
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
    ctr: metrics.ctr,
    cpc: metrics.cpc,
    cpm: metrics.cpm,
    costPerResult: metrics.costPerResult,
  }];
}

function formatMultiCurrency(rows: DisplayRow[], valueFor: (metrics: CurrencyMetrics) => number | null) {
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
  if (groups.size === 0) return missingValue();
  return <>{[...groups.values()].map(({ currency, values }, index) => (
    <span key={`${currency ?? "unknown"}-${index}`}>
      {index > 0 ? " · " : ""}
      {formatMoney(values.reduce((total, value) => total + value, 0), currency)}
    </span>
  ))}</>;
}

function formatGroupedRatio(
  rows: DisplayRow[],
  numerator: (metrics: CurrencyMetrics) => number | null,
  denominator: (metrics: CurrencyMetrics) => number | null,
  multiplier = 1,
){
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
  if (groups.size === 0) return missingValue();
  return <>{[...groups.values()].map(({ currency, top, bottom }, index) => (
    <span key={`${currency ?? "unknown"}-${index}`}>
      {index > 0 ? " · " : ""}
      {bottom === 0
        ? <span title="Not available when the denominator is zero">—</span>
        : formatMoney((top / bottom) * multiplier, currency)}
    </span>
  ))}</>;
}

function formatMetricMoney(metrics: Metrics, key: "spend" | "cpc" | "cpm" | "costPerResult") {
  const groups = currencyGroups(metrics).map((group) => {
    let value: number | null;
    if (key === "spend") {
      value = group.spend;
    } else if (key === "cpc") {
      value = group.cpc ?? (group.spend !== null && group.clicks !== null && group.clicks !== 0 ? group.spend / group.clicks : null);
    } else if (key === "cpm") {
      value = group.cpm ?? (group.spend !== null && group.impressions !== null && group.impressions !== 0
        ? (group.spend / group.impressions) * 1000
        : null);
    } else {
      const results = group.messages === null && group.purchases === null ? null : (group.messages ?? 0) + (group.purchases ?? 0);
      value = group.costPerResult ?? (group.spend !== null && results !== null && results > 0 ? group.spend / results : null);
    }
    return value === null ? null : { value, currency: group.currency };
  }).filter((value): value is { value: number; currency: string | null } => value !== null);
  if (!groups.length) return missingValue();
  const unique = [...new Map(groups.map((group) => [
    `${group.value}:${group.currency ?? ""}`,
    group,
  ])).values()];
  return <>{unique.map((group, index) => (
    <span key={`${group.value}-${group.currency ?? "unknown"}-${index}`}>
      {index > 0 ? " · " : ""}
      {formatMoney(group.value, group.currency)}
    </span>
  ))}</>;
}

function recordId(row: MetaRecord): string {
  const keys = ["entity_id", "ad_id", "adset_id", "campaign_id", "ad_account_id", "business_id"];
  const key = keys.find((candidate) => row[candidate] !== null && row[candidate] !== undefined);
  return key ? displayValue(row[key]) : "Record";
}

function recordIdForLevel(row: MetaRecord, level: HierarchyLevel): string {
  const keys: Partial<Record<HierarchyLevel, string>> = {
    businesses: "business_id",
    accounts: "ad_account_id",
    campaigns: "campaign_id",
    adsets: "adset_id",
    ads: "ad_id",
  };
  const key = keys[level];
  if (key && row[key] !== null && row[key] !== undefined) {
    return displayValue(row[key]);
  }
  return recordId(row);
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
    ctr: group.length === 1 ? numericValue(group[0].ctr) : null,
    cpc: group.length === 1 ? numericValue(group[0].cpc) : null,
    cpm: group.length === 1 ? numericValue(group[0].cpm) : null,
    costPerResult: group.length === 1 ? numericValue(group[0].cost_per_result) : null,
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
    ctr: rows.length === 1 && numericValue(rows[0].ctr) !== null
      ? numericValue(rows[0].ctr)
      : impressions !== null && impressions !== 0 && clicks !== null ? (clicks / impressions) * 100 : null,
    cpc: rows.length === 1 && numericValue(rows[0].cpc) !== null
      ? numericValue(rows[0].cpc)
      : clicks !== null && clicks !== 0 && spend !== null ? spend / clicks : null,
    cpm: rows.length === 1 && numericValue(rows[0].cpm) !== null
      ? numericValue(rows[0].cpm)
      : impressions !== null && impressions !== 0 && spend !== null ? (spend / impressions) * 1000 : null,
    costPerResult: rows.length === 1 && numericValue(rows[0].cost_per_result) !== null
      ? numericValue(rows[0].cost_per_result)
      : results > 0 && spend !== null ? spend / results : null,
  };
}

function getVerdict(metrics: Metrics, target: number | null): Verdict {
  if (metrics.spend === null && metrics.impressions === null
    && metrics.clicks === null && metrics.messages === null && metrics.purchases === null) {
    return "No Data";
  }
  const results = (metrics.messages ?? 0) + (metrics.purchases ?? 0);
  if (results > 0 && target !== null && metrics.costPerResult !== null
    && metrics.costPerResult <= target) return "Scale";
  if (results > 0 && target !== null && metrics.costPerResult !== null
    && metrics.costPerResult <= target * 1.25) return "Watch";
  if ((metrics.spend !== null && metrics.spend > 0 && results === 0)
    || (target !== null && metrics.costPerResult !== null
      && metrics.costPerResult > target * 1.25)) return "Stop / Fix";
  return "Watch";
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
  const environment: MetaEnvironment = "production";
  const [extractRunId, setExtractRunId] = useState(() => (
    typeof window === "undefined"
      ? "latest"
      : new URLSearchParams(window.location.search).get("extract_run_id") || "latest"
  ));
  const [extractRuns, setExtractRuns] = useState<MetaExtractRun[]>([]);
  const initialRunId = useRef(extractRunId);
  const [targetCpr, setTargetCpr] = useState(() => (
    typeof window === "undefined" ? "" : window.localStorage.getItem(TARGET_CPR_KEY) ?? ""
  ));
  const [timeWindow, setTimeWindow] = useState("7D");
  const [customOpen, setCustomOpen] = useState(false);
  const [customDateStart, setCustomDateStart] = useState("");
  const [customDateStop, setCustomDateStop] = useState("");
  const timeWindowRef = useRef({ value: "7D", dateStart: "", dateStop: "" });
  const [businessDraft, setBusinessDraft] = useState("");
  const [accountDraft, setAccountDraft] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [statusDraft, setStatusDraft] = useState<StatusFilter>("all");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [resultsDraft, setResultsDraft] = useState<ResultsFilter>("all");
  const [resultsFilter, setResultsFilter] = useState<ResultsFilter>("all");
  const [healthDraft, setHealthDraft] = useState<HealthFilter>("all");
  const [healthFilter, setHealthFilter] = useState<HealthFilter>("all");
  const [filters, setFilters] = useState<MetaHierarchyFilters>({});
  const [level, setLevel] = useState<HierarchyLevel>("businesses");
  const [data, setData] = useState<ExplorerData>(EMPTY_DATA);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [selectedRecord, setSelectedRecord] = useState<MetaRecord | null>(null);
  const [drawerBreakdownGroup, setDrawerBreakdownGroup] = useState<MetaBreakdownGroup>("demographics");
  const [drawerBreakdownRows, setDrawerBreakdownRows] = useState<MetaBreakdownRow[]>([]);
  const [drawerBreakdownLoading, setDrawerBreakdownLoading] = useState(false);
  const [drawerBreakdownError, setDrawerBreakdownError] = useState("");
  const [nodeDialog, setNodeDialog] = useState<NodeDialogState | null>(null);
  const [metricsDialog, setMetricsDialog] = useState<DisplayRow | null>(null);
  const [metricsDraft, setMetricsDraft] = useState<Record<string, string>>({});
  const [writing, setWriting] = useState(false);
  const [duplicateLabel, setDuplicateLabel] = useState("");
  const renameInput = useRef<HTMLInputElement>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [baseRunId, setBaseRunId] = useState("");
  const [targetRunId, setTargetRunId] = useState("");
  const [comparison, setComparison] = useState<MetaSnapshotComparison | null>(null);
  const [comparisonError, setComparisonError] = useState("");
  const requestId = useRef(0);
  const targetCprValue = targetCpr.trim() && Number.isFinite(Number(targetCpr)) && Number(targetCpr) >= 0
    ? Number(targetCpr)
    : null;

  useEffect(() => {
    if (!targetCpr.trim() || !Number.isFinite(Number(targetCpr)) || Number(targetCpr) < 0) {
      window.localStorage.removeItem(TARGET_CPR_KEY);
      return;
    }
    window.localStorage.setItem(TARGET_CPR_KEY, String(Number(targetCpr)));
  }, [targetCpr]);

  const loadData = useCallback(async (
    nextEnvironment: MetaEnvironment,
    nextFilters: MetaHierarchyFilters,
    nextRunId: string,
  ) => {
    const currentRequest = ++requestId.current;
    setLoading(true);
    setError("");
    const runQuery = nextRunId === "latest" ? undefined : nextRunId;
    const results = await Promise.allSettled([
      metaHierarchyApi.businesses(nextEnvironment),
      metaHierarchyApi.adAccounts(nextEnvironment, nextFilters.business_id),
      metaHierarchyApi.campaigns(nextEnvironment, nextFilters),
      metaHierarchyApi.adsets(nextEnvironment, nextFilters),
      metaHierarchyApi.ads(nextEnvironment, nextFilters),
      metaHierarchyApi.performance(
        nextEnvironment, nextFilters, "account", runQuery,
        timeWindowRef.current.value === "Custom" ? undefined : timeWindowRef.current.value,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStart : undefined,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStop : undefined,
      ),
      metaHierarchyApi.performance(
        nextEnvironment, nextFilters, "campaign", runQuery,
        timeWindowRef.current.value === "Custom" ? undefined : timeWindowRef.current.value,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStart : undefined,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStop : undefined,
      ),
      metaHierarchyApi.performance(
        nextEnvironment, nextFilters, "adset", runQuery,
        timeWindowRef.current.value === "Custom" ? undefined : timeWindowRef.current.value,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStart : undefined,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStop : undefined,
      ),
      metaHierarchyApi.performance(
        nextEnvironment, nextFilters, "ad", runQuery,
        timeWindowRef.current.value === "Custom" ? undefined : timeWindowRef.current.value,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStart : undefined,
        timeWindowRef.current.value === "Custom" ? timeWindowRef.current.dateStop : undefined,
      ),
      metaHierarchyApi.diagnostics(nextEnvironment, runQuery),
      metaHierarchyApi.tree({
        environment: nextEnvironment,
        business_id: nextFilters.business_id,
        ad_account_id: nextFilters.ad_account_id,
        extract_run_id: runQuery,
      }),
      metaHierarchyApi.pages(nextEnvironment, nextFilters.business_id),
    ]);
    if (currentRequest !== requestId.current) return;

    const failures: string[] = [];
    results.forEach((result, index) => {
      if (result.status === "rejected") {
        failures.push(`${["businesses", "ad accounts", "campaigns", "ad sets", "ads", "account metrics", "campaign metrics", "ad set metrics", "ad metrics", "diagnostics", "snapshot hierarchy", "pages"][index]}: ${result.reason instanceof Error ? result.reason.message : "The request failed."}`);
      }
    });
    const valueAt = <T,>(index: number, fallback: T): T => {
      const result = results[index];
      return result.status === "fulfilled" ? result.value as T : fallback;
    };
    const snapshotTree = valueAt<MetaTreeResponse | null>(10, null);
    const snapshotBusinesses = snapshotTree?.businesses ?? [];
    const snapshotAccounts = snapshotBusinesses.flatMap((business) => business.ad_accounts ?? []);
    const snapshotCampaigns = snapshotAccounts
      .flatMap((account) => account.campaigns ?? [])
      .filter((campaign) =>
        (!nextFilters.ad_account_id || campaign.ad_account_id === nextFilters.ad_account_id)
        && (!nextFilters.business_id || campaign.business_id === nextFilters.business_id));
    const snapshotAdsets = snapshotCampaigns
      .flatMap((campaign) => campaign.adsets ?? [])
      .filter((adset) =>
        (!nextFilters.ad_account_id || adset.ad_account_id === nextFilters.ad_account_id)
        && (!nextFilters.campaign_id || adset.campaign_id === nextFilters.campaign_id));
    const snapshotAds = snapshotAdsets
      .flatMap((adset) => adset.ads ?? [])
      .filter((ad) =>
        (!nextFilters.ad_account_id || ad.ad_account_id === nextFilters.ad_account_id)
        && (!nextFilters.campaign_id || ad.campaign_id === nextFilters.campaign_id)
        && (!nextFilters.adset_id || ad.adset_id === nextFilters.adset_id));
    setData({
      businesses: snapshotTree ? snapshotBusinesses : valueAt(0, []),
      adAccounts: snapshotTree ? snapshotAccounts : valueAt(1, []),
      campaigns: snapshotTree ? snapshotCampaigns : valueAt(2, []),
      adsets: snapshotTree ? snapshotAdsets : valueAt(3, []),
      ads: snapshotTree ? snapshotAds : valueAt(4, []),
      pages: snapshotTree ? snapshotTree.pages ?? [] : valueAt(11, []),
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
    metaHierarchyApi.extractRuns().then(setExtractRuns).catch((loadError: unknown) => {
      setError(loadError instanceof Error ? loadError.message : "Extract runs could not be loaded.");
    });
    const timer = window.setTimeout(() => void loadData("production", {}, initialRunId.current), 0);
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
      case "campaigns": return data.campaigns.filter((row) =>
        (!filters.business_id || row.business_id === filters.business_id)
        && (!filters.ad_account_id || row.ad_account_id === filters.ad_account_id));
      case "adsets": return data.adsets.filter((row) =>
        (!filters.business_id || row.business_id === filters.business_id)
        && (!filters.ad_account_id || row.ad_account_id === filters.ad_account_id)
        && (!filters.campaign_id || row.campaign_id === filters.campaign_id));
      case "ads": return data.ads.filter((row) =>
        (!filters.business_id || row.business_id === filters.business_id)
        && (!filters.ad_account_id || row.ad_account_id === filters.ad_account_id)
        && (!filters.campaign_id || row.campaign_id === filters.campaign_id)
        && (!filters.adset_id || row.adset_id === filters.adset_id));
      case "diagnostics": return [];
    }
  }, [data, filters, level]);

  const displayRows = useMemo(() => levelEntities.map((entity) => {
    const metrics = metricsFor(entity, level, data.performance);
    const status = statusValue(entity);
    const health = getHealth(metrics, status);
    return { entity, metrics, status, health, verdict: getVerdict(metrics, targetCprValue) };
  }).filter((row) => matchesStatus(row, statusFilter))
    .filter(({ metrics }) => {
      if (resultsFilter === "all") return true;
      const results = (metrics.messages ?? 0) + (metrics.purchases ?? 0);
      return resultsFilter === "has_results" ? results > 0 : results <= 0;
    })
    .filter(({ health }) => healthFilter === "all" || health === "watch" || health === "waste")
    .filter(({ entity }) => !search || Object.values(entity).some((value) => displayValue(value).toLowerCase().includes(search.toLowerCase()))),
  [data.performance, healthFilter, level, levelEntities, resultsFilter, search, statusFilter, targetCprValue]);

  const totalMessages = sumValues(displayRows.map(({ metrics }) => metrics.messages));
  const totalPurchases = sumValues(displayRows.map(({ metrics }) => metrics.purchases));
  const totalSpend = formatMultiCurrency(displayRows, (metrics) => metrics.spend);
  const totalCostPerResult = formatGroupedRatio(
    displayRows,
    (metrics) => metrics.spend,
    (metrics) => metrics.messages === null && metrics.purchases === null ? null : (metrics.messages ?? 0) + (metrics.purchases ?? 0),
  );
  const funnelResultCount = totalMessages === null && totalPurchases === null ? null : (totalMessages ?? 0) + (totalPurchases ?? 0);
  const resultTone = funnelResultCount !== null && funnelResultCount > 0
    ? "good"
    : displayRows.some(({ metrics }) => metrics.spend !== null && metrics.spend > 0)
      ? "bad"
      : "neutral";
  const selectedLevelHasPerformance = levelEntities.some(
    (entity) => rowPerformance(entity, level, data.performance).length > 0,
  );

  async function applyFilters() {
    const nextFilters: MetaHierarchyFilters = {};
    if (businessDraft) nextFilters.business_id = businessDraft;
    if (accountDraft) nextFilters.ad_account_id = accountDraft;
    const nextLevel: HierarchyLevel = accountDraft ? "campaigns" : businessDraft ? "accounts" : "businesses";
    setFilters(nextFilters);
    setLevel(nextLevel);
    setSearch(searchDraft.trim());
    setStatusFilter(statusDraft);
    setResultsFilter(resultsDraft);
    setHealthFilter(healthDraft);
    await loadData(environment, nextFilters, extractRunId);
  }

  function chooseTimeWindow(windowValue: string) {
    setTimeWindow(windowValue);
    timeWindowRef.current.value = windowValue;
    if (windowValue === "Custom") {
      setCustomOpen((open) => !open);
      return;
    }
    setCustomOpen(false);
    void loadData(environment, filters, extractRunId);
  }

  function applyCustomWindow() {
    if (!customDateStart || !customDateStop || customDateStart > customDateStop) {
      setError("Choose a valid custom date range.");
      return;
    }
    setError("");
    timeWindowRef.current = {
      value: "Custom",
      dateStart: customDateStart,
      dateStop: customDateStop,
    };
    void loadData(environment, filters, extractRunId);
  }

  async function resetFilters() {
    setBusinessDraft("");
    setAccountDraft("");
    setSearchDraft("");
    setSearch("");
    setStatusDraft("all");
    setStatusFilter("all");
    setResultsDraft("all");
    setResultsFilter("all");
    setHealthDraft("all");
    setHealthFilter("all");
    setFilters({});
    setLevel("businesses");
    await loadData(environment, {}, extractRunId);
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
    await loadData(environment, nextFilters, extractRunId);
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
    await loadData(environment, nextFilters, extractRunId);
  }

  function showDetails(row: DisplayRow) {
    const performance = rowPerformance(row.entity, level, data.performance);
    const entityLevel = levelOf(level);
    const entityIdKey = level === "campaigns" ? "campaign_id"
      : level === "adsets" ? "adset_id" : level === "ads" ? "ad_id" : "entity_id";
    const extractedActions = {
      messaging_conversations_started: row.metrics.messages,
      purchases: row.metrics.purchases,
      link_clicks: row.metrics.linkClicks,
      leads: row.metrics.leads,
    };
    setSelectedRecord({
      ...row.entity,
      _meta_entity_level: entityLevel,
      _meta_entity_id: row.entity[entityIdKey] ?? null,
      performance_metrics: row.metrics,
      performance_records: performance,
      extracted_actions: extractedActions,
      raw_json: row.entity.raw_json ?? performance.find((item) => item.raw_json !== undefined)?.raw_json ?? null,
    });
  }

  useEffect(() => {
    const entityLevel = selectedRecord?._meta_entity_level as MetaEntityLevel | null | undefined;
    const entityId = selectedRecord?._meta_entity_id;
    let active = true;
    const timer = window.setTimeout(() => {
      if (!selectedRecord || !entityLevel || entityId === null || entityId === undefined) {
        setDrawerBreakdownRows([]);
        setDrawerBreakdownError("");
        setDrawerBreakdownLoading(false);
        return;
      }
      setDrawerBreakdownLoading(true);
      setDrawerBreakdownError("");
      metaHierarchyApi.analyticsBreakdowns({
        environment,
        breakdown_group: drawerBreakdownGroup,
        entity_level: entityLevel,
        entity_id: String(entityId),
        ad_account_id: typeof selectedRecord.ad_account_id === "string"
          ? selectedRecord.ad_account_id
          : undefined,
        extract_run_id: extractRunId === "latest" ? undefined : extractRunId,
        time_window: timeWindowRef.current.value,
        date_start: timeWindowRef.current.value === "Custom"
          ? timeWindowRef.current.dateStart : undefined,
        date_stop: timeWindowRef.current.value === "Custom"
          ? timeWindowRef.current.dateStop : undefined,
      }).then((rows) => {
        if (active) setDrawerBreakdownRows(rows);
      }).catch((loadError: unknown) => {
        if (active) setDrawerBreakdownError(
          loadError instanceof Error ? loadError.message : "Entity breakdowns could not be loaded.",
        );
      }).finally(() => {
        if (active) setDrawerBreakdownLoading(false);
      });
    }, 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [drawerBreakdownGroup, environment, extractRunId, selectedRecord, timeWindow]);

  async function extractEntityBreakdowns() {
    if (!selectedRecord) return;
    const entityLevel = selectedRecord._meta_entity_level as MetaEntityLevel | null | undefined;
    const entityId = selectedRecord._meta_entity_id;
    if (!entityLevel || entityId === null || entityId === undefined) return;
    setWriting(true);
    setDrawerBreakdownError("");
    try {
      const response = await metaHierarchyApi.extractBreakdowns({
        environment,
        ad_account_id: typeof selectedRecord.ad_account_id === "string"
          ? selectedRecord.ad_account_id : undefined,
        entity_level: entityLevel,
        entity_id: String(entityId),
        breakdown_groups: [drawerBreakdownGroup],
        date_preset: "last_30d",
      });
      if (response.extract_run_id) {
        setExtractRunId(response.extract_run_id);
        setExtractRuns(await metaHierarchyApi.extractRuns(environment));
        const url = new URL(window.location.href);
        url.searchParams.set("extract_run_id", response.extract_run_id);
        window.history.replaceState(null, "", url);
        await loadData(environment, filters, response.extract_run_id);
      }
      const returned = response.counts.meta_returned ?? 0;
      const saved = response.counts.breakdowns_saved ?? response.counts.breakdowns ?? 0;
      const firstError = response.errors?.[0];
      setActionMessage(
        response.status === "ok"
          ? `Breakdown extraction complete: Meta returned ${returned} rows; ${saved} rows were saved to MySQL.`
          : `Breakdown extraction ${response.status}: Meta returned ${returned} rows; ${saved} rows were saved to MySQL.${firstError ? ` ${firstError.code}: ${firstError.message}` : ""}`,
      );
    } catch (extractError) {
      setDrawerBreakdownError(extractError instanceof Error
        ? extractError.message : "Entity breakdown extraction failed.");
    } finally {
      setWriting(false);
    }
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
  const inspectedMetrics = selectedRecord?.performance_metrics as Metrics | undefined;
  const selectedRun = extractRunId === "all"
    ? undefined
    : extractRuns.find((run) => run.id === extractRunId)
      ?? (extractRunId === "latest" ? extractRuns[0] : undefined);
  const selectedSnapshotId = selectedRun?.id;

  function nodeTypeFor(currentLevel: HierarchyLevel): MetaCrudNodeType | null {
    if (currentLevel === "businesses") return "business";
    if (currentLevel === "accounts") return "ad_account";
    if (currentLevel === "campaigns") return "campaign";
    if (currentLevel === "adsets") return "adset";
    if (currentLevel === "ads") return "ad";
    return null;
  }

  function parentFor(currentLevel: HierarchyLevel): string {
    if (currentLevel === "accounts") return filters.business_id ?? "";
    if (currentLevel === "campaigns") return filters.ad_account_id ?? "";
    if (currentLevel === "adsets") return filters.campaign_id ?? "";
    if (currentLevel === "ads") return filters.adset_id ?? "";
    return "";
  }

  function openNodeDialog(mode: NodeDialogState["mode"], record: MetaRecord | null = null) {
    const nodeType = nodeTypeFor(level);
    if (!nodeType) return;
    setNodeDialog({
      mode,
      nodeType,
      record,
      fields: {
        name: mode === "edit" && record ? recordName(record) : "",
        status: mode === "edit" && record
          ? String(record.status ?? record.account_status ?? "")
          : null,
        currency: mode === "edit" && record && typeof record.currency === "string"
          ? record.currency
          : undefined,
        parent_id: mode === "add" && nodeType !== "business" ? parentFor(level) : undefined,
      },
    });
  }

  async function saveNode() {
    if (!nodeDialog) return;
    setWriting(true);
    setError("");
    try {
      const { mode, nodeType, record, fields } = nodeDialog;
      if (mode === "add") {
        await metaHierarchyApi.createLocalNode(nodeType, {
          ...fields,
          environment,
        });
      } else {
        await metaHierarchyApi.updateLocalNode(
          nodeType,
          recordId(record ?? {}),
          environment,
          fields,
        );
      }
      setNodeDialog(null);
      setExtractRunId("all");
      const url = new URL(window.location.href);
      url.searchParams.set("extract_run_id", "all");
      window.history.replaceState(null, "", url);
      await loadData(environment, filters, "all");
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The local record could not be saved.");
    } finally {
      setWriting(false);
    }
  }

  async function duplicateNode(row: MetaRecord) {
    const nodeType = nodeTypeFor(level);
    if (!nodeType) return;
    setWriting(true);
    setError("");
    try {
      await metaHierarchyApi.duplicateLocalNode(
        nodeType,
        recordId(row),
        environment,
        true,
      );
      setExtractRunId("all");
      const url = new URL(window.location.href);
      url.searchParams.set("extract_run_id", "all");
      window.history.replaceState(null, "", url);
      await loadData(environment, filters, "all");
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The local copy could not be created.");
    } finally {
      setWriting(false);
    }
  }

  async function deleteNode(row: MetaRecord) {
    const nodeType = nodeTypeFor(level);
    if (!nodeType || !window.confirm(`Delete ${recordName(row)} and its stored children from this MySQL workspace?`)) return;
    setWriting(true);
    setError("");
    try {
      await metaHierarchyApi.deleteLocalNode(nodeType, recordIdForLevel(row, level), environment);
      setExtractRunId("all");
      const url = new URL(window.location.href);
      url.searchParams.set("extract_run_id", "all");
      window.history.replaceState(null, "", url);
      await loadData(environment, filters, "all");
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The local record could not be deleted.");
    } finally {
      setWriting(false);
    }
  }

  function startMetricsEdit(row: DisplayRow) {
    setMetricsDraft({
      spend: row.metrics.spend?.toString() ?? "",
      impressions: row.metrics.impressions?.toString() ?? "",
      reach: row.metrics.reach?.toString() ?? "",
      clicks: row.metrics.clicks?.toString() ?? "",
      ctr: row.metrics.ctr?.toString() ?? "",
      cpc: row.metrics.cpc?.toString() ?? "",
      cpm: row.metrics.cpm?.toString() ?? "",
      messaging_conversations: row.metrics.messages?.toString() ?? "",
      purchases: row.metrics.purchases?.toString() ?? "",
      cost_per_result: row.metrics.costPerResult?.toString() ?? "",
    });
    setMetricsDialog(row);
  }

  async function saveMetrics() {
    if (!metricsDialog || !selectedSnapshotId) return;
    setWriting(true);
    setError("");
    try {
      const entityLevel = levelOf(level);
      if (!entityLevel) return;
      const idKey = level === "campaigns" ? "campaign_id"
        : level === "adsets" ? "adset_id" : "ad_id";
      const entityId = String(metricsDialog.entity[idKey] ?? recordId(metricsDialog.entity));
      await metaHierarchyApi.updateMetrics(entityLevel, entityId, {
        extract_run_id: selectedSnapshotId,
        ...Object.fromEntries(
          Object.entries(metricsDraft).map(([field, value]) => [field, value.trim() || null]),
        ),
      });
      setMetricsDialog(null);
      await loadData(environment, filters, extractRunId);
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "Metrics could not be saved.");
    } finally {
      setWriting(false);
    }
  }

  async function duplicateSnapshot() {
    if (!selectedSnapshotId) {
      setActionMessage("No real snapshot is available to duplicate.");
      setError("No snapshot exists. Extract data first.");
      return;
    }
    setWriting(true);
    setError("");
    try {
      const result = await metaHierarchyApi.duplicateExtractRun(
        selectedSnapshotId,
        duplicateLabel.trim() || undefined,
      );
      const runs = await metaHierarchyApi.extractRuns(environment);
      setExtractRuns(runs);
      setExtractRunId(result.extract_run_id);
      setDuplicateLabel("");
      const url = new URL(window.location.href);
      url.searchParams.set("extract_run_id", result.extract_run_id);
      window.history.replaceState(null, "", url);
      await loadData(environment, filters, result.extract_run_id);
      setActionMessage(`Snapshot duplicated successfully as "${result.label}".`);
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The snapshot copy could not be created.");
    } finally {
      setWriting(false);
    }
  }

  async function renameSnapshot() {
    const label = renameInput.current?.value.trim();
    if (!selectedSnapshotId) {
      setActionMessage("No real snapshot is available to rename.");
      setError("Rename disabled: no snapshot exists.");
      return;
    }
    if (!label) {
      setActionMessage("Enter a snapshot name before renaming.");
      setError("Snapshot name is required.");
      return;
    }
    setWriting(true);
    setError("");
    try {
      await metaHierarchyApi.renameExtractRun(selectedSnapshotId, label);
      setExtractRuns(await metaHierarchyApi.extractRuns(environment));
      setActionMessage(`Snapshot renamed successfully to "${label}".`);
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The snapshot could not be renamed.");
    } finally {
      setWriting(false);
    }
  }

  async function compareSnapshots() {
    if (!baseRunId || !targetRunId || baseRunId === targetRunId) {
      setComparisonError("Choose two different snapshots.");
      return;
    }
    setComparisonError("");
    try {
      setComparison(await metaHierarchyApi.compareExtractRuns(baseRunId, targetRunId));
      setActionMessage("Snapshot comparison completed.");
    } catch (compareError) {
      setComparisonError(compareError instanceof Error ? compareError.message : "Snapshots could not be compared.");
      setComparison(null);
    }
  }

  async function deleteSnapshot() {
    if (!selectedSnapshotId || !selectedRun?.is_local_copy
      || !window.confirm("Delete this Local Copy snapshot? The original snapshot will remain unchanged.")) return;
    setWriting(true);
    setError("");
    try {
      await metaHierarchyApi.deleteExtractRun(selectedSnapshotId);
      const runs = await metaHierarchyApi.extractRuns(environment);
      setExtractRuns(runs);
      setExtractRunId("latest");
      const url = new URL(window.location.href);
      url.searchParams.delete("extract_run_id");
      window.history.replaceState(null, "", url);
      await loadData(environment, filters, "latest");
      setActionMessage("Local Copy snapshot deleted successfully.");
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The Local Copy could not be deleted.");
    } finally {
      setWriting(false);
    }
  }

  return (
    <div className={styles.feature}>
      <PageHeading eyebrow="META ADS" title="Performance overview" description="A clear path from spend to outcomes, with the numbers shown beside each part of your ad account." />

      <DataCard title="Smart filters" description="Choose what to review, then apply your filters.">
        <div className={styles.filterBar}>
          <label className={styles.filterField}>
            <span>Snapshot / Extract Run</span>
            <select value={extractRunId} onChange={(event) => {
              const nextRunId = event.target.value;
              setExtractRunId(nextRunId);
              const url = new URL(window.location.href);
              if (nextRunId === "latest") url.searchParams.delete("extract_run_id");
              else url.searchParams.set("extract_run_id", nextRunId);
              window.history.replaceState(null, "", url);
              void loadData(environment, filters, nextRunId);
            }}>
              <option value="latest">Latest</option>
              <option value="all">All stored / Legacy</option>
              {extractRuns.map((run) => <option value={run.id} key={run.id}>{run.label}</option>)}
            </select>
          </label>
          <div className={styles.snapshotActions}>
              <label className={styles.filterField}>
                <span>Duplicate name</span>
                <input value={duplicateLabel} onChange={(event) => setDuplicateLabel(event.target.value)} placeholder="Auto-name copy" />
              </label>
              <button className={styles.secondaryButton} type="button" disabled={!selectedSnapshotId || writing} onClick={() => void duplicateSnapshot()}>Duplicate</button>
              <label className={styles.filterField}>
                <span>Rename snapshot</span>
                <input key={selectedRun?.id ?? "none"} ref={renameInput} defaultValue={selectedRun?.label ?? ""} disabled={!selectedSnapshotId || writing} />
              </label>
              <button className={styles.secondaryButton} type="button" disabled={!selectedSnapshotId || writing} onClick={() => void renameSnapshot()}>Rename</button>
              {selectedRun?.is_local_copy && <button className={styles.iconButton} type="button" aria-label="Delete Local Copy snapshot" title="Delete Local Copy snapshot" disabled={writing} onClick={() => void deleteSnapshot()}><Icon name="trash" /></button>}
              {selectedRun?.is_local_copy && <span className={styles.localCopyBadge}>Local Copy</span>}
          </div>
          <button className={styles.secondaryButton} type="button" onClick={() => {
            setComparison(null);
            setComparisonError("");
            setBaseRunId(extractRuns[0]?.id ?? "");
            setTargetRunId(extractRuns[1]?.id ?? extractRuns[0]?.id ?? "");
            setCompareOpen(true);
          }}>Compare Snapshots</button>
          <label className={styles.filterField}>
            <span>Target CPR ($)</span>
            <input type="number" min="0" step="0.01" value={targetCpr} onChange={(event) => setTargetCpr(event.target.value)} placeholder="Optional" />
          </label>
          <div className={styles.timeWindowField}>
              <span>Time Window</span>
              <div className={styles.timePills} role="group" aria-label="Time window">
                {["1H", "1D", "7D", "15D", "20D", "25D", "30D", "Custom"].map((item) => (
                  <button
                    type="button"
                    key={item}
                    className={styles.timePill}
                    aria-pressed={timeWindow === item}
                    onClick={() => chooseTimeWindow(item)}
                  >{item}</button>
                ))}
              </div>
              {timeWindow === "Custom" && customOpen && <div className={styles.customDates}>
                <label className={styles.filterField}>From
                  <input type="date" value={customDateStart} onChange={(event) => setCustomDateStart(event.target.value)} />
                </label>
                <label className={styles.filterField}>To
                  <input type="date" value={customDateStop} onChange={(event) => setCustomDateStop(event.target.value)} />
                </label>
                <button className={styles.primaryButton} type="button" onClick={applyCustomWindow} disabled={loading}>Apply custom range</button>
              </div>}
          </div>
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
            </select>
          </label>
          <label className={styles.filterField}>
            <span>Results</span>
            <select value={resultsDraft} onChange={(event) => setResultsDraft(event.target.value as ResultsFilter)}>
              <option value="all">All</option>
              <option value="has_results">Has Results</option>
              <option value="no_results">No Results</option>
            </select>
          </label>
          <label className={styles.filterField}>
            <span>Health</span>
            <select value={healthDraft} onChange={(event) => setHealthDraft(event.target.value as HealthFilter)}>
              <option value="all">All</option>
              <option value="warnings">With Warnings</option>
            </select>
          </label>
          <label className={`${styles.filterField} ${styles.searchField}`}>
            <span>Search</span>
            <input value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search names or IDs" />
          </label>
          <div className={styles.filterActions}>
            <button className={styles.primaryButton} type="button" disabled={loading} onClick={() => void applyFilters()}>Apply</button>
            <button className={styles.secondaryButton} type="button" disabled={loading} onClick={() => void resetFilters()}>Reset Filters</button>
          </div>
        </div>
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {actionMessage && <p className={styles.notice} role="status">{actionMessage}</p>}
        {timeWindow === "1H" && level !== "diagnostics" && !selectedLevelHasPerformance && <p className={styles.notice} role="status">No hourly rows have been extracted for this level in the selected snapshot yet. Extract the Hourly breakdown to use 1H.</p>}
      </DataCard>

      <section className={styles.summaryStrip} aria-label="Performance summary">
        <span>Spent <strong>{totalSpend}</strong></span>
        <span className={styles.summaryArrow} aria-hidden="true">→</span>
        <span>
          <strong>{formatNumber(funnelResultCount, true)} Results</strong>
          <small>{formatNumber(totalMessages, true)} Messages / {formatNumber(totalPurchases, true)} Purchases</small>
        </span>
        <span className={styles.summaryArrow} aria-hidden="true">→</span>
        <span>Cost per Result <strong>{totalCostPerResult}</strong></span>
        <span className={`${styles.verdict} ${styles[`verdict_${resultTone}`]}`}>
          {resultTone === "good" ? "Results recorded" : resultTone === "bad" ? "Spend, no results" : "No result data"}
        </span>
      </section>

      <section className={styles.diagnosticsStrip}>
        <div>
          <strong>Diagnostics</strong>
          <span>{diagnostics ? `${diagnostics.alert_count} item${diagnostics.alert_count === 1 ? "" : "s"} to review` : "Summary unavailable"}</span>
        </div>
        {diagnostics?.alerts.slice(0, 2).map((alert, index) => (
          <button type="button" className={styles.diagnosticItem} key={`${alert.type}-${index}`} onClick={() => setSelectedRecord(alert)}>
            <span>{displayValue(alert.severity)}</span>{`${displayValue(alert.name)} · ${displayValue(alert.level)} · ${displayValue(alert.id)}: ${displayValue(alert.message)}`}
          </button>
        ))}
        <button type="button" className={styles.diagnosticLink} onClick={() => setLevel("diagnostics")}>View diagnostics <Icon name="arrow-right" /></button>
      </section>

      <DataCard title="Your ad hierarchy" description="Follow the levels from business to individual ads. Performance and health are shown on every row." action={<div className={styles.cardActions}>
        {(level === "businesses" || level === "accounts") && <button className={styles.secondaryButton} type="button" disabled={writing} onClick={() => openNodeDialog("add")}>Add {level === "businesses" ? "Business" : "Ad Account"}</button>}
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
          <div className={styles.breadcrumb} aria-label="Active hierarchy scope">
            {filters.business_id && (
              <span className={styles.scopeChip}>Business: {typeof businessName === "string" ? businessName : String(filters.business_id)}
                <button type="button" aria-label="Clear business filter" onClick={() => void resetFilters()}>×</button>
              </span>
            )}
            {filters.ad_account_id && (
              <span className={styles.scopeChip}>Ad Account: {typeof accountName === "string" ? accountName : String(filters.ad_account_id)}
                <button type="button" aria-label="Clear ad account filter" onClick={() => {
                  const next = { ...filters }; delete next.ad_account_id; delete next.campaign_id; delete next.adset_id;
                  setFilters(next); setAccountDraft(""); setLevel("accounts");
                  void loadData(environment, next, extractRunId);
                }}>×</button>
              </span>
            )}
            {filters.campaign_id && (
              <span className={styles.scopeChip}>Campaign: {typeof campaignName === "string" ? campaignName : String(filters.campaign_id)}
                <button type="button" aria-label="Clear campaign filter" onClick={() => {
                  const next = { ...filters }; delete next.campaign_id; delete next.adset_id;
                  setFilters(next); setLevel("campaigns");
                  void loadData(environment, next, extractRunId);
                }}>×</button>
              </span>
            )}
            {filters.adset_id && (
              <span className={styles.scopeChip}>Ad Set: {typeof adsetName === "string" ? adsetName : String(filters.adset_id)}
                <button type="button" aria-label="Clear ad set filter" onClick={() => {
                  const next = { ...filters }; delete next.adset_id;
                  setFilters(next); setLevel("adsets");
                  void loadData(environment, next, extractRunId);
                }}>×</button>
              </span>
            )}
          </div>
        )}

        {loading && <p className={styles.loading} role="status">Loading Meta performance…</p>}
        {!loading && level !== "diagnostics" && displayRows.length === 0 && <EmptyState>No rows match these filters.</EmptyState>}
        {!loading && level !== "diagnostics" && displayRows.length > 0 && (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              {level === "businesses" ? <>
                <thead><tr><th>Name + Real ID</th><th>Ad Accounts</th><th>Pages</th><th>Total Spend</th><th>Health / Errors</th><th>Actions</th></tr></thead>
                <tbody>{displayRows.map((row, index) => {
                  const businessId = String(row.entity.business_id ?? "");
                  const warnings = diagnostics?.alerts.filter((alert) => (
                    alert.business_id === businessId
                    || data.adAccounts.some((account) => account.business_id === businessId
                      && account.ad_account_id === alert.ad_account_id)
                  )).length ?? 0;
                  return <tr key={`${businessId}-${index}`} onClick={() => showDetails(row)}>
                    <td className={styles.entityCell}><strong>{recordName(row.entity)}</strong><small>{businessId}</small><button className={styles.drillButton} type="button" aria-label={`Explore ${recordName(row.entity)}`} onClick={(event) => { event.stopPropagation(); void drillDown(row.entity); }}><Icon name="arrow-right" /></button></td>
                    <td>{data.adAccounts.filter((item) => item.business_id === businessId).length}</td>
                    <td>{data.pages.filter((item) => item.business_id === businessId).length}</td>
                    <td>{formatMetricMoney(row.metrics, "spend")}</td>
                    <td><span className={`${styles.healthBadge} ${warnings ? styles.warningBadge : ""}`}>{warnings ? `${warnings} warning${warnings === 1 ? "" : "s"}` : "Healthy"}</span></td>
                    <td><div className={styles.rowActions} onClick={(event) => event.stopPropagation()}>
                      <button type="button" onClick={() => openNodeDialog("edit", row.entity)}>Edit</button>
                      <button type="button" disabled={writing} onClick={() => void duplicateNode(row.entity)}>Duplicate</button>
                      <button type="button" disabled={writing} onClick={() => void deleteNode(row.entity)}>Delete</button>
                    </div></td>
                  </tr>;
                })}</tbody>
              </> : level === "accounts" ? <>
                <thead><tr><th>Name + act_ ID</th><th>Currency</th><th>Status</th><th>Spend</th><th>Campaigns / Ad Sets / Ads</th><th>Errors / Warnings</th><th>Actions</th></tr></thead>
                <tbody>{displayRows.map((row, index) => {
                  const accountId = String(row.entity.ad_account_id ?? "");
                  const warnings = diagnostics?.alerts.filter((alert) => alert.ad_account_id === accountId).length ?? 0;
                  return <tr key={`${accountId}-${index}`} onClick={() => showDetails(row)}>
                    <td className={styles.entityCell}><strong>{recordName(row.entity)}</strong><small>{accountId}</small><button className={styles.drillButton} type="button" aria-label={`Explore ${recordName(row.entity)}`} onClick={(event) => { event.stopPropagation(); void drillDown(row.entity); }}><Icon name="arrow-right" /></button></td>
                    <td>{displayValue(row.entity.currency)}</td>
                    <td><span className={`${styles.statusBadge} ${isPaused(row.status) ? styles.statusPaused : ""}`}>{row.status}</span></td>
                    <td>{formatMetricMoney(row.metrics, "spend")}</td>
                    <td>{data.campaigns.filter((item) => item.ad_account_id === accountId).length} / {data.adsets.filter((item) => item.ad_account_id === accountId).length} / {data.ads.filter((item) => item.ad_account_id === accountId).length}</td>
                    <td><span className={`${styles.healthBadge} ${warnings ? styles.warningBadge : ""}`}>{warnings ? `${warnings} warning${warnings === 1 ? "" : "s"}` : "None"}</span></td>
                    <td><div className={styles.rowActions} onClick={(event) => event.stopPropagation()}>
                      <button type="button" onClick={() => openNodeDialog("edit", row.entity)}>Edit</button>
                      <button type="button" disabled={writing} onClick={() => void duplicateNode(row.entity)}>Duplicate</button>
                      <button type="button" disabled={writing} onClick={() => void deleteNode(row.entity)}>Delete</button>
                    </div></td>
                  </tr>;
                })}</tbody>
              </> : <>
                <thead><tr>
                  <th>Name + ID</th><th>Status</th><th>Budget</th><th>Spend</th><th>Reach</th>
                  <th>Impressions</th><th>Clicks</th><th>CTR</th><th>CPC</th><th>CPM</th>
                  <th>Results<br /><small>Messages / Purchases</small></th><th>Cost / Result</th>
                  <th>Verdict</th><th>Actions</th>
                </tr></thead>
                <tbody>{displayRows.map((row, index) => {
                  const idField = level === "campaigns" ? "campaign_id" : level === "adsets" ? "adset_id" : "ad_id";
                  const localRaw = row.entity.raw_json;
                  const isLocalEntity = Boolean(localRaw && typeof localRaw === "object" && (localRaw as Record<string, unknown>).local_crud);
                  const canEditMetrics = Boolean(selectedRun?.is_local_copy || isLocalEntity) && Boolean(selectedSnapshotId);
                  const budget = row.entity.daily_budget ?? row.entity.lifetime_budget;
                  const verdictClass = row.verdict === "Scale" ? styles.verdictWinner
                    : row.verdict === "Stop / Fix" ? styles.verdictStop
                      : row.verdict === "Watch" ? styles.verdictWatch : styles.verdictNoData;
                  const decisionRowClass = row.verdict === "Scale" ? styles.decisionScale
                    : row.verdict === "Stop / Fix" ? styles.decisionStop
                      : row.verdict === "Watch" ? styles.decisionWatch : "";
                  return <tr key={`${recordId(row.entity)}-${index}`} className={`${styles[row.health]} ${decisionRowClass}`} onClick={() => showDetails(row)}>
                    <td className={styles.entityCell}><strong>{recordName(row.entity)}</strong><small>{displayValue(row.entity[idField])}</small>{level !== "ads" && <button className={styles.drillButton} type="button" aria-label={`Explore ${recordName(row.entity)}`} onClick={(event) => { event.stopPropagation(); void drillDown(row.entity); }}><Icon name="arrow-right" /></button>}</td>
                    <td><span className={`${styles.statusBadge} ${isPaused(row.status) ? styles.statusPaused : ""}`}>{row.status}</span></td>
                    <td>{budget === null || budget === undefined ? "—" : formatMoney(numericValue(budget), typeof row.entity.currency === "string" ? row.entity.currency : null)}</td>
                    <td>{formatMetricMoney(row.metrics, "spend")}</td>
                    <td>{formatNumber(row.metrics.reach, true)}</td>
                    <td>{formatNumber(row.metrics.impressions, true)}</td>
                    <td>{formatNumber(row.metrics.clicks, true)}</td>
                    <td>{formatPercent(row.metrics.ctr)}</td>
                    <td>{formatMetricMoney(row.metrics, "cpc")}</td>
                    <td>{formatMetricMoney(row.metrics, "cpm")}</td>
                    <td>{formatNumber(row.metrics.messages, true)} / {formatNumber(row.metrics.purchases, true)}</td>
                    <td>{formatMetricMoney(row.metrics, "costPerResult")}</td>
                    <td><span className={`${styles.verdictBadge} ${verdictClass}`}>{row.verdict}</span></td>
                    <td><div className={styles.rowActions} onClick={(event) => event.stopPropagation()}>
                      <button type="button" disabled={!canEditMetrics || writing} title={canEditMetrics ? "Edit local snapshot metrics" : "Duplicate the snapshot before editing real Meta metrics"} onClick={() => startMetricsEdit(row)}>Edit Metrics</button>
                      <button type="button" disabled={writing} onClick={() => void duplicateNode(row.entity)}>Duplicate</button>
                      <button type="button" disabled={writing} onClick={() => void deleteNode(row.entity)}>Delete</button>
                    </div></td>
                  </tr>;
                })}</tbody>
              </>}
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
        {selectedRecord && <>
          {inspectedMetrics && <section className={styles.inspectorSection}>
            <h3>Decision KPIs</h3>
            <dl className={styles.inspectorKpis}>
              <div><dt>Spend</dt><dd>{formatMetricMoney(inspectedMetrics, "spend")}</dd></div>
              <div><dt>Reach</dt><dd>{formatNumber(inspectedMetrics.reach, true)}</dd></div>
              <div><dt>Impressions</dt><dd>{formatNumber(inspectedMetrics.impressions, true)}</dd></div>
              <div><dt>Clicks</dt><dd>{formatNumber(inspectedMetrics.clicks, true)}</dd></div>
              <div><dt>CTR</dt><dd>{formatPercent(inspectedMetrics.ctr)}</dd></div>
              <div><dt>CPC</dt><dd>{formatMetricMoney(inspectedMetrics, "cpc")}</dd></div>
              <div><dt>Messages</dt><dd>{formatNumber(inspectedMetrics.messages, true)}</dd></div>
              <div><dt>Purchases</dt><dd>{formatNumber(inspectedMetrics.purchases, true)}</dd></div>
              <div><dt>CPR</dt><dd>{formatMetricMoney(inspectedMetrics, "costPerResult")}</dd></div>
            </dl>
          </section>}
          {selectedRecord._meta_entity_level && <>
            <section className={styles.inspectorSection}>
              <div className={styles.inspectorHeading}><h3>Entity breakdowns</h3><span>{drawerBreakdownRows.length} segments</span></div>
              <div className={styles.inspectorTabs} role="tablist" aria-label="Entity breakdown groups">
                {INSPECTOR_BREAKDOWN_TABS.map((tab) => <button key={tab.value} type="button" role="tab" aria-selected={drawerBreakdownGroup === tab.value} onClick={() => setDrawerBreakdownGroup(tab.value)}>{tab.label}</button>)}
              </div>
              {drawerBreakdownError && <ErrorMessage>{drawerBreakdownError}</ErrorMessage>}
              {drawerBreakdownLoading ? <p className={styles.loading}>Loading stored breakdowns…</p>
                : drawerBreakdownRows.length === 0 ? <div className={styles.inspectorEmpty}>
                  <p>No stored {INSPECTOR_BREAKDOWN_TABS.find((tab) => tab.value === drawerBreakdownGroup)?.label} rows for this entity.</p>
                  <button className={styles.primaryButton} type="button" disabled={writing} onClick={() => void extractEntityBreakdowns()}><Icon name="download" /> Extract Entity Breakdowns</button>
                </div> : <div className={styles.inspectorBreakdownList}>
                  {drawerBreakdownRows.slice(0, 20).map((row, index) => <div key={`${row.dimension_key}-${index}`}>
                    <strong>{row.dimension_key}</strong>
                    <span>Spend {row.spend === null ? missingValue() : row.spend} · CPR {row.cost_per_result === null ? missingValue() : row.cost_per_result}</span>
                  </div>)}
                </div>}
            </section>
            <AskAIButton
              scope="meta_breakdowns"
              title={`Meta ${String(selectedRecord._meta_entity_level)} · ${recordId(selectedRecord)}`}
              data={{
                entity_level: selectedRecord._meta_entity_level,
                entity_id: selectedRecord._meta_entity_id,
                metrics: inspectedMetrics ?? null,
                breakdown_group: drawerBreakdownGroup,
                breakdowns: drawerBreakdownRows.slice(0, 20).map((row) => ({
                  dimension_key: row.dimension_key,
                  spend: row.spend,
                  reach: row.reach,
                  impressions: row.impressions,
                  clicks: row.clicks,
                  ctr: row.ctr,
                  cpc: row.cpc,
                  messages: row.messages,
                  purchases: row.purchases,
                  cost_per_result: row.cost_per_result,
                })),
              }}
            />
          </>}
          <details className={styles.rawDetails}>
            <summary>Raw entity details</summary>
            <dl className={styles.detailFields}>
            {Object.entries(selectedRecord)
              .filter(([field]) => ![
                "_meta_entity_level", "_meta_entity_id", "performance_metrics",
                "performance_records", "extracted_actions",
              ].includes(field))
              .map(([field, value]) => {
              const isJson = field.endsWith("_json") || (typeof value === "object" && value !== null);
              let formatted = displayValue(value);
              if (isJson) {
                try {
                  formatted = JSON.stringify(typeof value === "string" ? JSON.parse(value) : value, null, 2);
                } catch {
                  formatted = String(value);
                }
              }
              return <div className={styles.detailField} key={field}><dt>{field}</dt><dd><span title={value === null || value === undefined ? "Not returned by Meta" : undefined} className={isJson ? styles.jsonValue : undefined}>{formatted}</span>{value !== null && value !== undefined && <CopyButton value={formatted} />}</dd></div>;
            })}
            </dl>
          </details>
        </>}
      </DetailDrawer>
      {compareOpen && <Modal title="Compare snapshots" description="Exact snapshot totals and per-entity changes." onClose={() => setCompareOpen(false)}>
        <div className={styles.snapshotCompare}>
          <label className={styles.filterField}>Base
            <select value={baseRunId} onChange={(event) => setBaseRunId(event.target.value)}>{extractRuns.map((run) => <option value={run.id} key={run.id}>{run.label}</option>)}</select>
          </label>
          <label className={styles.filterField}>Target
            <select value={targetRunId} onChange={(event) => setTargetRunId(event.target.value)}>{extractRuns.map((run) => <option value={run.id} key={run.id}>{run.label}</option>)}</select>
          </label>
          <button className={styles.primaryButton} type="button" onClick={() => void compareSnapshots()}>Compare</button>
          {comparisonError && <ErrorMessage>{comparisonError}</ErrorMessage>}
          {comparison && <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead><tr><th>Metric</th><th>Base</th><th>Target</th><th>Delta</th></tr></thead>
              <tbody>{["spend", "reach", "impressions", "clicks", "ctr", "cpc", "cpm", "messages", "purchases", "cost_per_result"].map((metric) => {
                const delta = comparison.summary.delta[metric];
                const isMoney = ["spend", "cpc", "cpm", "cost_per_result"].includes(metric);
                return <tr key={metric}><td>{metric.replaceAll("_", " ")}</td><td>{comparisonCell(comparison.summary.base[metric])}</td><td>{comparisonCell(comparison.summary.target[metric])}</td><td>{comparisonDelta(delta, isMoney)}</td></tr>;
              })}</tbody>
            </table>
            <h3>Per-entity deltas</h3>
            <table className={styles.table}>
              <thead><tr><th>Entity</th><th>Spend</th><th>Reach</th><th>Messages</th><th>Purchases</th><th>CPR</th></tr></thead>
              <tbody>{comparison.entities.map((entity) => <tr key={`${entity.entity_level}-${entity.entity_id}-${entity.ad_account_id}`}>
                <td>{entity.entity_level} · {entity.entity_id}</td>
                <td>{comparisonCell(entity.delta.spend)}</td><td>{comparisonCell(entity.delta.reach)}</td><td>{comparisonCell(entity.delta.messages)}</td><td>{comparisonCell(entity.delta.purchases)}</td><td>{comparisonCell(entity.delta.cost_per_result)}</td>
              </tr>)}</tbody>
            </table>
          </div>}
        </div>
      </Modal>}
      {nodeDialog && <Modal
        title={`${nodeDialog.mode === "add" ? "Add" : "Edit"} ${nodeDialog.nodeType.replace("_", " ")}`}
        description="Changes are saved to this workspace's local MySQL hierarchy only."
        onClose={() => setNodeDialog(null)}
      >
        <div className={styles.editForm}>
          <label className={styles.filterField}>Name
            <input value={nodeDialog.fields.name ?? ""} onChange={(event) => setNodeDialog((current) => current ? {
              ...current, fields: { ...current.fields, name: event.target.value },
            } : current)} />
          </label>
          {nodeDialog.nodeType !== "business" && <label className={styles.filterField}>Parent ID
            <input value={nodeDialog.fields.parent_id ?? ""} disabled={nodeDialog.mode === "edit"} onChange={(event) => setNodeDialog((current) => current ? {
              ...current, fields: { ...current.fields, parent_id: event.target.value },
            } : current)} />
          </label>}
          {nodeDialog.nodeType === "ad_account" && <label className={styles.filterField}>Currency
            <input value={nodeDialog.fields.currency ?? ""} onChange={(event) => setNodeDialog((current) => current ? {
              ...current, fields: { ...current.fields, currency: event.target.value },
            } : current)} />
          </label>}
          <label className={styles.filterField}>Status
            <input value={nodeDialog.fields.status ?? ""} onChange={(event) => setNodeDialog((current) => current ? {
              ...current, fields: { ...current.fields, status: event.target.value || null },
            } : current)} />
          </label>
          <div className={styles.modalActions}>
            <button className={styles.secondaryButton} type="button" onClick={() => setNodeDialog(null)}>Cancel</button>
            <button className={styles.primaryButton} type="button" disabled={writing || !nodeDialog.fields.name?.trim()} onClick={() => void saveNode()}>{writing ? "Saving…" : "Save local record"}</button>
          </div>
        </div>
      </Modal>}
      {metricsDialog && <Modal
        title={`Edit Metrics · ${recordName(metricsDialog.entity)}`}
        description="Values are stored with eight decimal places in this Local Copy; blank rates are recalculated."
        onClose={() => setMetricsDialog(null)}
      >
        <div className={styles.editForm}>
          {[
            ["spend", "Spend"], ["impressions", "Impressions"], ["reach", "Reach"],
            ["clicks", "Clicks"], ["ctr", "CTR"], ["cpc", "CPC"], ["cpm", "CPM"],
            ["messaging_conversations", "Messages"], ["purchases", "Purchases"],
            ["cost_per_result", "Cost / Result"],
          ].map(([field, label]) => <label className={styles.filterField} key={field}>{label}
            <input
              type="number"
              step="any"
              value={metricsDraft[field] ?? ""}
              onChange={(event) => setMetricsDraft((current) => ({ ...current, [field]: event.target.value }))}
            />
          </label>)}
          <div className={styles.modalActions}>
            <button className={styles.secondaryButton} type="button" onClick={() => setMetricsDialog(null)}>Cancel</button>
            <button className={styles.primaryButton} type="button" disabled={writing} onClick={() => void saveMetrics()}>{writing ? "Saving…" : "Save Metrics"}</button>
          </div>
        </div>
      </Modal>}
    </div>
  );
}
