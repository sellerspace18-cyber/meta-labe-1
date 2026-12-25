"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";

import { AskAIButton, CopyButton, DetailDrawer, EmptyState, Icon, Modal, PageHeader } from "@/components/ui";
import { ApiError } from "@/services/api";
import { metaHierarchyApi } from "./api";
import styles from "./MetaBreakdownsFeature.module.css";
import type {
  MetaBreakdownExtractionResponse,
  MetaBreakdownGroup,
  MetaBreakdownRow,
  MetaEntityLevel,
  MetaEnvironment,
  MetaExtractRun,
  MetaTreeNode,
  MetaTreeResponse,
} from "./types";

type ViewMode = "bars" | "cards" | "table";
type EntityChoice = { value: string; label: string; level: MetaEntityLevel; id: string; accountId?: string };

const GROUPS: Array<{ value: MetaBreakdownGroup; label: string }> = [
  { value: "demographics", label: "Demographics (Age/Gender)" },
  { value: "geo", label: "Geo (Region)" },
  { value: "placement", label: "Placement" },
  { value: "device", label: "Device" },
  { value: "hourly", label: "Hourly" },
];
const EXTRACTION_GROUPS: MetaBreakdownGroup[] = ["demographics", "geo", "placement", "device", "hourly"];
const RAW_FIELDS = [
  "dimensions_json",
  "actions_json",
  "action_values_json",
  "cost_per_action_json",
  "attribution_setting",
  "raw_json",
];
const TARGET_CPR_KEY = "meta-hierarchy-target-cpr";

function metricNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function resultCount(row: MetaBreakdownRow): number | null {
  const messages = metricNumber(row.messages);
  const purchases = metricNumber(row.purchases);
  return messages === null && purchases === null ? null : (messages ?? 0) + (purchases ?? 0);
}

function aggregateHourlyRows(rows: MetaBreakdownRow[]): MetaBreakdownRow[] {
  const groups = new Map<string, MetaBreakdownRow>();
  for (const row of rows) {
    const dimension = safeDimension(row);
    const rangeMatch = dimension.match(/(?:\b\d{1,2}:\d{2}(?:–|-)\d{1,2}:\d{2}\b)/);
    const hourMatch = dimension.match(/\b\d{1,2}:\d{2}\b/);
    const key = rangeMatch?.[0] ?? hourMatch?.[0] ?? dimension;
    const current = groups.get(key);
    if (!current) {
      groups.set(key, { ...row, dimension_key: key, reach: null });
      continue;
    }
    for (const field of ["spend", "impressions", "clicks", "messages", "purchases"] as const) {
      const left = metricNumber(current[field]);
      const right = metricNumber(row[field]);
      (current as unknown as Record<string, unknown>)[field] =
        left === null && right === null ? null : (left ?? 0) + (right ?? 0);
    }
  }
  return Array.from(groups.values()).map((row) => {
    const spend = metricNumber(row.spend);
    const impressions = metricNumber(row.impressions);
    const clicks = metricNumber(row.clicks);
    const messages = metricNumber(row.messages);
    const purchases = metricNumber(row.purchases);
    return {
      ...row,
      ctr: impressions ? String((clicks ?? 0) / impressions * 100) : null,
      cpc: clicks ? String((spend ?? 0) / clicks) : null,
      cost_per_result:
        ((messages ?? 0) + (purchases ?? 0)) > 0 && spend !== null
          ? String(spend / ((messages ?? 0) + (purchases ?? 0)))
          : null,
      reach: null,
    };
  });
}

function decisionFor(row: MetaBreakdownRow, target: number | null): "Scale" | "Watch" | "Stop / Fix" {
  const spend = metricNumber(row.spend) ?? 0;
  const results = resultCount(row);
  const cpr = metricNumber(row.cost_per_result);
  if (results !== null && results > 0 && target !== null && cpr !== null && cpr <= target) return "Scale";
  if (results !== null && results > 0 && target !== null && cpr !== null && cpr <= target * 1.25) return "Watch";
  if ((spend > 0 && results === 0) || (cpr !== null && target !== null && cpr > target * 1.25)) return "Stop / Fix";
  return "Watch";
}

function valueText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return String(value);
  if (typeof value === "string") {
    if (value.trim() !== "" && Number.isFinite(Number(value)) && Number(value) === 0) return "0";
    return value;
  }
  return JSON.stringify(value);
}

function safeDimension(row: MetaBreakdownRow): string {
  if (row.dimension_key !== null && row.dimension_key !== undefined && row.dimension_key !== "") return String(row.dimension_key);
  const dimensions = row.dimensions_json;
  if (dimensions === null || dimensions === undefined) return "—";
  if (typeof dimensions === "string") return dimensions;
  return Object.values(dimensions as Record<string, unknown>).map(valueText).join(" · ") || "—";
}

