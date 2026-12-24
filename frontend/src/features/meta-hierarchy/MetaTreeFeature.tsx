"use client";

import Link from "next/link";
import { createPortal } from "react-dom";
import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";

import { AskAIButton, CopyButton, DetailDrawer, EmptyState, Icon, PageHeader } from "@/components/ui";
import { providersApi } from "@/features/ads-configuration/api";
import type { Provider } from "@/features/ads-configuration/types";
import { ApiError } from "@/services/api";
import { metaHierarchyApi } from "./api";
import styles from "./MetaTreeFeature.module.css";
import type {
  MetaEnvironment,
  MetaCrudNodeType,
  MetaExtractionResponse,
  MetaExtractRun,
  MetaLocalNodeFields,
  MetaNodeType,
  MetaReadiness,
  MetaReadinessIssue,
  MetaRecord,
  MetaTreeNode,
  MetaTreeResponse,
} from "./types";

type TreeEntry = { node: MetaTreeNode; type: MetaNodeType; children: TreeEntry[] };
type LocalActionMode = "edit" | "duplicate" | "delete";
type LocalAction =
  | { mode: "create"; nodeType: MetaCrudNodeType }
  | { mode: LocalActionMode; entry: TreeEntry };

const NODE_TYPES: Array<{ value: MetaNodeType; label: string }> = [
  { value: "profile", label: "Profile" },
  { value: "business", label: "Business" },
  { value: "ad_account", label: "Ad Account" },
  { value: "page", label: "Page" },
  { value: "campaign", label: "Campaign" },
  { value: "adset", label: "Ad Set" },
  { value: "ad", label: "Ad" },
  { value: "creative", label: "Creative" },
];
const DATE_PRESETS = [
  ["last_7d", "Last 7 days"],
  ["last_14d", "Last 14 days"],
  ["last_30d", "Last 30 days"],
  ["this_month", "This month"],
  ["maximum", "Maximum"],
];
const ICON_BY_TYPE: Record<MetaNodeType, string> = {
  profile: "user",
  business: "building",
  ad_account: "wallet",
  page: "file-lines",
  campaign: "bullhorn",
  adset: "layer-group",
  ad: "rectangle-ad",
  creative: "image",
};
const CRUD_NODE_TYPES: Array<{ value: MetaCrudNodeType; label: string }> = [
  { value: "business", label: "Business" },
  { value: "ad_account", label: "Ad Account" },
  { value: "campaign", label: "Campaign" },
  { value: "adset", label: "Ad Set" },
  { value: "ad", label: "Ad" },
];
type ProcessStatus = "idle" | "checking" | "ready" | "blocked" | "requesting" | "done" | "partial" | "failed";

function nodeId(node: MetaTreeNode, type: MetaNodeType): string {
  const field: Record<MetaNodeType, string> = {
    profile: "profile_id",
    business: "business_id",
    ad_account: "ad_account_id",
    page: "page_id",
    campaign: "campaign_id",
    adset: "adset_id",
    ad: "ad_id",
    creative: "creative_id",
  };
  const value = node[field[type]] ?? node.id;
  return value === null || value === undefined ? "" : String(value);
}

function nodeName(node: MetaTreeNode, type: MetaNodeType): string {
  const fallback = NODE_TYPES.find((item) => item.value === type)?.label ?? type;
  const value = node.name ?? node.title ?? nodeNameFallbackId(node, type);
  return value === null || value === undefined || value === "" ? fallback : String(value);
}

function nodeNameFallbackId(node: MetaTreeNode, type: MetaNodeType): string {
  return nodeId(node, type) || (NODE_TYPES.find((item) => item.value === type)?.label ?? type);
}

function asNodes(value: unknown): MetaTreeNode[] {
  return Array.isArray(value) ? value.filter((item): item is MetaTreeNode => Boolean(item) && typeof item === "object") : [];
}

function childrenFor(node: MetaTreeNode, type: MetaNodeType): TreeEntry[] {
  if (type === "business") {
    return [
      ...asNodes(node.ad_accounts).map((child) => ({ node: child, type: "ad_account" as const, children: childrenFor(child, "ad_account") })),
      ...asNodes(node.pages).map((child) => ({ node: child, type: "page" as const, children: [] })),
    ];
  }
  if (type === "ad_account") {
    return asNodes(node.campaigns).map((child) => ({ node: child, type: "campaign" as const, children: childrenFor(child, "campaign") }));
  }
  if (type === "campaign") {
    return asNodes(node.adsets).map((child) => ({ node: child, type: "adset" as const, children: childrenFor(child, "adset") }));
  }
  if (type === "adset") {
    return asNodes(node.ads).map((child) => ({ node: child, type: "ad" as const, children: childrenFor(child, "ad") }));
  }
  if (type === "ad") {
    const embedded = asNodes(node.creatives);
    const nested = node.creative && typeof node.creative === "object" ? [node.creative as MetaTreeNode] : [];
    const creativeId = node.creative_id;
    const linked = creativeId ? [{ creative_id: creativeId, name: node.creative_name, raw_json: node.creative_json }] as MetaTreeNode[] : [];
    return [...embedded, ...nested, ...linked].map((child) => ({ node: child, type: "creative" as const, children: [] }));
  }
  return [];
}

function treeEntries(tree: MetaTreeResponse | null): TreeEntry[] {
  if (!tree) return [];
  const entries: TreeEntry[] = asNodes(tree.businesses).map((business) => ({
    node: business,
    type: "business" as const,
    children: childrenFor(business, "business"),
  }));
  const nestedPageIds = new Set(entries.flatMap((entry) => entry.children.filter((child) => child.type === "page").map((child) => nodeId(child.node, "page"))));
  asNodes(tree.pages)
    .filter((page) => !nestedPageIds.has(nodeId(page, "page")))
    .forEach((page) => entries.push({ node: page, type: "page", children: [] }));
  return entries;
}

function flattenEntries(entries: TreeEntry[]): TreeEntry[] {
  return entries.flatMap((entry) => [entry, ...flattenEntries(entry.children)]);
}

