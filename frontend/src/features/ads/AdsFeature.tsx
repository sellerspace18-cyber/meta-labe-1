"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel, formatMoney } from "@/components/ui";
import { adsApi } from "./api";
import type { Account, AdsStatus, Snapshot, SnapshotComparison, SnapshotItem } from "./types";

interface MetricSummary {
  spend: number;
  cpc: number;
  ctr: number;
  cpm: number;
  clicks: number;
  impressions: number;
  reach: number;
  conversions: number;
  roas: number;
}

const metricDefinitions: Array<{
  key: keyof MetricSummary;
  label: string;
  format: (value: number) => string;
  higherIsBetter: boolean;
}> = [
  { key: "spend", label: "Spend", format: formatMoney, higherIsBetter: false },
  { key: "cpc", label: "CPC", format: formatMoney, higherIsBetter: false },
  { key: "ctr", label: "CTR", format: (value) => `${value.toFixed(2)}%`, higherIsBetter: true },
  { key: "cpm", label: "CPM", format: formatMoney, higherIsBetter: false },
  { key: "clicks", label: "Clicks", format: formatCount, higherIsBetter: true },
  { key: "impressions", label: "Impressions", format: formatCount, higherIsBetter: true },
  { key: "reach", label: "Reach", format: formatCount, higherIsBetter: true },
  { key: "conversions", label: "Conversions", format: formatCount, higherIsBetter: true },
  { key: "roas", label: "ROAS", format: (value) => `${value.toFixed(2)}×`, higherIsBetter: true },
];