function collectEntities(tree: MetaTreeResponse | null): EntityChoice[] {
  if (!tree) return [];
  const result: EntityChoice[] = [];
  const add = (items: unknown, level: MetaEntityLevel, key: string, label: string, accountId?: string) => {
    if (!Array.isArray(items)) return;
    for (const item of items) {
      if (!item || typeof item !== "object") continue;
      const node = item as MetaTreeNode;
      const idValue = node[key] ?? node.id;
      if (idValue === null || idValue === undefined || String(idValue) === "") continue;
      const id = String(idValue);
      const name = node.name === null || node.name === undefined || node.name === "" ? id : String(node.name);
      const nextAccount = level === "account" ? id : accountId;
      result.push({ value: `${level}:${id}`, label: `${label} · ${name}`, level, id, accountId: nextAccount });
      if (level === "account") add(node.campaigns, "campaign", "campaign_id", "Campaign", nextAccount);
      if (level === "campaign") add(node.adsets, "adset", "adset_id", "Ad set", nextAccount);
      if (level === "adset") add(node.ads, "ad", "ad_id", "Ad", nextAccount);
    }
  };
  for (const business of tree.businesses) {
    add(business.ad_accounts, "account", "ad_account_id", "Ad account");
  }
  return result;
}

function dimensionCsv(rows: MetaBreakdownRow[]): string {
  const columns = [
    "dimension_key", "currency", "spend", "reach", "impressions", "clicks",
    "ctr", "cpc", "cpm", "messages", "purchases", "cost_per_result", "frequency",
  ];
  const escape = (value: unknown) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  return [columns.join(","), ...rows.map((row) => columns.map((field) => escape(row[field])).join(","))].join("\r\n");
}

