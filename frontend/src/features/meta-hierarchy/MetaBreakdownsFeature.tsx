"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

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
  MetaTreeNode,
  MetaTreeResponse,
} from "./types";

type ViewMode = "summary" | "raw";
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
  const columns = ["dimension_key", "currency", "spend", "impressions", "reach", "clicks", "ctr", "cpc", "cpm"];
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

function DetailFields({ row }: { row: MetaBreakdownRow }) {
  const fields = [...new Set([...Object.keys(row), ...RAW_FIELDS])];
  return (
    <dl className={styles.detailFields}>
      {fields.map((field) => {
        const value = row[field];
        const text = displayDetail(value);
        const isJson = field.endsWith("_json") || (typeof value === "object" && value !== null);
        return <div className={styles.detailField} key={field}><dt>{field}</dt><dd><span className={isJson ? styles.jsonValue : undefined}>{text}</span>{value !== null && value !== undefined && <CopyButton value={typeof value === "string" ? value : text} />}</dd></div>;
      })}
    </dl>
  );
}

export function MetaBreakdownsFeature() {
  const [environment, setEnvironment] = useState<MetaEnvironment>("production");
  const [storedTree, setStoredTree] = useState<MetaTreeResponse | null>(null);
  const [treeError, setTreeError] = useState("");
  const [selectedEntity, setSelectedEntity] = useState("");
  const [group, setGroup] = useState<MetaBreakdownGroup>("demographics");
  const [mode, setMode] = useState<ViewMode>("summary");
  const [dateStart, setDateStart] = useState("");
  const [dateStop, setDateStop] = useState("");
  const [rows, setRows] = useState<MetaBreakdownRow[]>([]);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedRow, setSelectedRow] = useState<MetaBreakdownRow | null>(null);
  const [extractOpen, setExtractOpen] = useState(false);
  const [selectedGroups, setSelectedGroups] = useState<MetaBreakdownGroup[]>(EXTRACTION_GROUPS);
  const [datePreset, setDatePreset] = useState("last_30d");
  const [extraction, setExtraction] = useState<MetaBreakdownExtractionResponse | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractError, setExtractError] = useState("");

  useEffect(() => {
    let active = true;
    metaHierarchyApi.tree({ environment }).then((result) => {
      if (active) setStoredTree(result);
    }).catch((loadError: unknown) => {
      if (active) setTreeError(loadError instanceof ApiError ? loadError.message : "Stored entities could not be loaded.");
    });
    return () => { active = false; };
  }, [environment]);

  const entities = useMemo(() => collectEntities(storedTree), [storedTree]);
  const selected = entities.find((item) => item.value === selectedEntity);
  const applyFilter = useCallback(async () => {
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
        date_start: dateStart || undefined,
        date_stop: dateStop || undefined,
      };
      const result = mode === "summary"
        ? await metaHierarchyApi.analyticsBreakdowns(filters)
        : await metaHierarchyApi.breakdowns(filters);
      setRows(result);
      setHasLoaded(true);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Stored breakdown data could not be loaded.");
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [dateStart, dateStop, environment, group, mode, selected]);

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
        ad_account_id: selected?.accountId,
        entity_id: selected?.id,
        entity_level: selected?.level,
        breakdown_groups: selectedGroups,
        date_preset: datePreset,
      });
      setExtraction(result);
      if (result.status === "ok" || result.status === "partial") await applyFilter();
    } catch (extractFailure) {
      setExtractError(extractFailure instanceof Error ? extractFailure.message : "Breakdown extraction failed.");
    } finally {
      setExtracting(false);
    }
  };

  const throttle = throttleLines(extraction);

  return (
    <div className={styles.feature}>
      <PageHeader eyebrow="META HIERARCHY" title="Breakdowns" subtitle="Review stored insight dimensions, with live extraction kept separate and explicit." />
      <div className={styles.controls}>
        <label className={styles.field}>Environment
          <select value={environment} onChange={(event) => { setEnvironment(event.target.value as MetaEnvironment); setRows([]); setHasLoaded(false); setSelectedEntity(""); setTreeError(""); }}>
            <option value="production">Production</option><option value="sandbox">Sandbox</option><option value="demo">Demo</option>
          </select>
        </label>
        <label className={`${styles.field} ${styles.entity}`}>Ad Account / Entity
          <select value={selectedEntity} onChange={(event) => setSelectedEntity(event.target.value)}>
            <option value="">All stored entities</option>
            {entities.map((entity) => <option value={entity.value} key={entity.value}>{entity.label}</option>)}
          </select>
        </label>
        <label className={styles.field}>From
          <input type="date" value={dateStart} onChange={(event) => setDateStart(event.target.value)} />
        </label>
        <label className={styles.field}>To
          <input type="date" value={dateStop} onChange={(event) => setDateStop(event.target.value)} />
        </label>
        <button className={styles.button} type="button" onClick={() => void applyFilter()} disabled={loading}><Icon name="filter" /> {loading ? "Loading…" : "Apply Filter"}</button>
        <button className={styles.primaryButton} type="button" onClick={() => { setExtractError(""); setExtractOpen(true); }}><Icon name="download" /> Extract Breakdowns</button>
      </div>
      {treeError && <p className={styles.error} role="alert">{treeError}</p>}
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
                date_start: dateStart || null,
                date_stop: dateStop || null,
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
                })),
              }}
            />
            <button className={styles.exportButton} type="button" onClick={() => exportCsv(rows, group)} disabled={!hasLoaded || rows.length === 0}><Icon name="file-export" /> Export CSV</button>
          </div>
        </div>
        <div className={styles.tabs} role="tablist" aria-label="Breakdown groups">
          {GROUPS.map((item) => <button className={styles.tab} type="button" role="tab" aria-selected={item.value === group} key={item.value} onClick={() => { setGroup(item.value); setRows([]); setHasLoaded(false); }}>{item.label}</button>)}
        </div>
        <div className={styles.viewControls}>
          <div className={styles.toggle} aria-label="Breakdown view mode">
            <button type="button" aria-pressed={mode === "summary"} onClick={() => { setMode("summary"); setRows([]); setHasLoaded(false); }}>Summary</button>
            <button type="button" aria-pressed={mode === "raw"} onClick={() => { setMode("raw"); setRows([]); setHasLoaded(false); }}>Raw Daily Rows</button>
          </div>
          <span className={styles.panelHeading}>{hasLoaded ? `${rows.length} stored ${rows.length === 1 ? "row" : "rows"}` : "Apply a filter to load stored rows"}</span>
        </div>
        {error && <p className={styles.error} role="alert">{error}</p>}
        {loading ? <EmptyState>Loading stored breakdowns…</EmptyState> : hasLoaded && rows.length === 0 ? <EmptyState>No {group} breakdowns have been extracted for these filters yet.</EmptyState> : hasLoaded && rows.length > 0 ? (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead><tr><th>Dimension</th><th>Currency</th><th>Spend</th><th>Impressions</th><th>Reach</th><th>Clicks</th><th>CTR</th><th>CPC</th><th>CPM</th><th aria-label="Copy row" /></tr></thead>
              <tbody>{rows.map((row, index) => <tr key={`${row.dimension_key}-${row.date_start ?? ""}-${index}`} tabIndex={0} onClick={() => setSelectedRow(row)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") setSelectedRow(row); }}>
                <td className={styles.dimension} title={safeDimension(row)}>{safeDimension(row)}</td>
                <td>{valueText(row.currency)}</td><td>{valueText(row.spend)}</td><td>{valueText(row.impressions)}</td><td>{valueText(row.reach)}</td><td>{valueText(row.clicks)}</td><td>{valueText(row.ctr)}</td><td>{valueText(row.cpc)}</td><td>{valueText(row.cpm)}</td>
                <td className={styles.copyCell}><CopyButton value={JSON.stringify(row, null, 2)} stopPropagation /></td>
              </tr>)}</tbody>
            </table>
          </div>
        ) : !hasLoaded ? <EmptyState>{treeError ? "Entity options are unavailable; you can still apply the stored-data filter." : "Choose a breakdown group and apply the filter to view stored rows."}</EmptyState> : null}
      </section>
      <DetailDrawer title={selectedRow ? `Breakdown · ${safeDimension(selectedRow)}` : "Breakdown details"} open={Boolean(selectedRow)} onOpenChange={(open) => { if (!open) setSelectedRow(null); }}>
        {selectedRow && <DetailFields row={selectedRow} />}
      </DetailDrawer>
      {extractOpen && <Modal title="Extract breakdowns" description="This starts an explicit live Meta request after confirmation." onClose={() => setExtractOpen(false)}>
        <div className={styles.modalForm}>
          <p className={styles.panelHeading}>Select the breakdown groups to pull.</p>
          <div className={styles.groups}>{GROUPS.map((item) => <label className={styles.groupCheck} key={item.value}><input type="checkbox" checked={selectedGroups.includes(item.value)} onChange={(event) => setSelectedGroups((current) => event.target.checked ? [...current, item.value] : current.filter((value) => value !== item.value))} />{item.label}</label>)}</div>
          <label className={styles.field}>Date preset
            <select value={datePreset} onChange={(event) => setDatePreset(event.target.value)}><option value="last_7d">Last 7 days</option><option value="last_14d">Last 14 days</option><option value="last_30d">Last 30 days</option><option value="this_month">This month</option><option value="maximum">Maximum</option></select>
          </label>
          {extractError && <p className={styles.error} role="alert">{extractError}</p>}
          {extraction && <p role="status">Last extraction: <strong>{extraction.status}</strong> · {Object.entries(extraction.counts).map(([key, count]) => `${key}: ${count}`).join(" · ")}</p>}
          <div className={styles.viewControls}>
            <button className={styles.button} type="button" onClick={() => setExtractOpen(false)}>Cancel</button>
            <button className={styles.primaryButton} type="button" onClick={() => void runExtraction()} disabled={extracting || selectedGroups.length === 0}><Icon name="download" />{extracting ? "Extracting…" : "Confirm & Extract"}</button>
          </div>
        </div>
      </Modal>}
    </div>
  );
}