export function AdsFeature() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [status, setStatus] = useState<AdsStatus | null>(null);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [accountId, setAccountId] = useState("ALL");
  const [newSnapshotId, setNewSnapshotId] = useState("");
  const [oldSnapshotId, setOldSnapshotId] = useState("");
  const [comparison, setComparison] = useState<SnapshotComparison | null>(null);
  const [editingItem, setEditingItem] = useState<SnapshotItem | null>(null);
  const [editingNote, setEditingNote] = useState<SnapshotItem | null>(null);
  const [editValues, setEditValues] = useState({ campaign_name: "", ad_name: "", status: "", objective: "" });
  const [noteValue, setNoteValue] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  const visibleSnapshots = useMemo(
    () => accountId === "ALL" ? snapshots : snapshots.filter((snapshot) => snapshot.account_id === accountId),
    [accountId, snapshots],
  );

  useEffect(() => {
    let active = true;
    Promise.all([adsApi.accounts(), adsApi.snapshots(), adsApi.status()])
      .then(([accountResult, snapshotResult, statusResult]) => {
        if (!active) return;
        setAccounts(accountResult.accounts);
        setSnapshots(snapshotResult);
        setStatus(statusResult);
        const [newId, oldId] = defaultSnapshotIds(snapshotResult);
        setNewSnapshotId(newId);
        setOldSnapshotId(oldId);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Ads snapshots could not be loaded."));
      });
    return () => {
      active = false;
    };
  }, []);

  async function applyComparison(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newSnapshotId) {
      setError("Choose a new snapshot before confirming.");
      return;
    }
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const result = await adsApi.compare(
        oldSnapshotId ? Number(oldSnapshotId) : undefined,
        Number(newSnapshotId),
        accountId === "ALL" ? undefined : accountId,
      );
      setComparison(result);
    } catch (requestError) {
      setError(messageFor(requestError, "Snapshot comparison could not be loaded."));
    } finally {
      setLoading(false);
    }
  }

  async function syncFromMeta() {
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const result = await adsApi.sync();
      const updatedSnapshots = await adsApi.snapshots();
      setSnapshots(updatedSnapshots);
      const [newId, oldId] = defaultSnapshotIds(
        accountId === "ALL" ? updatedSnapshots : updatedSnapshots.filter((snapshot) => snapshot.account_id === accountId),
      );
      setNewSnapshotId(newId);
      setOldSnapshotId(oldId);
      setNotice(`${result.message} ${result.accounts_synced} accounts · ${result.campaigns_saved} campaigns.`);
    } catch (requestError) {
      setError(messageFor(requestError, "Meta sync could not be completed."));
    } finally {
      setLoading(false);
    }
  }

  function chooseAccount(value: string) {
    const available = value === "ALL" ? snapshots : snapshots.filter((snapshot) => snapshot.account_id === value);
    setAccountId(value);
    const [newId, oldId] = defaultSnapshotIds(available);
    setNewSnapshotId(newId);
    setOldSnapshotId(oldId);
  }

  function chooseNewSnapshot(value: string) {
    setNewSnapshotId(value);
    const selected = visibleSnapshots.find((snapshot) => String(snapshot.id) === value);
    const baseline = visibleSnapshots.find((snapshot) => String(snapshot.id) === oldSnapshotId);
    if (value === oldSnapshotId || (baseline && selected && baseline.account_id !== selected.account_id)) {
      setOldSnapshotId("");
    }
  }

  async function saveItem(itemId: number, update: Partial<SnapshotItem>) {
    setLoading(true);
    setError("");
    try {
      const updated = await adsApi.updateItem(itemId, update);
      setComparison((current) => current ? replaceComparedItem(current, updated) : current);
      setEditingItem(null);
      setEditingNote(null);
    } catch (requestError) {
      setError(messageFor(requestError, "The stored item could not be updated."));
    } finally {
      setLoading(false);
    }
  }

  async function deleteItem(item: SnapshotItem) {
    if (!window.confirm(`Delete "${item.ad_name || item.campaign_name || "this stored item"}" from MySQL?`)) return;
    setLoading(true);
    setError("");
    try {
      await adsApi.deleteItem(item.id);
      setComparison((current) => current ? removeComparedItem(current, item.id) : current);
      setNotice("Stored ad item deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "The stored item could not be deleted."));
    } finally {
      setLoading(false);
    }
  }

  const currentMetrics = summarize(comparison?.new_items ?? []);
  const baselineMetrics = summarize(comparison?.old_items ?? []);
  const selectedSnapshot = visibleSnapshots.find((snapshot) => String(snapshot.id) === newSnapshotId);
  const baselineOptions = visibleSnapshots.filter((snapshot) =>
    String(snapshot.id) !== newSnapshotId &&
    (!selectedSnapshot || snapshot.account_id === selectedSnapshot.account_id),
  );

  return (
    <>
      <PageHeading
        eyebrow="PERFORMANCE WORKSPACE"
        title="Ads & Compare"
        description="Compare saved MySQL snapshots, review delivery trends, and maintain stored ad records."
      />
      <Panel title="Snapshot comparison" action={<span className="panel-kicker">FILTERS APPLY ON CONFIRM</span>}>
        <form className="filter-row" onSubmit={(event) => void applyComparison(event)}>
          <label className="field">
            <span>Account</span>
            <select value={accountId} onChange={(event) => chooseAccount(event.target.value)}>
              <option value="ALL">All accounts</option>
              {accounts.map((account) => (
                <option key={account.account_id} value={account.account_id}>{account.name || account.account_id}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>New snapshot</span>
            <select value={newSnapshotId} onChange={(event) => chooseNewSnapshot(event.target.value)}>
              <option value="">Choose snapshot</option>
              {visibleSnapshots.map((snapshot) => <option key={snapshot.id} value={snapshot.id}>{snapshotLabel(snapshot)}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Old / baseline</span>
            <select value={oldSnapshotId} onChange={(event) => setOldSnapshotId(event.target.value)}>
              <option value="">No baseline</option>
              {baselineOptions.map((snapshot) => (
                <option key={snapshot.id} value={snapshot.id}>{snapshotLabel(snapshot)}</option>
              ))}
            </select>
          </label>
          <button className="button button-primary" type="submit" disabled={loading || !newSnapshotId}>
            {loading ? "Loading…" : "Confirm"}
          </button>
        </form>
        <div className="action-row">
          <button className="button button-secondary" type="button" onClick={() => void syncFromMeta()} disabled={loading || status?.emergency_stop}>
            {loading ? "Working…" : "Sync from Meta"}
          </button>
          <span className="muted">{status?.emergency_stop ? "Blocked while Emergency Stop is active." : "Sync is manual. Saved snapshots remain the source for this view."}</span>
        </div>
        {notice && <p className="success-message" role="status">{notice}</p>}
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </Panel>

      <section className="metrics-grid three-columns" aria-label="Snapshot performance KPIs">
        {metricDefinitions.map((metric) => {
          const value = currentMetrics[metric.key];
          const delta = value - baselineMetrics[metric.key];
          const improved = metric.higherIsBetter ? delta > 0 : delta < 0;
          return (
            <article className="metric-card" key={metric.key}>
              <div className="metric-card-top"><p>{metric.label}</p><span className={`delta-badge ${!comparison || delta === 0 ? "neutral" : improved ? "positive" : "negative"}`}>{comparison ? deltaLabel(delta, metric.format) : "Not applied"}</span></div>
              <strong>{comparison ? metric.format(value) : "—"}</strong>
              <small>{comparison ? oldSnapshotId ? "vs selected baseline" : "vs no baseline" : "Confirm snapshots to load"}</small>
            </article>
          );
        })}
      </section>

      <Panel title="Stored MySQL items" action={<span className="count-tag">{comparison?.new_items.length ?? 0} items</span>}>
        {!comparison ? (
          <EmptyState>Choose a snapshot and confirm to load its stored items.</EmptyState>
        ) : comparison.new_items.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Ad / campaign</th><th>Status</th><th>Spend</th><th>Clicks</th><th>CTR</th><th>Note</th><th>Actions</th></tr></thead>
              <tbody>
                {comparison.new_items.map((item) => (
                  <ItemRows
                    key={item.id}
                    item={item}
                    loading={loading}
                    editing={editingItem?.id === item.id}
                    editingNote={editingNote?.id === item.id}
                    values={editValues}
                    note={noteValue}
                    onEdit={() => {
                      setEditingItem(item);
                      setEditingNote(null);
                      setEditValues({
                        campaign_name: item.campaign_name ?? "",
                        ad_name: item.ad_name ?? "",
                        status: item.status ?? "",
                        objective: item.objective ?? "",
                      });
                    }}
                    onNote={() => {
                      setEditingItem(null);
                      setEditingNote(item);
                      setNoteValue(item.user_note ?? "");
                    }}
                    onCancel={() => {
                      setEditingItem(null);
                      setEditingNote(null);
                    }}
                    onFieldChange={(field, value) => setEditValues((current) => ({ ...current, [field]: value }))}
                    onNoteChange={setNoteValue}
                    onSave={() => void saveItem(item.id, editValues)}
                    onSaveNote={() => void saveItem(item.id, { user_note: noteValue })}
                    onDelete={() => void deleteItem(item)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState>No stored items are available in this snapshot.</EmptyState>
        )}
      </Panel>
    </>
  );
}

function ItemRows({
  item,
  loading,
  editing,
  editingNote,
  values,
  note,
  onEdit,
  onNote,
  onCancel,
  onFieldChange,
  onNoteChange,
  onSave,
  onSaveNote,
  onDelete,
}: {
  item: SnapshotItem;
  loading: boolean;
  editing: boolean;
  editingNote: boolean;
  values: { campaign_name: string; ad_name: string; status: string; objective: string };
  note: string;
  onEdit: () => void;
  onNote: () => void;
  onCancel: () => void;
  onFieldChange: (field: keyof typeof values, value: string) => void;
  onNoteChange: (value: string) => void;
  onSave: () => void;
  onSaveNote: () => void;
  onDelete: () => void;
}) {
  return (
    <>
      <tr>
        <td><strong>{item.ad_name || item.campaign_name || "Untitled ad"}</strong><small className="table-subtext">{item.campaign_name || item.account_id}</small></td>
        <td><span className={`status-tag ${item.status?.toLowerCase() === "active" ? "status-live" : ""}`}>{item.status || "Unknown"}</span></td>
        <td>{formatMoney(item.spend)}</td>
        <td>{formatCount(Number(item.clicks ?? 0))}</td>
        <td>{`${Number(item.ctr ?? 0).toFixed(2)}%`}</td>
        <td className="note-cell">{item.user_note || "—"}</td>
        <td>
          <div className="table-actions">
            <button type="button" className="text-button" onClick={onEdit} disabled={loading}>Edit</button>
            <button type="button" className="text-button" onClick={onNote} disabled={loading}>Note</button>
            <button type="button" className="text-button text-danger" onClick={onDelete} disabled={loading}>Delete</button>
          </div>
        </td>
      </tr>
      {(editing || editingNote) && (
        <tr className="editor-row">
          <td colSpan={7}>
            {editing ? (
              <div className="inline-editor">
                <label className="field"><span>Campaign name</span><input value={values.campaign_name} onChange={(event) => onFieldChange("campaign_name", event.target.value)} maxLength={255} /></label>
                <label className="field"><span>Ad name</span><input value={values.ad_name} onChange={(event) => onFieldChange("ad_name", event.target.value)} maxLength={255} /></label>
                <label className="field"><span>Status</span><input value={values.status} onChange={(event) => onFieldChange("status", event.target.value)} maxLength={64} /></label>
                <label className="field"><span>Objective</span><input value={values.objective} onChange={(event) => onFieldChange("objective", event.target.value)} maxLength={128} /></label>
                <div className="editor-actions"><button className="button button-primary" type="button" onClick={onSave} disabled={loading}>Save item</button><button className="button button-secondary" type="button" onClick={onCancel}>Cancel</button></div>
              </div>
            ) : (
              <div className="inline-editor note-editor">
                <label className="field"><span>Ad note</span><textarea value={note} onChange={(event) => onNoteChange(event.target.value)} maxLength={10000} rows={3} /></label>
                <div className="editor-actions"><button className="button button-primary" type="button" onClick={onSaveNote} disabled={loading}>Save note</button><button className="button button-secondary" type="button" onClick={onCancel}>Cancel</button></div>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

function summarize(items: SnapshotItem[]): MetricSummary {
  const spend = total(items, "spend");
  const clicks = total(items, "clicks");
  const impressions = total(items, "impressions");
  const roasValues = items.map((item) => item.roas).filter((value): value is number => typeof value === "number");
  return {
    spend,
    cpc: clicks ? spend / clicks : 0,
    ctr: impressions ? clicks / impressions * 100 : 0,
    cpm: impressions ? spend / impressions * 1000 : 0,
    clicks,
    impressions,
    reach: total(items, "reach"),
    conversions: total(items, "conversions"),
    roas: roasValues.length ? roasValues.reduce((sum, value) => sum + value, 0) / roasValues.length : 0,
  };
}

function defaultSnapshotIds(snapshots: Snapshot[]) {
  const latest = snapshots[0];
  if (!latest) return ["", ""];
  const baseline = snapshots.find((snapshot) => snapshot.id !== latest.id && snapshot.account_id === latest.account_id);
  return [String(latest.id), baseline ? String(baseline.id) : ""];
}

function total(items: SnapshotItem[], field: "spend" | "clicks" | "impressions" | "reach" | "conversions") {
  return items.reduce((sum, item) => sum + Number(item[field] ?? 0), 0);
}

function replaceComparedItem(comparison: SnapshotComparison, updated: SnapshotItem): SnapshotComparison {
  return {
    ...comparison,
    new_items: comparison.new_items.map((item) => item.id === updated.id ? updated : item),
    items: comparison.items.map((item) => item.new?.id === updated.id ? { ...item, new: updated } : item),
  };
}

function removeComparedItem(comparison: SnapshotComparison, itemId: number): SnapshotComparison {
  return {
    ...comparison,
    new_items: comparison.new_items.filter((item) => item.id !== itemId),
    items: comparison.items.filter((item) => item.new?.id !== itemId),
  };
}

function snapshotLabel(snapshot: Snapshot) {
  const date = new Date(snapshot.synced_at).toLocaleString("en", { dateStyle: "medium", timeStyle: "short" });
  return `#${snapshot.id} · ${date} · ${snapshot.total_campaigns} ads`;
}

function formatCount(value: number) {
  return Math.round(value).toLocaleString("en");
}

function deltaLabel(delta: number, format: (value: number) => string) {
  if (delta === 0) return `— ${format(0)}`;
  return `${delta > 0 ? "+" : "−"}${format(Math.abs(delta))}`;
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