function compactTreeSnapshot(tree: MetaTreeResponse | null) {
  const entities: Array<Record<string, unknown>> = [];
  const metricFields = ["currency", "spend", "impressions", "reach", "clicks", "ctr", "cpc", "cpm"];
  const visit = (entry: TreeEntry) => {
    if (entities.length >= 30) return;
    const node = entry.node;
    const metrics = Object.fromEntries(
      metricFields
        .filter((field) => Object.prototype.hasOwnProperty.call(node, field))
        .map((field) => [field, node[field]]),
    );
    entities.push({
      type: entry.type,
      name: nodeName(node, entry.type),
      id: nodeId(node, entry.type),
      status: node.status ?? null,
      metrics,
    });
    entry.children.forEach(visit);
  };
  treeEntries(tree).forEach(visit);
  return {
    environment: tree?.environment ?? null,
    entity_count: entities.length,
    entities,
  };
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value);
}

function statusClass(status: unknown) {
  const value = String(status ?? "").toLowerCase();
  if (value === "active") return styles.statusActive;
  if (value === "paused" || value === "archived" || value === "disabled") return styles.statusPaused;
  return "";
}

function statusLabel(status: unknown): string {
  const value = String(status ?? "").trim();
  if (!value) return "—";
  if (value === "1") return "Active";
  if (value === "2") return "Disabled";
  return value
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatBudget(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  const amount = String(value).trim();
  if (Number.isFinite(Number(amount)) && Number(amount) === 0) return "0";
  const [whole, fraction] = amount.split(".");
  if (!/^-?\d+$/.test(whole)) return amount;
  const groupedWhole = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const cleanFraction = fraction?.replace(/0+$/, "");
  return cleanFraction ? `${groupedWhole}.${cleanFraction}` : groupedWhole;
}

function countLabel(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

function filterEntry(entry: TreeEntry, needle: string): TreeEntry | null {
  if (!needle) return entry;
  const ownMatches = `${nodeName(entry.node, entry.type)} ${nodeId(entry.node, entry.type)} ${String(entry.node.status ?? "")}`.toLowerCase().includes(needle);
  const matchingChildren = entry.children
    .map((child) => filterEntry(child, needle))
    .filter((child): child is TreeEntry => child !== null);
  if (!ownMatches && matchingChildren.length === 0) return null;
  return { ...entry, children: ownMatches ? entry.children : matchingChildren };
}

function ActionableIssue({ issue }: { issue: MetaReadinessIssue }) {
  if (issue.severity === "INFO") {
    return (
      <p className={styles.informationalNote} role="note">
        <Icon name="circle-info" />
        {issue.message || "Meta returned an informational extraction note."}
      </p>
    );
  }
  const route = "/ads-configuration";
  return (
    <article className={styles.alertCard}>
      <div className={styles.alertHeader}>
        <Icon name="triangle-exclamation" />
        <strong>{issue.message || "Meta extraction needs attention"}</strong>
      </div>
      <p className={styles.alertMeta}>
        {issue.step && <>Step: <strong>{issue.step}</strong> · </>}
        Code: <strong>{issue.code}</strong>
        {issue.missing_item && <> · Missing: <strong>{issue.missing_item}</strong></>}
      </p>
      {issue.how_to_fix?.length ? <ul>{issue.how_to_fix.map((step, index) => <li key={`${index}-${step}`}>{step}</li>)}</ul> : null}
      <Link href={route}><Icon name="plug" /> Open Noyau Connections</Link>
    </article>
  );
}

function ExtractionAlerts({ readiness, result }: { readiness: MetaReadiness | null; result: MetaExtractionResponse | null }) {
  const issues = [
    ...(readiness?.ready === false ? readiness.issues : []),
    ...(result ? result.errors : []),
  ];
  if (issues.length === 0) return null;
  return <div className={styles.alertList} role="status">{issues.map((issue, index) => <ActionableIssue key={`${issue.code}-${issue.step ?? "readiness"}-${index}`} issue={issue} />)}</div>;
}

function ExtractionModal({
  title,
  description,
  children,
  onClose,
}: {
  title: string;
  description: string;
  children: ReactNode;
  onClose: () => void;
}) {
  useEffect(() => {
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  if (typeof document === "undefined") return null;
  return createPortal(
    <div
      className={styles.extractionOverlay}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className={styles.extractionDialog}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <header className={styles.extractionHeader}>
          <div>
            <h2>{title}</h2>
            <p>{description}</p>
          </div>
          <button
            className={styles.extractionClose}
            type="button"
            aria-label="Close dialog"
            onClick={onClose}
          >
            <Icon name="xmark" />
          </button>
        </header>
        {children}
      </section>
    </div>,
    document.body,
  );
}

function FirstRunGuide({ onExtract }: { onExtract: () => void }) {
  return (
    <div className={styles.firstRun}>
      <h3>Start with your Meta data</h3>
      <ol>
        <li><strong>1. Check Readiness</strong><span>Confirm Noyau has the provider settings and permissions needed for Meta.</span></li>
        <li><strong>2. Extract a Node</strong><span>Choose a profile, business, ad account, page, or campaign and explicitly confirm extraction.</span></li>
        <li><strong>3. Browse Stored Tree</strong><span>Review and filter the hierarchy saved to MySQL.</span></li>
      </ol>
      <button className={styles.primaryButton} type="button" onClick={onExtract}><Icon name="plus" /> Extract from Meta</button>
    </div>
  );
}

function NodeTree({
  entry,
  depth,
  forceExpanded,
  expandAll,
  onExtract,
  onDetails,
  onLocalAction,
}: {
  entry: TreeEntry;
  depth: number;
  forceExpanded: boolean;
  expandAll: boolean | null;
  onExtract: (entry: TreeEntry) => void;
  onDetails: (node: MetaTreeNode) => void;
  onLocalAction: (entry: TreeEntry, mode: LocalActionMode) => void;
}) {
  const [expanded, setExpanded] = useState(expandAll ?? depth < 1);
  const name = nodeName(entry.node, entry.type);
  const id = nodeId(entry.node, entry.type);
  const status = entry.node.effective_status ?? entry.node.status ?? entry.node.account_status;
  const statusText = statusLabel(status);
  const isBusinessGroup = entry.node.node_type === "business_group";
  const supportsLocalActions = !isBusinessGroup && CRUD_NODE_TYPES.some((item) => item.value === entry.type);
  const isLocal = id.startsWith("local_");
  const budgets = [
    { label: "Daily", value: entry.node.daily_budget },
    { label: "Lifetime", value: entry.node.lifetime_budget },
  ].filter((budget) => budget.value !== null && budget.value !== undefined);
  const currency = entry.node.currency ? `${String(entry.node.currency)} ` : "";
  return (
    <div className={styles.node}>
      <div className={styles.nodeRow}>
        {entry.children.length ? (
          <button className={styles.branchToggle} type="button" aria-label={`${expanded ? "Collapse" : "Expand"} ${name}`} onClick={() => setExpanded((value) => !value)}>
            <Icon name={expanded ? "chevron-down" : "chevron-right"} />
          </button>
        ) : <span className={styles.branchSpacer} />}
        <div className={styles.nodeBody}>
          <div className={styles.nodeIdentity}>
            <span className={styles.nodeIcon}><Icon name={ICON_BY_TYPE[entry.type]} /></span>
            <span className={styles.nodeLabel}>
              <strong title={name}>{name}</strong>
              <small>{isBusinessGroup ? "Direct accounts" : `${NODE_TYPES.find((item) => item.value === entry.type)?.label}${id ? ` · ${id}` : ""}`}</small>
            </span>
            {isLocal && <span className={styles.localBadge}>Local</span>}
          </div>
          <div className={styles.nodeMeta}>
            <span className={`${styles.status} ${statusClass(status)}`} title={`Status: ${statusText}`}>{statusText}</span>
            {entry.type === "campaign" && entry.node.objective != null && entry.node.objective !== "" && (
              <span className={styles.metaChip} title={`Objective: ${String(entry.node.objective)}`}>
                {String(entry.node.objective).replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase())}
              </span>
            )}
            {(entry.type === "campaign" || entry.type === "adset") && (budgets.length
              ? budgets.map((budget) => (
                <span className={styles.metaChip} key={budget.label}>
                  {budget.label} {currency}{budget.value === null || budget.value === undefined
                    ? <span title="Not returned by Meta">—</span>
                    : formatBudget(budget.value)}
                </span>
              ))
              : <span className={styles.metaChip} title="Not returned by Meta">Budget —</span>)}
            {entry.children.length > 0 && <span className={styles.count}>{entry.children.length} {entry.children.length === 1 ? "item" : "items"}</span>}
          </div>
        </div>
        <div className={styles.nodeActions}>
          {!isBusinessGroup && <button className={styles.iconAction} type="button" title={`Extract ${name}`} aria-label={`Extract ${name}`} onClick={() => onExtract(entry)}><Icon name="download" /></button>}
          <button className={styles.iconAction} type="button" title={`Details for ${name}`} aria-label={`Details for ${name}`} onClick={() => onDetails(entry.node)}><Icon name="circle-info" /></button>
          {supportsLocalActions && <>
            <button className={styles.iconAction} type="button" title={`Edit local MySQL ${name}`} aria-label={`Edit ${name}`} onClick={() => onLocalAction(entry, "edit")}><Icon name="pen-to-square" /></button>
            <button className={styles.iconAction} type="button" title={`Duplicate local MySQL ${name}`} aria-label={`Duplicate ${name}`} onClick={() => onLocalAction(entry, "duplicate")}><Icon name="copy" /></button>
            <button className={styles.iconAction} type="button" title={`Delete local MySQL ${name}`} aria-label={`Delete ${name}`} onClick={() => onLocalAction(entry, "delete")}><Icon name="trash" /></button>
          </>}
          {id && <CopyButton value={id} label="Copy ID" className={styles.iconAction} stopPropagation />}
        </div>
      </div>
      {(expanded || forceExpanded) && entry.children.length > 0 && <div className={styles.children}>{entry.children.map((child, index) => <NodeTree key={`${child.type}-${nodeId(child.node, child.type)}-${index}`} entry={child} depth={depth + 1} forceExpanded={forceExpanded} expandAll={expandAll} onExtract={onExtract} onDetails={onDetails} onLocalAction={onLocalAction} />)}</div>}
    </div>
  );
}

function LocalNodeDialog({
  action,
  environment,
  entries,
  busy,
  error,
  onClose,
  onSubmit,
}: {
  action: LocalAction;
  environment: MetaEnvironment;
  entries: TreeEntry[];
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (
    action: LocalAction,
    fields?: MetaLocalNodeFields,
    includeChildren?: boolean,
  ) => void;
}) {
  const isCreate = action.mode === "create";
  const source = action.mode === "create" ? null : action.entry.node;
  const [nodeType, setNodeType] = useState<MetaCrudNodeType>(
    action.mode === "create" ? action.nodeType : action.entry.type as MetaCrudNodeType,
  );
  const [parentId, setParentId] = useState("");
  const [name, setName] = useState(source ? nodeName(source, nodeType) : "");
  const [currency, setCurrency] = useState(source?.currency ? String(source.currency) : "USD");
  const [status, setStatus] = useState(
    source?.status !== undefined && source.status !== null
      ? String(source.status)
      : source?.account_status !== undefined && source.account_status !== null
        ? String(source.account_status)
        : "",
  );
  const [effectiveStatus, setEffectiveStatus] = useState(
    source?.effective_status == null ? "" : String(source.effective_status),
  );
  const [objective, setObjective] = useState(
    source?.objective == null ? "" : String(source.objective),
  );
  const [dailyBudget, setDailyBudget] = useState(
    source?.daily_budget == null ? "" : String(source.daily_budget),
  );
  const [lifetimeBudget, setLifetimeBudget] = useState(
    source?.lifetime_budget == null ? "" : String(source.lifetime_budget),
  );
  const [includeChildren, setIncludeChildren] = useState(true);

  const parentTypes: Record<MetaCrudNodeType, MetaCrudNodeType | null> = {
    business: null,
    ad_account: "business",
    campaign: "ad_account",
    adset: "campaign",
    ad: "adset",
  };
  const requiredParentType = parentTypes[nodeType];
  const availableParents = requiredParentType
    ? flattenEntries(entries).filter((entry) => entry.type === requiredParentType)
    : [];
  const showStatus = true;
  const showEffectiveStatus = nodeType === "campaign" || nodeType === "adset" || nodeType === "ad";
  const showObjective = nodeType === "campaign";
  const showBudgets = nodeType === "campaign" || nodeType === "adset";
  const entry = action.mode === "create" ? null : action.entry;

  if (action.mode === "delete") {
    return (
      <ExtractionModal
        title={`Delete ${nodeName(action.entry.node, action.entry.type)} locally`}
        description={`Environment: ${environment} · MySQL only`}
        onClose={() => { if (!busy) onClose(); }}
      >
        <div className={styles.modalForm}>
          <p className={styles.localWarning} role="alert">
            This deletes the selected node and its local child records from MySQL only
            ({action.entry.type === "business" ? "including its account, campaign, ad set, and ad descendants" : "including descendants under this node"}).
            It does not delete or change anything on Meta.
          </p>
          {error && <p className={styles.error} role="alert">{error}</p>}
          <div className={styles.fields}>
            <button className={styles.button} type="button" onClick={onClose} disabled={busy}>Cancel</button>
            <button className={styles.dangerButton} type="button" onClick={() => onSubmit(action)} disabled={busy}>
              <Icon name="trash" /> {busy ? "Deleting…" : "Delete from MySQL"}
            </button>
          </div>
        </div>
      </ExtractionModal>
    );
  }

  if (action.mode === "duplicate") {
    return (
      <ExtractionModal
        title={`Duplicate ${nodeName(action.entry.node, action.entry.type)} locally`}
        description={`Environment: ${environment} · MySQL only`}
        onClose={() => { if (!busy) onClose(); }}
      >
        <div className={styles.modalForm}>
          <p className={styles.informationalNote}>
            The copy receives a new local ID, “(Copy)” name, and a paused status where supported.
            No Meta ads or settings are changed.
          </p>
          <label className={styles.inlineCheck}>
            <input
              type="checkbox"
              checked={includeChildren}
              onChange={(event) => setIncludeChildren(event.target.checked)}
            />
            Include children
          </label>
          {error && <p className={styles.error} role="alert">{error}</p>}
          <div className={styles.fields}>
            <button className={styles.button} type="button" onClick={onClose} disabled={busy}>Cancel</button>
            <button className={styles.primaryButton} type="button" onClick={() => onSubmit(action, undefined, includeChildren)} disabled={busy}>
              <Icon name="copy" /> {busy ? "Duplicating…" : "Duplicate locally"}
            </button>
          </div>
        </div>
      </ExtractionModal>
    );
  }

  const submitForm = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields: MetaLocalNodeFields = { name: name.trim() };
    if (isCreate && requiredParentType) fields.parent_id = parentId;
    if (nodeType === "ad_account") fields.currency = currency.trim();
    if (showStatus && (status || !isCreate)) fields.status = status.trim() || null;
    if (showEffectiveStatus && (effectiveStatus || !isCreate)) {
      fields.effective_status = effectiveStatus.trim() || null;
    }
    if (showObjective && (objective || !isCreate)) fields.objective = objective.trim() || null;
    if (showBudgets) {
      if (dailyBudget || !isCreate) fields.daily_budget = dailyBudget.trim() || null;
      if (lifetimeBudget || !isCreate) fields.lifetime_budget = lifetimeBudget.trim() || null;
    }
    onSubmit(action, fields);
  };

  return (
    <ExtractionModal
      title={isCreate ? `Add ${CRUD_NODE_TYPES.find((item) => item.value === nodeType)?.label}` : `Edit ${nodeName(entry?.node ?? {}, nodeType)} locally`}
      description={`Environment: ${environment} · Local MySQL only`}
      onClose={() => { if (!busy) onClose(); }}
    >
      <form className={styles.modalForm} onSubmit={submitForm}>
        <div className={styles.fields}>
          {isCreate && <label className={styles.field}>Node type
            <select value={nodeType} onChange={(event) => {
              const nextType = event.target.value as MetaCrudNodeType;
              setNodeType(nextType);
              setParentId("");
            }}>
              {CRUD_NODE_TYPES.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}
            </select>
          </label>}
          {isCreate && requiredParentType && <label className={styles.field}>Parent
            <select value={parentId} onChange={(event) => setParentId(event.target.value)} required>
              <option value="">Select {CRUD_NODE_TYPES.find((item) => item.value === requiredParentType)?.label}</option>
              {availableParents.map((parent) => <option value={nodeId(parent.node, parent.type)} key={nodeId(parent.node, parent.type)}>
                {nodeName(parent.node, parent.type)} · {nodeId(parent.node, parent.type)}
              </option>)}
            </select>
          </label>}
          <label className={styles.field}>Name
            <input value={name} onChange={(event) => setName(event.target.value)} maxLength={255} required />
          </label>
          {nodeType === "ad_account" && <label className={styles.field}>Currency
            <input value={currency} onChange={(event) => setCurrency(event.target.value)} maxLength={8} required />
          </label>}
          {showStatus && <label className={styles.field}>Status
            <input value={status} onChange={(event) => setStatus(event.target.value)} maxLength={64} placeholder="PAUSED" />
          </label>}
          {showEffectiveStatus && <label className={styles.field}>Effective status
            <input value={effectiveStatus} onChange={(event) => setEffectiveStatus(event.target.value)} maxLength={64} />
          </label>}
          {showObjective && <label className={styles.field}>Objective
            <input value={objective} onChange={(event) => setObjective(event.target.value)} maxLength={64} />
          </label>}
          {showBudgets && <>
            <label className={styles.field}>Daily budget
              <input inputMode="decimal" value={dailyBudget} onChange={(event) => setDailyBudget(event.target.value)} placeholder="0.00000000" />
            </label>
            <label className={styles.field}>Lifetime budget
              <input inputMode="decimal" value={lifetimeBudget} onChange={(event) => setLifetimeBudget(event.target.value)} placeholder="0.00000000" />
            </label>
          </>}
        </div>
        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.fields}>
          <button className={styles.button} type="button" onClick={onClose} disabled={busy}>Cancel</button>
          <button className={styles.primaryButton} type="submit" disabled={busy || (isCreate && Boolean(requiredParentType) && !parentId)}>
            <Icon name={isCreate ? "plus" : "floppy-disk"} /> {busy ? "Saving…" : isCreate ? "Create locally" : "Save local changes"}
          </button>
        </div>
      </form>
    </ExtractionModal>
  );
}

export function MetaTreeFeature() {
  const environment: MetaEnvironment = "production";
  const [extractRunId, setExtractRunId] = useState(() => (
    typeof window === "undefined"
      ? "latest"
      : new URLSearchParams(window.location.search).get("extract_run_id") || "latest"
  ));
  const [extractRuns, setExtractRuns] = useState<MetaExtractRun[]>([]);
  const [tree, setTree] = useState<MetaTreeResponse | null>(null);
  const [treeLoading, setTreeLoading] = useState(true);
  const [treeError, setTreeError] = useState("");
  const [search, setSearch] = useState("");
  const [providers, setProviders] = useState<Provider[]>([]);
  const [providerId, setProviderId] = useState("");
  const [providerError, setProviderError] = useState("");
  const [capabilityCatalog, setCapabilityCatalog] = useState<Record<string, Record<string, unknown>> | null>(null);
  const [capabilityError, setCapabilityError] = useState("");
  const [selectedNode, setSelectedNode] = useState<MetaTreeNode | null>(null);
  const [extractModalOpen, setExtractModalOpen] = useState(false);
  const [localAction, setLocalAction] = useState<LocalAction | null>(null);
  const [localActionBusy, setLocalActionBusy] = useState(false);
  const [localActionError, setLocalActionError] = useState("");
  const [nodeType, setNodeType] = useState<MetaNodeType>("business");
  const [targetId, setTargetId] = useState("");
  const [includeChildren, setIncludeChildren] = useState(false);
  const [includeInsights, setIncludeInsights] = useState(false);
  const [datePreset, setDatePreset] = useState("last_7d");
  const [readiness, setReadiness] = useState<MetaReadiness | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessError, setReadinessError] = useState("");
  const [extraction, setExtraction] = useState<MetaExtractionResponse | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractionError, setExtractionError] = useState("");
  const [extractLabel, setExtractLabel] = useState("");
  const [processStatus, setProcessStatus] = useState<ProcessStatus>("idle");
  const [expandAll, setExpandAll] = useState<boolean | null>(null);
  const [treeExpansionRevision, setTreeExpansionRevision] = useState(0);

  const loadTree = useCallback(async () => {
    try {
      const result = await metaHierarchyApi.tree({
        environment,
        extract_run_id: extractRunId === "latest" ? undefined : extractRunId,
      });
      setTree(result);
      if (asNodes(result.businesses).length === 0) setSearch("");
      return true;
    } catch (error) {
      setTreeError(error instanceof Error ? error.message : "The stored tree could not be loaded.");
      return false;
    } finally {
      setTreeLoading(false);
    }
  }, [environment, extractRunId]);

  useEffect(() => {
    let active = true;
    metaHierarchyApi.extractRuns().then((runs) => {
      if (active) setExtractRuns(runs);
    }).catch((error: unknown) => {
      if (active) setTreeError(error instanceof Error ? error.message : "Extract runs could not be loaded.");
    });
    return () => { active = false; };
  }, [environment]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadTree(), 0);
    return () => window.clearTimeout(timer);
  }, [loadTree]);

  useEffect(() => {
    let active = true;
    providersApi.list().then(({ providers: available }) => {
      if (active) setProviders(available);
    }).catch((error: unknown) => {
      if (active) setProviderError(error instanceof ApiError ? error.message : "Provider options could not be loaded.");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    metaHierarchyApi.requirements({ environment: "production" }).then((response) => {
      if (active) setCapabilityCatalog(response.requirements);
    }).catch((error: unknown) => {
      if (active) {
        setCapabilityError(error instanceof Error ? error.message : "Meta node capabilities could not be loaded.");
      }
    });
    return () => { active = false; };
  }, []);

  const entries = useMemo(() => treeEntries(tree), [tree]);
  const flattenedEntries = useMemo(() => flattenEntries(entries), [entries]);
  const visibleEntries = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return entries
      .map((entry) => filterEntry(entry, needle))
      .filter((entry): entry is TreeEntry => entry !== null);
  }, [entries, search]);

  const checkReadiness = useCallback(async () => {
    setReadinessLoading(true);
    setReadiness(null);
    setReadinessError("");
    setExtraction(null);
    setExtractionError("");
    setProcessStatus("checking");
    try {
      const response = await metaHierarchyApi.requirements({
        environment,
        node_type: nodeType,
        target_id: nodeType === "profile" ? undefined : targetId || undefined,
        provider_id: providerId ? Number(providerId) : undefined,
      });
      const result = response.readiness ?? null;
      setReadiness(result);
      setProcessStatus(result?.ready ? "ready" : "blocked");
    } catch (error) {
      setReadinessError(error instanceof Error ? error.message : "Readiness could not be checked.");
      setProcessStatus("failed");
    } finally {
      setReadinessLoading(false);
    }
  }, [environment, nodeType, providerId, targetId]);

  const openNodeExtraction = (entry: TreeEntry) => {
    setNodeType(entry.type);
    setTargetId(nodeId(entry.node, entry.type));
    setExtractLabel("");
    if (typeof entry.node.provider_id === "number" || typeof entry.node.provider_id === "string") {
      setProviderId(String(entry.node.provider_id));
    }
    setIncludeChildren(false);
    setIncludeInsights(false);
    setReadiness(null);
    setReadinessError("");
    setExtraction(null);
    setExtractionError("");
    setProcessStatus("idle");
    setExtractModalOpen(true);
  };

  const runExtraction = async () => {
    setExtracting(true);
    setExtractionError("");
    setProcessStatus("requesting");
    try {
      const response = await metaHierarchyApi.extract({
        environment,
        node_type: nodeType,
        label: extractLabel.trim() || undefined,
        target_id: nodeType === "profile" ? undefined : targetId || undefined,
        provider_id: providerId ? Number(providerId) : undefined,
        include_children: includeChildren,
        include_insights: supportsAdsInsights && includeInsights,
        date_preset: datePreset,
      });
      setExtraction(response);
      setProcessStatus(response.status === "ok" ? "done" : response.status);
      if (response.extract_run_id) {
        setExtractRunId(response.extract_run_id);
        setExtractRuns(await metaHierarchyApi.extractRuns());
        const runTree = await metaHierarchyApi.tree({
          environment,
          extract_run_id: response.extract_run_id,
        });
        setTree(runTree);
      }
    } catch (error) {
      setExtractionError(error instanceof Error ? error.message : "Meta extraction failed.");
      setProcessStatus("failed");
    } finally {
      setExtracting(false);
    }
  };

  const resetExtractionCheck = () => {
    setReadiness(null);
    setReadinessError("");
    setExtraction(null);
    setExtractionError("");
    setProcessStatus("idle");
  };

  const openExtractionModal = () => {
    setNodeType("business");
    setTargetId("");
    setExtractLabel("");
    setIncludeChildren(false);
    setIncludeInsights(false);
    resetExtractionCheck();
    setExtractModalOpen(true);
  };

  const openLocalAction = (entry: TreeEntry, mode: LocalActionMode) => {
    setLocalAction({ mode, entry });
    setLocalActionError("");
  };

  const runLocalAction = async (
    action: LocalAction,
    fields?: MetaLocalNodeFields,
    includeChildren = true,
  ) => {
    setLocalActionBusy(true);
    setLocalActionError("");
    try {
      if (action.mode === "create") {
        await metaHierarchyApi.createLocalNode(action.nodeType, {
          ...(fields ?? {}),
          environment,
        });
      } else {
        const id = nodeId(action.entry.node, action.entry.type);
        if (action.mode === "edit") {
          await metaHierarchyApi.updateLocalNode(
            action.entry.type as MetaCrudNodeType,
            id,
            environment,
            fields ?? {},
          );
        } else if (action.mode === "duplicate") {
          await metaHierarchyApi.duplicateLocalNode(
            action.entry.type as MetaCrudNodeType,
            id,
            environment,
            includeChildren,
          );
        } else {
          await metaHierarchyApi.deleteLocalNode(
            action.entry.type as MetaCrudNodeType,
            id,
            environment,
          );
        }
      }
      await loadTree();
      setLocalAction(null);
    } catch (error) {
      setLocalActionError(error instanceof Error ? error.message : "The local MySQL operation failed.");
    } finally {
      setLocalActionBusy(false);
    }
  };

  const treeLoaded = tree?.environment === environment && !treeLoading;
  const businessCount = treeLoaded
    ? asNodes(tree?.businesses).filter((business) => business.node_type !== "business_group").length
    : 0;
  const accountCount = treeLoaded
    ? flattenedEntries.filter((entry) => entry.type === "ad_account").length
    : 0;
  const campaignCount = treeLoaded
    ? flattenedEntries.filter((entry) => entry.type === "campaign").length
    : 0;
  const adsetCount = treeLoaded
    ? flattenedEntries.filter((entry) => entry.type === "adset").length
    : 0;
  const adCount = treeLoaded
    ? flattenedEntries.filter((entry) => entry.type === "ad").length
    : 0;
  const pageCount = treeLoaded
    ? flattenedEntries.filter((entry) => entry.type === "page").length
    : 0;
  const treeSummary = [
    ...(businessCount > 0 ? [countLabel(businessCount, "Business", "Businesses")] : []),
    countLabel(accountCount, "Account"),
    countLabel(campaignCount, "Campaign"),
    countLabel(adsetCount, "Ad Set", "Ad Sets"),
    countLabel(adCount, "Ad"),
    ...(pageCount > 0 ? [countLabel(pageCount, "Page")] : []),
  ].join(" · ");
  const noStoredBusinesses = treeLoaded && businessCount === 0 && accountCount === 0;
  const showFirstRun = noStoredBusinesses && search.trim() === "";
  const automaticProviderSlug = "meta-production";
  const automaticProvider = providers.find((provider) => provider.slug === automaticProviderSlug);
  const nodeCapabilities = capabilityCatalog?.[nodeType];
  const supportsDiscovery = nodeCapabilities?.supports_discovery === true;
  const supportsAdsInsights = nodeCapabilities?.supports_ads_insights === true;
  const persistenceFailure = Boolean(extraction?.errors.some((issue) => issue.step?.startsWith("persist_")));
  const processSteps = [
    {
      label: "1. Checking Noyau Readiness",
      status: processStatus === "checking" ? "In progress" : readiness?.ready ? "Complete" : processStatus === "blocked" ? "Blocked" : processStatus === "failed" && !readiness ? "Failed" : "Waiting",
      className: processStatus === "checking" ? styles.processActive : readiness?.ready ? styles.processComplete : processStatus === "blocked" ? styles.processBlocked : processStatus === "failed" && !readiness ? styles.processFailed : "",
    },
    {
      label: "2. Requesting Data from Meta",
      status: processStatus === "requesting" ? "In progress" : extraction?.status === "ok" || extraction?.status === "partial" || (extraction?.status === "failed" && persistenceFailure) ? "Complete" : extraction?.status === "blocked" ? "Blocked" : extraction?.status === "failed" || (processStatus === "failed" && !readinessError) ? "Failed" : "Waiting",
      className: processStatus === "requesting" ? styles.processActive : extraction?.status === "ok" || extraction?.status === "partial" || (extraction?.status === "failed" && persistenceFailure) ? styles.processComplete : extraction?.status === "blocked" ? styles.processBlocked : extraction?.status === "failed" || (processStatus === "failed" && !readinessError) ? styles.processFailed : "",
    },
    {
      label: "3. Saving to MySQL",
      status: extraction?.status === "ok" ? "Complete" : extraction?.status === "partial" ? "Partial" : persistenceFailure ? "Failed" : extraction?.status === "blocked" || extraction?.status === "failed" ? "Not started" : "Waiting",
      className: extraction?.status === "ok" ? styles.processComplete : extraction?.status === "partial" ? styles.processPartial : persistenceFailure ? styles.processFailed : "",
    },
    {
      label: "4. Done / Partial / Blocked / Failed",
      status: extraction?.status ?? (processStatus === "failed" ? "failed" : readiness?.ready === false ? "blocked" : "Waiting"),
      className: processStatus === "done" ? styles.processComplete : processStatus === "partial" ? styles.processPartial : processStatus === "blocked" ? styles.processBlocked : processStatus === "failed" ? styles.processFailed : "",
    },
  ];

  return (
    <div className={styles.feature}>
      <PageHeader
        eyebrow="META HIERARCHY"
        title="Tree & Extract"
        subtitle="Step 1: Extract data from Meta. Step 2: Browse and filter stored data from MySQL."
        action={<button className={styles.primaryButton} type="button" onClick={openExtractionModal}><Icon name="plus" /> Extract from Meta</button>}
      />
      <div className={styles.controls}>
        <label className={styles.field}>
          Snapshot / Extract Run
          <select value={extractRunId} onChange={(event) => {
            const nextRunId = event.target.value;
            setExtractRunId(nextRunId);
            setTreeLoading(true);
            setTreeError("");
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
        {!noStoredBusinesses && <label className={`${styles.field} ${styles.search}`}>
          Search tree
          <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search names, IDs, or status" disabled={!treeLoaded} />
        </label>}
        <button className={styles.button} type="button" onClick={() => {
          setLocalAction({ mode: "create", nodeType: "business" });
          setLocalActionError("");
        }}>
          <Icon name="plus" /> Add Node
        </button>
        <button className={styles.button} type="button" onClick={() => {
          setTreeLoading(true);
          setTreeError("");
          void loadTree();
        }} disabled={treeLoading}>
          <Icon name="arrows-rotate" /> {treeLoading ? "Refreshing…" : "Refresh Stored Tree"}
        </button>
      </div>
      {providerError && <p className={styles.error} role="alert">{providerError}</p>}
      {treeError && <p className={styles.error} role="alert">{treeError}</p>}
      <section className={styles.panel}>
        <div className={styles.sectionHeading}>
          <div>
            <h2>Stored hierarchy</h2>
            <p>Expand a branch to inspect its children. Extraction is always a separate, confirmed action.</p>
          </div>
          <div className={styles.sectionActions}>
            <span className={styles.treeSummary}>{treeLoaded ? treeSummary : "Loading counts…"}</span>
            <button
              className={styles.toolbarButton}
              type="button"
              onClick={() => {
                setExpandAll(true);
                setTreeExpansionRevision((revision) => revision + 1);
              }}
              disabled={!treeLoaded || entries.length === 0}
            >
              Expand All
            </button>
            <button
              className={styles.toolbarButton}
              type="button"
              onClick={() => {
                setExpandAll(false);
                setTreeExpansionRevision((revision) => revision + 1);
              }}
              disabled={!treeLoaded || entries.length === 0}
            >
              Collapse All
            </button>
            <AskAIButton
              scope="meta_ads"
              title="Meta Tree Analysis"
              data={compactTreeSnapshot(tree)}
            />
          </div>
        </div>
        {tree?.environment !== environment ? <EmptyState>{treeError ? "The stored tree is unavailable for this environment." : "Loading stored tree…"}</EmptyState> : treeLoading && !tree ? <EmptyState>Loading stored tree…</EmptyState> : showFirstRun ? (
          <FirstRunGuide onExtract={openExtractionModal} />
        ) : visibleEntries.length ? (
          <div className={styles.tree}>
            {visibleEntries.map((entry, index) => <NodeTree key={`${entry.type}-${nodeId(entry.node, entry.type)}-${index}-${treeExpansionRevision}`} entry={entry} depth={0} forceExpanded={Boolean(search.trim()) || entry.node.node_type === "business_group"} expandAll={expandAll} onExtract={openNodeExtraction} onDetails={setSelectedNode} onLocalAction={openLocalAction} />)}
          </div>
        ) : <EmptyState>{search.trim() ? "No stored hierarchy matches this search." : "No stored hierarchy is available for this environment."}</EmptyState>}
      </section>
      <DetailDrawer title={selectedNode ? `Details · ${nodeName(selectedNode, inferNodeType(selectedNode))}` : "Details"} open={Boolean(selectedNode)} onOpenChange={(open) => { if (!open) setSelectedNode(null); }}>
        {selectedNode && <dl className={styles.detailFields}>{Object.entries(selectedNode).map(([field, value]) => {
          const rendered = displayValue(value);
          return <div className={styles.detailField} key={field}><dt>{field}</dt><dd><span title={value === null || value === undefined ? "Not returned by Meta" : undefined} className={field === "raw_json" || (typeof value === "object" && value !== null) ? styles.jsonValue : undefined}>{rendered}</span>{value !== null && value !== undefined && <CopyButton value={typeof value === "string" ? value : rendered} />}</dd></div>;
        })}</dl>}
      </DetailDrawer>
      {localAction && <LocalNodeDialog
        key={`${localAction.mode}-${localAction.mode === "create" ? localAction.nodeType : nodeId(localAction.entry.node, localAction.entry.type)}`}
        action={localAction}
        environment={environment}
        entries={entries}
        busy={localActionBusy}
        error={localActionError}
        onClose={() => setLocalAction(null)}
        onSubmit={(action, fields, includeChildren) => {
          void runLocalAction(action, fields, includeChildren);
        }}
      />}
      {extractModalOpen && (
        <ExtractionModal
          title={`Extract ${NODE_TYPES.find((item) => item.value === nodeType)?.label ?? nodeType}`}
          description={`Environment: ${environment}`}
          onClose={() => { if (!extracting) setExtractModalOpen(false); }}
        >
          <div className={styles.modalForm}>
            <section className={styles.processSection}>
              <h3>Step A · Configure & Check</h3>
              <div className={styles.fields}>
                <label className={styles.field}>Snapshot name (optional)
                  <input value={extractLabel} onChange={(event) => setExtractLabel(event.target.value)} placeholder="Auto-name from entity and time window" />
                </label>
                <label className={styles.field}>Node Type
                  <select value={nodeType} onChange={(event) => {
                    const selectedNodeType = event.target.value as MetaNodeType;
                    setNodeType(selectedNodeType);
                    if (capabilityCatalog?.[selectedNodeType]?.supports_ads_insights !== true) setIncludeInsights(false);
                    resetExtractionCheck();
                  }}>
                    {NODE_TYPES.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}
                  </select>
                </label>
                {nodeType !== "profile" && <label className={styles.field}>Target ID (optional)
                  <input value={targetId} onChange={(event) => { setTargetId(event.target.value); resetExtractionCheck(); }} placeholder={supportsDiscovery ? "Leave blank for discovery" : "Enter target ID"} />
                </label>}
                <label className={styles.field}>Provider
                  <select value={providerId} onChange={(event) => { setProviderId(event.target.value); resetExtractionCheck(); }}>
                    <option value="">{automaticProvider ? `Automatic: ${automaticProvider.name} (#${automaticProvider.id})` : "Automatic provider selection"}</option>
                    {providers.filter((provider) => provider.category === "META").map((provider) => <option value={provider.id} key={provider.id}>{provider.name} (#{provider.id})</option>)}
                  </select>
                </label>
                <label className={styles.inlineCheck}><input type="checkbox" checked={includeChildren} onChange={(event) => setIncludeChildren(event.target.checked)} /> Include Children</label>
                <div className={styles.insightsOption}>
                  <label className={styles.inlineCheck}>
                    <input
                      type="checkbox"
                      checked={supportsAdsInsights && includeInsights}
                      disabled={!supportsAdsInsights || Boolean(capabilityError)}
                      onChange={(event) => setIncludeInsights(event.target.checked)}
                    />
                    Include Insights
                  </label>
                  {!capabilityCatalog && !capabilityError && (
                    <p className={styles.informationalNote} role="note">Loading Meta node capabilities…</p>
                  )}
                  {capabilityError && (
                    <p className={styles.informationalNote} role="note">Capabilities could not be loaded; Ads Insights remain disabled.</p>
                  )}
                  {capabilityCatalog && !supportsAdsInsights && (
                    <p className={styles.informationalNote} role="note">
                      Meta Ads Insights are not available for {nodeType.replace("_", " ")} nodes. Select Ad Account, Campaign, Ad Set, or Ad.
                    </p>
                  )}
                </div>
                <label className={styles.field}>Date Preset
                  <select value={datePreset} onChange={(event) => setDatePreset(event.target.value)}>{DATE_PRESETS.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select>
                </label>
              </div>
              {providerError && <p className={styles.error} role="alert">{providerError}</p>}
              {readinessError && <p className={styles.error} role="alert">{readinessError}</p>}
              <div className={styles.fields}>
                <button className={styles.button} type="button" onClick={() => void checkReadiness()} disabled={readinessLoading || extracting}>
                  <Icon name="shield-check" /> {readinessLoading ? "Checking…" : "Check Readiness"}
                </button>
                <button className={styles.primaryButton} type="button" onClick={() => void runExtraction()} disabled={!readiness?.ready || readinessLoading || extracting}>
                  <Icon name="download" /> {extracting ? "Extracting…" : "Confirm & Extract"}
                </button>
              </div>
              <ExtractionAlerts readiness={readiness} result={null} />
              {extractionError && <p className={styles.error} role="alert">{extractionError}</p>}
            </section>
            <section className={styles.processSection}>
              <h3>Step B · Live Process & Result</h3>
              <ol className={styles.processTracker} aria-label="Extraction progress">
                {processSteps.map((step) => <li className={`${styles.processStep} ${step.className}`} key={step.label}><span>{step.label}</span><strong>{step.status}</strong></li>)}
              </ol>
              {extraction && (
                <div className={styles.resultBlock} role="status">
                  <p>Extraction status: <strong>{extraction.status}</strong></p>
                  <div className={styles.resultBadges} aria-label="Extracted counts">
                    {Object.entries(extraction.counts).map(([key, count]) => <span className={styles.resultBadge} key={key}>{key}: {count}</span>)}
                  </div>
                  {extraction.throttle_usage && Object.keys(extraction.throttle_usage).length > 0 && <div className={styles.resultBadges} aria-label="Throttle usage">
                    {Object.entries(extraction.throttle_usage).map(([key, value]) => <span className={styles.resultBadge} key={key}>Throttle {key}: {displayValue(value)}</span>)}
                  </div>}
                </div>
              )}
              {extraction && <ExtractionAlerts readiness={null} result={extraction} />}
              {extraction?.extract_run_id && <div className={styles.fields}>
                <Link className={styles.button} href={`/meta-hierarchy?extract_run_id=${encodeURIComponent(extraction.extract_run_id)}`}>View this run in Overview</Link>
                <Link className={styles.button} href={`/meta-hierarchy/breakdowns?extract_run_id=${encodeURIComponent(extraction.extract_run_id)}`}>View this run in Breakdowns</Link>
              </div>}
              <div className={styles.fields}>
                <button className={styles.button} type="button" onClick={() => setExtractModalOpen(false)} disabled={extracting}>Close</button>
                {extraction && <button className={styles.primaryButton} type="button" onClick={async () => {
                  if (await loadTree()) setExtractModalOpen(false);
                }} disabled={treeLoading || extracting}>
                  <Icon name="arrows-rotate" /> Refresh Tree & Close
                </button>}
              </div>
            </section>
          </div>
        </ExtractionModal>
      )}
    </div>
  );
}

function inferNodeType(node: MetaRecord): MetaNodeType {
  if ("creative_id" in node) return "creative";
  if ("ad_id" in node) return "ad";
  if ("adset_id" in node) return "adset";
  if ("campaign_id" in node) return "campaign";
  if ("page_id" in node) return "page";
  if ("ad_account_id" in node) return "ad_account";
  if ("business_id" in node) return "business";
  return "profile";
}