function exportCsv(rows: MetaBreakdownRow[], group: MetaBreakdownGroup) {
  const blob = new Blob([dimensionCsv(rows)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `meta-${group}-breakdowns.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

function objectEntries(value: unknown): Array<[string, unknown]> {
  if (value && typeof value === "object" && !Array.isArray(value)) return Object.entries(value);
  return [];
}

function throttleLines(response: MetaBreakdownExtractionResponse | null): string[] {
  if (!response?.throttle_usage) return [];
  const usage = response.throttle_usage;
  const business = usage["X-Business-Use-Case-Usage"];
  const insights = usage["X-FB-Ads-Insights-Throttle"];
  const lines: string[] = [];
  const businessEntries = Array.isArray(business)
    ? business.map((item, index) => [String(index + 1), item] as [string, unknown])
    : objectEntries(business);
  businessEntries.forEach(([scope, raw]) => {
    const records = Array.isArray(raw) ? raw : [raw];
    records.forEach((record) => {
      for (const key of ["call_count", "total_time"]) {
        const value = (record as Record<string, unknown> | null)?.[key];
        if (value !== null && value !== undefined) lines.push(`${key.replace("_", " ")} ${valueText(value)}%`);
      }
      const tier = (record as Record<string, unknown> | null)?.ads_api_access_tier;
      if (tier !== null && tier !== undefined) lines.push(`ads API tier ${valueText(tier)}`);
      if (scope !== "0" && scope !== "1") lines.push(`scope ${scope}`);
    });
  });
  objectEntries(insights).forEach(([key, value]) => {
    if (value !== null && value !== undefined) lines.push(`${key.replaceAll("_", " ")} ${valueText(value)}%`);
  });
  return lines;
}

function displayDetail(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  return JSON.stringify(value, null, 2);
}

function displayCell(value: unknown) {
  return value === null || value === undefined
    ? <span title="Not returned by Meta">—</span>
    : valueText(value);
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

function DetailFields({ row }: { row: MetaBreakdownRow }) {
  const fields = [...new Set([...Object.keys(row), ...RAW_FIELDS])];
  return (
    <dl className={styles.detailFields}>
      {fields.map((field) => {
        const value = row[field];
        const text = displayDetail(value);
        const isJson = field.endsWith("_json") || (typeof value === "object" && value !== null);
        return <div className={styles.detailField} key={field}><dt>{field}</dt><dd><span title={value === null || value === undefined ? "Not returned by Meta" : undefined} className={isJson ? styles.jsonValue : undefined}>{text}</span>{value !== null && value !== undefined && <CopyButton value={typeof value === "string" ? value : text} />}</dd></div>;
      })}
    </dl>
  );
}

export function MetaBreakdownsFeature() {
  const environment: MetaEnvironment = "production";
  const [extractRunId, setExtractRunId] = useState(() => (
    typeof window === "undefined"
      ? "latest"
      : new URLSearchParams(window.location.search).get("extract_run_id") || "latest"
  ));
  const [extractRuns, setExtractRuns] = useState<MetaExtractRun[]>([]);
  const [snapshotWriting, setSnapshotWriting] = useState(false);
  const [storedTree, setStoredTree] = useState<MetaTreeResponse | null>(null);
  const [treeError, setTreeError] = useState("");
  const [selectedEntity, setSelectedEntity] = useState("");
  const [entityLevel, setEntityLevel] = useState<MetaEntityLevel | "all">("campaign");
  const [group, setGroup] = useState<MetaBreakdownGroup>("demographics");
  const [mode, setMode] = useState<ViewMode>("bars");
  const [dateStart, setDateStart] = useState("");
  const [dateStop, setDateStop] = useState("");
  const [timeWindow, setTimeWindow] = useState("7D");
  const [customOpen, setCustomOpen] = useState(false);
  const [rows, setRows] = useState<MetaBreakdownRow[]>([]);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [storedTotalForOwner, setStoredTotalForOwner] = useState(0);
  const [storedForGroup, setStoredForGroup] = useState(0);
  const [filteredCount, setFilteredCount] = useState(0);
  const [selectedRow, setSelectedRow] = useState<MetaBreakdownRow | null>(null);
  const [extractOpen, setExtractOpen] = useState(false);
  const [selectedGroups, setSelectedGroups] = useState<MetaBreakdownGroup[]>(EXTRACTION_GROUPS);
  const [datePreset, setDatePreset] = useState("last_30d");
  const [extractionSince, setExtractionSince] = useState("");
  const [extractionUntil, setExtractionUntil] = useState("");
  const [extraction, setExtraction] = useState<MetaBreakdownExtractionResponse | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractError, setExtractError] = useState("");
  const filterRequest = useRef(0);
  const [targetCpr, setTargetCpr] = useState<string>(() => (
    typeof window === "undefined" ? "" : window.localStorage.getItem(TARGET_CPR_KEY) ?? ""
  ));
  const [duplicateLabel, setDuplicateLabel] = useState("");
  const renameInput = useRef<HTMLInputElement>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [baseRunId, setBaseRunId] = useState("");
  const [targetRunId, setTargetRunId] = useState("");
  const [comparison, setComparison] = useState<Awaited<ReturnType<typeof metaHierarchyApi.compareExtractRuns>> | null>(null);
  const [comparisonError, setComparisonError] = useState("");
  const [extractLabel, setExtractLabel] = useState("");
  const [extractionProviderId, setExtractionProviderId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    metaHierarchyApi.extractRuns().then((runs) => {
      if (active) setExtractRuns(runs);
    }).catch((loadError: unknown) => {
      if (active) setTreeError(loadError instanceof Error ? loadError.message : "Extract runs could not be loaded.");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    metaHierarchyApi.tree({
      environment,
      extract_run_id: extractRunId === "latest" ? undefined : extractRunId,
    }).then((result) => {
      if (active) setStoredTree(result);
    }).catch((loadError: unknown) => {
      if (active) setTreeError(loadError instanceof ApiError ? loadError.message : "Stored entities could not be loaded.");
    });
    return () => { active = false; };
  }, [environment, extractRunId]);

  const entities = useMemo(() => collectEntities(storedTree), [storedTree]);
  const visibleEntities = useMemo(
    () => entityLevel === "all" ? entities : entities.filter((item) => item.level === entityLevel),
    [entities, entityLevel],
  );
  const selected = visibleEntities.find((item) => item.value === selectedEntity);
  const applyFilter = useCallback(async (runId = extractRunId, windowValue = timeWindow) => {
    if (windowValue === "Custom" && (!dateStart || !dateStop || dateStart > dateStop)) {
      return;
    }
    const requestId = ++filterRequest.current;
    setLoading(true);
    setError("");
    setHasLoaded(false);
    try {
      const filters = {
        environment,
        breakdown_group: group,
        entity_level: selected?.level,
        entity_id: selected?.id,
        ad_account_id: selected?.accountId,
        date_start: windowValue === "Custom" ? dateStart || undefined : undefined,
        date_stop: windowValue === "Custom" ? dateStop || undefined : undefined,
        time_window: windowValue === "Custom" ? undefined : windowValue,
        extract_run_id: runId === "latest" ? undefined : runId,
      };
      const result = await metaHierarchyApi.breakdowns(filters);
      if (requestId !== filterRequest.current) return;
      setRows(result.rows);
      setStoredTotalForOwner(result.stored_total_for_owner);
      setStoredForGroup(result.stored_for_group);
      setFilteredCount(result.filtered_count);
      setHasLoaded(true);
    } catch (loadError) {
      if (requestId !== filterRequest.current) return;
      setError(loadError instanceof Error ? loadError.message : "Stored breakdown data could not be loaded.");
      setRows([]);
    } finally {
      if (requestId === filterRequest.current) setLoading(false);
    }
  }, [dateStart, dateStop, environment, extractRunId, group, selected, timeWindow]);

  useEffect(() => {
    if (timeWindow === "Custom" && (!dateStart || !dateStop || dateStart > dateStop)) return;
    const timer = window.setTimeout(() => void applyFilter(), 0);
    return () => window.clearTimeout(timer);
  }, [applyFilter, dateStart, dateStop, entityLevel, group, mode, selectedEntity, timeWindow]);

  useEffect(() => {
    const parsed = Number(targetCpr);
    if (!targetCpr.trim() || !Number.isFinite(parsed) || parsed < 0) {
      window.localStorage.removeItem(TARGET_CPR_KEY);
      return;
    }
    window.localStorage.setItem(TARGET_CPR_KEY, String(parsed));
  }, [targetCpr]);

  const selectedRun = extractRunId === "all"
    ? undefined
    : extractRuns.find((run) => run.id === extractRunId)
      ?? (extractRunId === "latest" ? extractRuns[0] : undefined);
  const extractionProviderIds = Array.from(new Set(
    extractRuns
      .map((run) => run.provider_id)
      .filter((providerId): providerId is number => typeof providerId === "number"),
  ));

  const duplicateSnapshot = async () => {
    if (!selectedRun) {
      setActionMessage("No real snapshot is available to duplicate.");
      setError("No snapshot exists. Extract breakdowns or hierarchy data first.");
      return;
    }
    setSnapshotWriting(true);
    setError("");
    try {
      const result = await metaHierarchyApi.duplicateExtractRun(
        selectedRun.id,
        duplicateLabel.trim() || undefined,
      );
      setExtractRuns(await metaHierarchyApi.extractRuns(environment));
      setExtractRunId(result.extract_run_id);
      setDuplicateLabel("");
      const url = new URL(window.location.href);
      url.searchParams.set("extract_run_id", result.extract_run_id);
      window.history.replaceState(null, "", url);
      setActionMessage(`Snapshot duplicated successfully as "${result.label}".`);
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The snapshot copy could not be created.");
      setActionMessage("");
    } finally {
      setSnapshotWriting(false);
    }
  };

  const renameSnapshot = async () => {
    const label = renameInput.current?.value.trim();
    if (!selectedRun) {
      setActionMessage("No real snapshot is available to rename.");
      setError("Rename disabled: no snapshot exists.");
      return;
    }
    if (!label) {
      setActionMessage("Enter a snapshot name before renaming.");
      setError("Snapshot name is required.");
      return;
    }
    setSnapshotWriting(true);
    setError("");
    try {
      await metaHierarchyApi.renameExtractRun(selectedRun.id, label);
      setExtractRuns(await metaHierarchyApi.extractRuns(environment));
      setActionMessage(`Snapshot renamed successfully to "${label}".`);
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The snapshot could not be renamed.");
      setActionMessage("");
    } finally {
      setSnapshotWriting(false);
    }
  };

  const compareSnapshots = async () => {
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
      setActionMessage("");
    }
  };

  const deleteSnapshot = async () => {
    if (!selectedRun?.is_local_copy
      || !window.confirm("Delete this Local Copy snapshot? The original snapshot will remain unchanged.")) return;
    setSnapshotWriting(true);
    setError("");
    try {
      await metaHierarchyApi.deleteExtractRun(selectedRun.id);
      setExtractRuns(await metaHierarchyApi.extractRuns(environment));
      setExtractRunId("latest");
      const url = new URL(window.location.href);
      url.searchParams.delete("extract_run_id");
      window.history.replaceState(null, "", url);
      await applyFilter("latest");
      setActionMessage("Local Copy snapshot deleted successfully.");
    } catch (writeError) {
      setError(writeError instanceof Error ? writeError.message : "The Local Copy could not be deleted.");
    } finally {
      setSnapshotWriting(false);
    }
  };

  const runExtraction = async () => {
    if (selectedGroups.length === 0) {
      setExtractError("Choose at least one breakdown group.");
      return;
    }
    setExtracting(true);
    setExtractError("");
    try {
      const result = await metaHierarchyApi.extractBreakdowns({
        environment,
        label: extractLabel.trim() || undefined,
        extract_run_id: selectedRun?.id,
        ad_account_id: selected?.accountId,
        entity_id: selected?.id,
        entity_level: selected?.level,
        breakdown_groups: selectedGroups,
        provider_id: extractionProviderId ?? selectedRun?.provider_id ?? undefined,
        date_preset: datePreset,
        since: datePreset === "custom" ? extractionSince || undefined : undefined,
        until: datePreset === "custom" ? extractionUntil || undefined : undefined,
      });
      setExtraction(result);
      setExtractLabel("");
      const returned = result.counts.meta_returned ?? 0;
      const saved = result.counts.breakdowns_saved ?? result.counts.breakdowns ?? 0;
      const firstError = result.errors?.[0];
      const errorDetail = firstError
        ? ` ${firstError.code || "Meta error"}: ${firstError.message || "The live request failed."}`
        : "";
      setActionMessage(
        result.status === "ok"
          ? `Extraction complete: Meta returned ${returned} rows; ${saved} rows were saved to MySQL.`
          : `Extraction ${result.status}: Meta returned ${returned} rows; ${saved} rows were saved to MySQL.${errorDetail}`,
      );
      if (result.extract_run_id) {
        setExtractRunId(result.extract_run_id);
        setExtractRuns(await metaHierarchyApi.extractRuns());
      } else if (result.status === "ok" || result.status === "partial") {
        await applyFilter();
      }
    } catch (extractFailure) {
      setExtractError(extractFailure instanceof Error ? extractFailure.message : "Breakdown extraction failed.");
    } finally {
      setExtracting(false);
    }
  };

  const throttle = throttleLines(extraction);
  const targetValue = targetCpr.trim() && Number.isFinite(Number(targetCpr)) && Number(targetCpr) >= 0
    ? Number(targetCpr)
    : null;
  const displayRows = group === "hourly" ? aggregateHourlyRows(rows) : rows;
  const decisionRows = displayRows.map((row) => {
    const results = resultCount(row);
    const spend = metricNumber(row.spend);
    const cpr = metricNumber(row.cost_per_result)
      ?? (results !== null && results > 0 && spend !== null ? spend / results : null);
    return { row, results, spend, cpr, decision: decisionFor(row, targetValue) };
  });
  const winner = decisionRows
    .filter((item) => item.results !== null && item.results > 0 && item.cpr !== null)
    .sort((left, right) => (left.cpr ?? Infinity) - (right.cpr ?? Infinity))[0];
  const leak = decisionRows
    .filter((item) => (item.spend ?? 0) > 0 && (
      item.results === 0 || (targetValue !== null && item.cpr !== null && item.cpr > targetValue)
    ))
    .sort((left, right) => (
      right.spend! - left.spend!
      || (right.cpr ?? 0) - (left.cpr ?? 0)
    ))[0];
  const fatigue = decisionRows
    .filter(({ row }) => (metricNumber(row.frequency) ?? 0) >= 3)
    .sort((left, right) => (
      (metricNumber(right.row.frequency) ?? 0) - (metricNumber(left.row.frequency) ?? 0)
    ))[0];
  const spendTotal = decisionRows.reduce((total, item) => total + (item.spend ?? 0), 0);
  const resultTotal = decisionRows.reduce((total, item) => total + (item.results ?? 0), 0);

  return (
    <div className={styles.feature}>
      <PageHeader eyebrow="META HIERARCHY" title="Breakdowns" subtitle="Review stored insight dimensions, with live extraction kept separate and explicit." />
      <div className={styles.controls}>
        <label className={styles.field}>Snapshot / Extract Run
          <select value={extractRunId} onChange={(event) => {
            const nextRunId = event.target.value;
            setExtractRunId(nextRunId);
            const url = new URL(window.location.href);
            if (nextRunId === "latest") url.searchParams.delete("extract_run_id");
            else url.searchParams.set("extract_run_id", nextRunId);
            window.history.replaceState(null, "", url);
          }}>
            <option value="latest">Latest</option>
            <option value="all">All stored / Legacy</option>
            {extractRuns.map((run) => <option value={run.id} key={run.id}>{run.label}</option>)}
          </select>
        </label>
        <div className={styles.snapshotActions}>
          <label className={styles.field}>Snapshot name
            <input value={duplicateLabel} onChange={(event) => setDuplicateLabel(event.target.value)} placeholder="Auto-name copy" />
          </label>
          <button className={styles.button} type="button" disabled={!selectedRun || snapshotWriting} onClick={() => void duplicateSnapshot()}>Duplicate</button>
          <label className={styles.field}>Rename selected
            <input key={selectedRun?.id ?? "none"} ref={renameInput} defaultValue={selectedRun?.label ?? ""} disabled={!selectedRun || snapshotWriting} />
          </label>
          <button className={styles.button} type="button" disabled={!selectedRun || snapshotWriting} onClick={() => void renameSnapshot()}>Rename</button>
          {selectedRun?.is_local_copy && <button className={styles.deleteIcon} type="button" aria-label="Delete Local Copy snapshot" title="Delete Local Copy snapshot" disabled={snapshotWriting} onClick={() => void deleteSnapshot()}><Icon name="trash" /></button>}
          {selectedRun?.is_local_copy && <span className={styles.localCopyBadge}>Local Copy</span>}
        </div>
        <label className={styles.field}>Entity Level
          <select value={entityLevel} onChange={(event) => {
            setEntityLevel(event.target.value as MetaEntityLevel | "all");
            setSelectedEntity("");
          }}>
            <option value="all">All levels</option>
            <option value="campaign">Campaign</option>
            <option value="adset">Ad Set</option>
            <option value="ad">Ad &amp; Creative</option>
          </select>
        </label>
        <label className={`${styles.field} ${styles.entity}`}>Entity
          <select value={selectedEntity} onChange={(event) => setSelectedEntity(event.target.value)}>
            <option value="">All entities at this level</option>
            {visibleEntities.map((entity) => <option value={entity.value} key={entity.value}>{entity.label}</option>)}
          </select>
        </label>
        <label className={styles.field}>Target CPR ($)
          <input type="number" min="0" step="0.01" value={targetCpr} onChange={(event) => setTargetCpr(event.target.value)} placeholder="Optional" />
        </label>
        <button className={styles.button} type="button" onClick={() => {
          setComparison(null);
          setComparisonError("");
          setBaseRunId(extractRuns[0]?.id ?? "");
          setTargetRunId(extractRuns[1]?.id ?? extractRuns[0]?.id ?? "");
          setCompareOpen(true);
        }}>Compare Snapshots</button>
        <div className={styles.timeWindows} role="group" aria-label="Time window">
          {["1H", "1D", "7D", "15D", "20D", "25D", "30D", "Custom"].map((window) => (
            <button
              className={styles.timePill}
              type="button"
              key={window}
              aria-pressed={timeWindow === window}
              onClick={() => {
                setTimeWindow(window);
                if (window === "Custom") {
                  setCustomOpen((open) => !open);
                  return;
                }
                setCustomOpen(false);
                if (window === "1H") setGroup("hourly");
              }}
            >{window}</button>
          ))}
        </div>
        {timeWindow === "Custom" && customOpen && <div className={styles.customDates}>
          <label className={styles.field}>From
            <input type="date" value={dateStart} onChange={(event) => setDateStart(event.target.value)} />
          </label>
          <label className={styles.field}>To
            <input type="date" value={dateStop} onChange={(event) => setDateStop(event.target.value)} />
          </label>
        </div>}
        <button className={styles.primaryButton} type="button" onClick={() => {
          setExtractError("");
          setExtractionProviderId(selectedRun?.provider_id ?? null);
          setExtractionSince(dateStart || "");
          setExtractionUntil(dateStop || "");
          setExtractOpen(true);
        }}><Icon name="download" /> Extract Breakdowns</button>
      </div>
      {treeError && <p className={styles.error} role="alert">{treeError}</p>}
      {actionMessage && <p className={styles.notice} role="status">{actionMessage}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}
      {throttle.length > 0 && <div className={styles.throttle} aria-label="Meta throttle usage"><strong>Latest Meta usage</strong>{throttle.map((line, index) => <span key={`${line}-${index}`}>{line}</span>)}</div>}
      <section className={styles.panel}>
        <div className={styles.panelHeading}>
          <div><h2>Insight breakdowns</h2><p>Filter and export stored rows; reading this view does not contact Meta.</p></div>
          <div className={styles.panelActions}>
            <AskAIButton
              scope="meta_breakdowns"
              title={`${GROUPS.find((item) => item.value === group)?.label ?? "Meta"} Breakdown`}
              data={{
                environment,
                breakdown_group: group,
                entity: selected?.label ?? "All stored entities",
                time_window: timeWindow,
                date_start: timeWindow === "Custom" ? dateStart || null : null,
                date_stop: timeWindow === "Custom" ? dateStop || null : null,
                rows: rows.slice(0, 12).map((row) => ({
                  breakdown_group: row.breakdown_group,
                  dimension_key: row.dimension_key,
                  currency: row.currency,
                  spend: row.spend,
                  impressions: row.impressions,
                  reach: row.reach,
                  clicks: row.clicks,
                  ctr: row.ctr,
                  cpc: row.cpc,
                  cpm: row.cpm,
                  messages: row.messages,
                  purchases: row.purchases,
                  cost_per_result: row.cost_per_result,
                  frequency: row.frequency,
                })),
              }}
            />
            <button className={styles.exportButton} type="button" onClick={() => exportCsv(rows, group)} disabled={!hasLoaded || rows.length === 0}><Icon name="file-export" /> Export CSV</button>
          </div>
        </div>
        <div className={styles.tabs} role="tablist" aria-label="Breakdown groups">
          {GROUPS.map((item) => <button className={styles.tab} type="button" role="tab" aria-selected={item.value === group} key={item.value} onClick={() => setGroup(item.value)}>{item.label}</button>)}
        </div>
        <div className={styles.viewControls}>
          <div className={styles.toggle} aria-label="Breakdown view mode">
            <button type="button" aria-pressed={mode === "bars"} onClick={() => setMode("bars")}>Visual Bars</button>
            <button type="button" aria-pressed={mode === "cards"} onClick={() => setMode("cards")}>Cards</button>
            <button type="button" aria-pressed={mode === "table"} onClick={() => setMode("table")}>Precision Table</button>
          </div>
          <span className={styles.rowCount}>{hasLoaded ? `${rows.length} segments` : "Loading stored rows automatically"}</span>
        </div>
        <div className={styles.spotlightGrid}>
          <article className={styles.spotlightCard}><span>Best Winner</span>
            {winner ? <><strong>{safeDimension(winner.row)}</strong><small>CPR {displayCell(winner.cpr)} · {displayCell(winner.results)} results</small></> : <small>No segment has results with a valid CPR.</small>}
          </article>
          <article className={styles.spotlightCard}><span>Biggest Leak</span>
            {leak ? <><strong>{safeDimension(leak.row)}</strong><small>Spend {displayCell(leak.row.spend)} · {displayCell(leak.results)} results</small></> : <small>No positive-spend segment has zero results or CPR above target.</small>}
          </article>
          <article className={styles.spotlightCard}><span>Fatigue Alert</span>
            {fatigue ? <><strong>{safeDimension(fatigue.row)}</strong><small>Frequency {displayCell(fatigue.row.frequency)} (threshold 3)</small></> : <small>No frequency-based fatigue alerts for this selection.</small>}
          </article>
        </div>
        {loading ? <EmptyState>Loading stored breakdowns…</EmptyState> : hasLoaded && rows.length === 0 ? (
          <EmptyState>
            {storedTotalForOwner === 0
              ? "No breakdowns have been extracted into MySQL yet. Select an Entity and click Extract Breakdowns."
              : storedForGroup > 0 && filteredCount === 0
                ? `Rows exist in MySQL (${storedForGroup}), but current filters (window/snapshot/entity) hide them. Try switching window or Latest/All.`
                : `No ${group} breakdowns have been extracted for these filters yet.`}
            {storedForGroup > 0 && filteredCount === 0 && (
              <button
                type="button"
                className={styles.button}
                onClick={() => {
                  setExtractRunId("all");
                  setSelectedEntity("");
                  setTimeWindow("30D");
                  const url = new URL(window.location.href);
                  url.searchParams.set("extract_run_id", "all");
                  window.history.replaceState(null, "", url);
                  void applyFilter("all", "30D");
                  setActionMessage("Showing all stored breakdown rows.");
                }}
              >Show All Stored</button>
            )}
          </EmptyState>
        ) : hasLoaded && rows.length > 0 && mode === "bars" ? (
          <div className={styles.segmentList}>
            {decisionRows.map(({ row, spend, results, decision }, index) => {
              const spendShare = spendTotal > 0 ? Math.max(0, spend ?? 0) / spendTotal * 100 : 0;
              const resultShare = resultTotal > 0 ? Math.max(0, results ?? 0) / resultTotal * 100 : 0;
              return <button className={styles.segmentBar} type="button" key={`${row.dimension_key}-${index}`} onClick={() => setSelectedRow(row)}>
                <span className={styles.segmentTitle}><strong>{safeDimension(row)}</strong><em className={`${styles.decisionBadge} ${styles[`decision_${decision.replaceAll(" / ", "_").replaceAll(" ", "_")}`]}`}>{decision}</em></span>
                <span className={styles.barMetric}>Spend share <span className={styles.barTrack}><i className={styles.spendBar} style={{ width: `${spendShare}%` }} /></span><small>{spendShare.toFixed(1)}%</small></span>
                <span className={styles.barMetric}>Results share <span className={styles.barTrack}><i className={styles.resultBar} style={{ width: `${resultShare}%` }} /></span><small>{resultShare.toFixed(1)}%</small></span>
              </button>;
            })}
          </div>
        ) : hasLoaded && rows.length > 0 && mode === "cards" ? (
          <div className={styles.segmentGrid}>
            {decisionRows.map(({ row, decision }, index) => <button className={styles.segmentCard} type="button" key={`${row.dimension_key}-${index}`} onClick={() => setSelectedRow(row)}>
              <span className={styles.segmentTitle}><strong>{safeDimension(row)}</strong><em className={`${styles.decisionBadge} ${styles[`decision_${decision.replaceAll(" / ", "_").replaceAll(" ", "_")}`]}`}>{decision}</em></span>
              <dl><div><dt>Spend</dt><dd>{displayCell(row.spend)}</dd></div><div><dt>Reach</dt><dd>{displayCell(row.reach)}</dd></div><div><dt>CTR</dt><dd>{displayCell(row.ctr)}</dd></div><div><dt>CPC</dt><dd>{displayCell(row.cpc)}</dd></div><div><dt>Messages</dt><dd>{displayCell(row.messages)}</dd></div><div><dt>Purchases</dt><dd>{displayCell(row.purchases)}</dd></div><div><dt>CPR</dt><dd>{displayCell(row.cost_per_result)}</dd></div></dl>
            </button>)}
          </div>
        ) : hasLoaded && rows.length > 0 ? (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead><tr><th>Dimension</th><th>Spend</th><th>Reach</th><th>Impressions</th><th>Clicks</th><th>CTR</th><th>CPC</th><th>CPM</th><th>Messages</th><th>Purchases</th><th>CPR</th><th>Frequency</th></tr></thead>
              <tbody>{decisionRows.map(({ row, decision }, index) => <tr key={`${row.dimension_key}-${row.date_start ?? ""}-${index}`} tabIndex={0} onClick={() => setSelectedRow(row)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") setSelectedRow(row); }}>
                <td className={styles.dimension} title={safeDimension(row)}><span>{safeDimension(row)}</span><small className={`${styles.decisionBadge} ${styles[`decision_${decision.replaceAll(" / ", "_").replaceAll(" ", "_")}`]}`}>{decision}</small></td>
                <td>{displayCell(row.spend)}</td><td>{displayCell(row.reach)}</td><td>{displayCell(row.impressions)}</td><td>{displayCell(row.clicks)}</td><td>{displayCell(row.ctr)}</td><td>{displayCell(row.cpc)}</td><td>{displayCell(row.cpm)}</td><td>{displayCell(row.messages)}</td><td>{displayCell(row.purchases)}</td><td>{displayCell(row.cost_per_result)}</td><td>{displayCell(row.frequency)}</td>
              </tr>)}</tbody>
            </table>
          </div>
        ) : null}
      </section>
      <DetailDrawer title={selectedRow ? `Breakdown · ${safeDimension(selectedRow)}` : "Breakdown details"} open={Boolean(selectedRow)} onOpenChange={(open) => { if (!open) setSelectedRow(null); }}>
        {selectedRow && <DetailFields row={selectedRow} />}
      </DetailDrawer>
      {compareOpen && <Modal title="Compare snapshots" description="Compare owner-scoped stored snapshots. Values and deltas preserve the API precision." onClose={() => setCompareOpen(false)}>
        <div className={styles.comparePanel}>
          <label className={styles.field}>Base
            <select value={baseRunId} onChange={(event) => setBaseRunId(event.target.value)}>{extractRuns.map((run) => <option value={run.id} key={run.id}>{run.label}</option>)}</select>
          </label>
          <label className={styles.field}>Target
            <select value={targetRunId} onChange={(event) => setTargetRunId(event.target.value)}>{extractRuns.map((run) => <option value={run.id} key={run.id}>{run.label}</option>)}</select>
          </label>
          <button className={styles.primaryButton} type="button" onClick={() => void compareSnapshots()}>Compare</button>
          {comparisonError && <p className={styles.error} role="alert">{comparisonError}</p>}
          {comparison && <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead><tr><th>Metric</th><th>Base</th><th>Target</th><th>Delta</th></tr></thead>
              <tbody>{["spend", "reach", "impressions", "clicks", "ctr", "cpc", "cpm", "messages", "purchases", "cost_per_result"].map((metric) => {
                const delta = comparison.summary.delta[metric];
                const moneyMetric = ["spend", "cpc", "cpm", "cost_per_result"].includes(metric);
                return <tr key={metric}><td>{metric.replaceAll("_", " ")}</td><td>{comparisonCell(comparison.summary.base[metric])}</td><td>{comparisonCell(comparison.summary.target[metric])}</td><td>{comparisonDelta(delta, moneyMetric)}</td></tr>;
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
      {extractOpen && <Modal title="Extract breakdowns" description="This starts an explicit live Meta request after confirmation." onClose={() => setExtractOpen(false)}>
        <div className={styles.modalForm}>
          <p className={styles.panelHeading}>Select the breakdown groups to pull.</p>
          <div className={styles.groups}>{GROUPS.map((item) => <label className={styles.groupCheck} key={item.value}><input type="checkbox" checked={selectedGroups.includes(item.value)} onChange={(event) => setSelectedGroups((current) => event.target.checked ? [...current, item.value] : current.filter((value) => value !== item.value))} />{item.label}</label>)}</div>
          <label className={styles.field}>Snapshot name (optional)
            <input value={extractLabel} onChange={(event) => setExtractLabel(event.target.value)} placeholder="Auto-name from entity and time window" />
          </label>
          <label className={styles.field}>Date preset
            <select value={datePreset} onChange={(event) => setDatePreset(event.target.value)}>
              <option value="last_7d">Last 7 days</option>
              <option value="last_14d">Last 14 days</option>
              <option value="last_30d">Last 30 days</option>
              <option value="this_month">This month</option>
              <option value="maximum">Maximum</option>
              <option value="custom">Custom range</option>
            </select>
          </label>
          {datePreset === "custom" && (
            <>
              <label className={styles.field}>From
                <input type="date" value={extractionSince} max={extractionUntil || undefined} onChange={(event) => setExtractionSince(event.target.value)} />
              </label>
              <label className={styles.field}>To
                <input type="date" value={extractionUntil} min={extractionSince || undefined} onChange={(event) => setExtractionUntil(event.target.value)} />
              </label>
            </>
          )}
          {extractionProviderIds.length > 1 && (
            <label className={styles.field}>Meta provider
              <select
                value={extractionProviderId ?? ""}
                onChange={(event) => setExtractionProviderId(
                  event.target.value ? Number(event.target.value) : null,
                )}
              >
                {extractionProviderIds.map((providerId) => (
                  <option value={providerId} key={providerId}>Provider {providerId}</option>
                ))}
              </select>
            </label>
          )}
          {extractError && <p className={styles.error} role="alert">{extractError}</p>}
          {extraction && (
            <p className={styles.notice} role="status">
              Extraction {extraction.status}: Meta returned <strong>{extraction.counts.meta_returned ?? 0}</strong> rows;{" "}
              <strong>{extraction.counts.breakdowns_saved ?? extraction.counts.breakdowns ?? 0}</strong> rows were saved to MySQL.
              {extraction.errors?.[0] && (
                <> Error: {extraction.errors[0].code}: {extraction.errors[0].message}</>
              )}
            </p>
          )}
          {extraction?.extract_run_id && <div className={styles.viewControls}>
            <Link className={styles.button} href={`/meta-hierarchy?extract_run_id=${encodeURIComponent(extraction.extract_run_id)}`}>View this run in Overview</Link>
            <Link className={styles.button} href={`/meta-hierarchy/breakdowns?extract_run_id=${encodeURIComponent(extraction.extract_run_id)}`}>View this run in Breakdowns</Link>
          </div>}
          <div className={styles.viewControls}>
            <button className={styles.button} type="button" onClick={() => setExtractOpen(false)}>Cancel</button>
            <button className={styles.primaryButton} type="button" onClick={() => void runExtraction()} disabled={extracting || selectedGroups.length === 0 || (datePreset === "custom" && (!extractionSince || !extractionUntil || extractionSince > extractionUntil))}><Icon name="download" />{extracting ? "Extracting…" : "Confirm & Extract"}</button>
          </div>
        </div>
      </Modal>}
    </div>
  );
}
