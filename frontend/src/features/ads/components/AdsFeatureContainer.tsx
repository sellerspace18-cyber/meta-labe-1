"use client";

import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel, formatMoney } from "@/components/ui";
import { adsApi } from "../api";
import type {
  Account,
  AdsStatus,
  Snapshot,
  ClassifiedResponse,
  ClassifiedCampaign,
  ClassifiedAd,
  DatePreset,
  SyncProgress,
} from "../types";

type Tab = "campaigns" | "adsets" | "ads" | "breakdowns";

interface Metrics {
  spend: number;
  impressions: number;
  clicks: number;
  ctr: number;
  cpc: number;
  cpm: number;
  conversions: number;
  roas: number;
}

const dateOptions: Array<{ value: DatePreset; label: string }> = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "last_7d", label: "Last 7 days" },
  { value: "last_30d", label: "Last 30 days" },
];

const syncSteps = [
  "Checking safety controls & active accounts",
  "Fetching Meta Campaigns, Ad Sets & Creatives",
  "Fetching Meta Audience & Placement Breakdowns",
  "Saving classified snapshot to MySQL",
  "Sync completed",
];

export function AdsFeature() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [status, setStatus] = useState<AdsStatus | null>(null);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [datePreset, setDatePreset] = useState<DatePreset>("last_30d");
  const [accountId, setAccountId] = useState("ALL");
  const [snapshotId, setSnapshotId] = useState("");
  const [baselineId, setBaselineId] = useState("");
  const [data, setData] = useState<ClassifiedResponse | null>(null);
  const [baselineData, setBaselineData] = useState<ClassifiedResponse | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("campaigns");
  const [drillCampaignId, setDrillCampaignId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [syncPolling, setSyncPolling] = useState(false);
  const [syncModalOpen, setSyncModalOpen] = useState(false);
  const [syncProgress, setSyncProgress] = useState<SyncProgress | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editingCampaign, setEditingCampaign] = useState<ClassifiedCampaign | null>(null);
  const [editingAd, setEditingAd] = useState<ClassifiedAd | null>(null);
  const syncStartedAt = useRef(0);

  useEffect(() => {
    let active = true;
    Promise.all([adsApi.accounts(), adsApi.snapshots(), adsApi.status()])
      .then(([accountResult, snapshotResult, statusResult]) => {
        if (!active) return;
        setAccounts(accountResult.accounts);
        setSnapshots(snapshotResult);
        setStatus(statusResult);
        const latest = snapshotResult.find((snapshot) => snapshot.date_preset === "last_30d");
        setSnapshotId(latest ? String(latest.id) : "");
        setBaselineId(latest
          ? String(snapshotResult.find((snapshot) =>
            snapshot.id !== latest.id
            && snapshot.account_id === latest.account_id
            && snapshot.date_preset === "last_30d")?.id ?? "")
          : "");
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Ads data could not be loaded."));
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!syncing || !syncPolling) return;
    let active = true;
    let requestPending = false;
    const pollStatus = async () => {
      if (requestPending) return;
      requestPending = true;
      try {
        const progress = await adsApi.syncStatus();
        if (!active) return;
        const startedAt = progress.started_at
          ? new Date(progress.started_at).getTime()
          : 0;
        if (startedAt < syncStartedAt.current) return;
        setSyncProgress(progress);
        setError("");
        if (!progress.in_progress && progress.completed_at) {
          setSyncPolling(false);
        }
      } catch (requestError) {
        if (active) {
          setError(messageFor(requestError, "Sync progress could not be refreshed."));
        }
      } finally {
        requestPending = false;
      }
    };
    void pollStatus();
    const interval = window.setInterval(() => void pollStatus(), 700);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [syncPolling, syncing]);

  const visibleSnapshots = useMemo(
    () => snapshots.filter((snapshot) =>
      (accountId === "ALL" || snapshot.account_id === accountId)
      && (!snapshot.date_preset || snapshot.date_preset === datePreset),
    ),
    [accountId, datePreset, snapshots],
  );

  function applyLocalFilter(nextAccountId: string, nextDatePreset: DatePreset) {
    const matching = snapshots.filter((snapshot) =>
      (nextAccountId === "ALL" || snapshot.account_id === nextAccountId)
      && snapshot.date_preset === nextDatePreset,
    );
    const latest = matching[0];
    setSnapshotId(latest ? String(latest.id) : "");
    setBaselineId(latest
      ? String(matching.find((snapshot) => snapshot.id !== latest.id)?.id ?? "")
      : "");
  }

  async function refreshClassifiedView(): Promise<boolean> {
    const updatedSnapshots = await adsApi.snapshots(accountId === "ALL" ? undefined : accountId);
    setSnapshots(updatedSnapshots);
    const matching = updatedSnapshots.filter((snapshot) =>
      snapshot.date_preset === datePreset
      && (accountId === "ALL" || snapshot.account_id === accountId),
    );
    const latest = matching[0];
    if (!latest) return false;

    setSnapshotId(String(latest.id));
    const baseline = matching.find((snapshot) => snapshot.id !== latest.id);
    setBaselineId(baseline ? String(baseline.id) : "");
    const [primary, baselineResult] = await Promise.all([
      adsApi.classified({
        snapshotId: latest.id,
        compareSnapshotId: baseline?.id,
        datePreset,
      }),
      baseline
        ? adsApi.classified({ snapshotId: baseline.id, datePreset })
        : Promise.resolve(null),
    ]);
    setData(primary);
    setBaselineData(baselineResult);
    return true;
  }

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!snapshotId) {
      setError("Choose a snapshot before confirming.");
      return;
    }
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const selectedAccount = accountId === "ALL" ? undefined : accountId;
      const primary = adsApi.classified({
        snapshotId: Number(snapshotId),
        compareSnapshotId: baselineId ? Number(baselineId) : undefined,
        datePreset,
        campaignId: drillCampaignId ?? undefined,
      });
      const baseline = baselineId
        ? adsApi.classified({
          snapshotId: Number(baselineId),
          datePreset,
          campaignId: drillCampaignId ?? undefined,
        })
        : Promise.resolve(null);
      const [primaryResult, baselineResult] = await Promise.all([primary, baseline]);
      if (selectedAccount) {
        const snapshotAccount = primaryResult.snapshot?.account_id;
        if (snapshotAccount && snapshotAccount !== selectedAccount) {
          throw new Error("The selected snapshot does not belong to this account.");
        }
      }
      setData(primaryResult);
      setBaselineData(baselineResult);
    } catch (requestError) {
      setError(messageFor(requestError, "The classified snapshot could not be loaded."));
    } finally {
      setLoading(false);
    }
  }

  async function syncFromMeta() {
    syncStartedAt.current = Date.now();
    setSyncProgress({
      in_progress: true,
      step: 1,
      total_steps: 5,
      stage: syncSteps[0],
      detail: "Starting sync and checking safety controls.",
      started_at: new Date(syncStartedAt.current).toISOString(),
      completed_at: null,
      error: null,
    });
    setSyncModalOpen(true);
    setSyncPolling(true);
    setSyncing(true);
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const result = await adsApi.sync(datePreset);
      setSyncPolling(false);
      try {
        setSyncProgress(await adsApi.syncStatus());
      } catch (statusError) {
        setError(messageFor(statusError, "Sync completed, but its final progress could not be loaded."));
        setSyncProgress({
          in_progress: false,
          step: 5,
          total_steps: 5,
          stage: syncSteps[4],
          detail: result.message,
          started_at: new Date(syncStartedAt.current).toISOString(),
          completed_at: new Date().toISOString(),
          error: null,
        });
      }
      try {
        const hasSnapshot = await refreshClassifiedView();
        setNotice(hasSnapshot
          ? `${result.message} ${result.accounts_synced} accounts · ${result.campaigns_saved} campaigns.`
          : `${result.message} No matching snapshot is available yet.`);
      } catch (refreshError) {
        setError(messageFor(refreshError, "Sync completed, but the classified snapshot could not be refreshed."));
      }
    } catch (requestError) {
      const message = messageFor(requestError, "Meta sync could not be completed.");
      setError(message);
      setSyncPolling(false);
      setSyncProgress((current) => ({
        in_progress: false,
        step: current?.step ?? 1,
        total_steps: 5,
        stage: current?.stage ?? syncSteps[0],
        detail: message,
        started_at: current?.started_at ?? new Date(syncStartedAt.current).toISOString(),
        completed_at: new Date().toISOString(),
        error: message,
      }));
      try {
        await refreshClassifiedView();
      } catch (refreshError) {
        setError(`${message} ${messageFor(refreshError, "The stored classified snapshot could not be refreshed.")}`);
      }
    } finally {
      setSyncPolling(false);
      setSyncing(false);
      setLoading(false);
    }
  }

  async function saveCampaign(update: Partial<ClassifiedCampaign>) {
    if (!data?.snapshot || !editingCampaign) return;
    setLoading(true);
    setError("");
    try {
      const updated = await adsApi.updateCampaign(
        data.snapshot.id,
        editingCampaign.campaign_id,
        update,
      );
      setData((current) => current ? {
        ...current,
        campaigns: current.campaigns.map((campaign) =>
          campaign.campaign_id === updated.campaign_id ? updated : campaign),
      } : current);
      setEditingCampaign(null);
    } catch (requestError) {
      setError(messageFor(requestError, "Campaign could not be updated."));
    } finally {
      setLoading(false);
    }
  }

  async function deleteCampaign(campaign: ClassifiedCampaign) {
    if (!data?.snapshot) return;
    if (!window.confirm(`Delete "${campaign.name || campaign.campaign_id}" from this snapshot?`)) return;
    setLoading(true);
    setError("");
    try {
      await adsApi.deleteCampaign(data.snapshot.id, campaign.campaign_id);
      setData((current) => current ? {
        ...current,
        campaigns: current.campaigns.filter((item) => item.campaign_id !== campaign.campaign_id),
        adsets: current.adsets.filter((item) => item.campaign_id !== campaign.campaign_id),
        ads: current.ads.filter((item) => item.campaign_id !== campaign.campaign_id),
        breakdowns: current.breakdowns.filter((item) => item.campaign_id !== campaign.campaign_id),
      } : current);
      setEditingCampaign(null);
      setNotice("Campaign deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "Campaign could not be deleted."));
    } finally {
      setLoading(false);
    }
  }

  async function saveAd(update: Partial<ClassifiedAd>) {
    if (!data?.snapshot || !editingAd) return;
    setLoading(true);
    setError("");
    try {
      const updated = await adsApi.updateAd(data.snapshot.id, editingAd.ad_id, update);
      setData((current) => current ? {
        ...current,
        ads: current.ads.map((ad) => ad.ad_id === updated.ad_id ? updated : ad),
      } : current);
      setEditingAd(null);
    } catch (requestError) {
      setError(messageFor(requestError, "Ad could not be updated."));
    } finally {
      setLoading(false);
    }
  }

  async function deleteAd(ad: ClassifiedAd) {
    if (!data?.snapshot) return;
    if (!window.confirm(`Delete "${ad.name || ad.creative_title || ad.ad_id}" from this snapshot?`)) return;
    setLoading(true);
    setError("");
    try {
      await adsApi.deleteAd(data.snapshot.id, ad.ad_id);
      setData((current) => current ? {
        ...current,
        ads: current.ads.filter((item) => item.ad_id !== ad.ad_id),
      } : current);
      setEditingAd(null);
      setNotice("Ad deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "Ad could not be deleted."));
    } finally {
      setLoading(false);
    }
  }

  const currentMetrics = metricsForCampaigns(data?.campaigns ?? []);
  const baselineMetrics = metricsForCampaigns(baselineData?.campaigns ?? []);
  const visibleAdSets = drillCampaignId
    ? (data?.adsets ?? []).filter((adset) => adset.campaign_id === drillCampaignId)
    : (data?.adsets ?? []);
  const visibleAds = drillCampaignId
    ? (data?.ads ?? []).filter((ad) => ad.campaign_id === drillCampaignId)
    : (data?.ads ?? []);

  return (
    <>
      <PageHeading
        eyebrow="PERFORMANCE WORKSPACE"
        title="Analytics"
        description="Executive Meta Ads performance, creative analysis, and detailed drill-down reporting."
      />

      <Panel title="Top filters" action={<span className="panel-kicker">CONFIRM TO APPLY</span>}>
        <form className="analytics-filter-row" onSubmit={(event) => void confirm(event)}>
          <label className="field">
            <span>Date preset</span>
            <select value={datePreset} onChange={(event) => {
              const nextDate = event.target.value as DatePreset;
              setDatePreset(nextDate);
              applyLocalFilter(accountId, nextDate);
            }}>
              {dateOptions.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Account</span>
            <select value={accountId} onChange={(event) => {
              const nextAccount = event.target.value;
              setAccountId(nextAccount);
              applyLocalFilter(nextAccount, datePreset);
            }}>
              <option value="ALL">All accounts</option>
              {accounts.map((account) => (
                <option key={account.account_id} value={account.account_id}>
                  {account.name || account.account_id}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Snapshot</span>
            <select value={snapshotId} onChange={(event) => setSnapshotId(event.target.value)}>
              <option value="">Choose snapshot</option>
              {visibleSnapshots.map((snapshot) => (
                <option key={snapshot.id} value={snapshot.id}>{snapshotLabel(snapshot)}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Compare / baseline</span>
            <select value={baselineId} onChange={(event) => setBaselineId(event.target.value)}>
              <option value="">No baseline</option>
              {visibleSnapshots
                .filter((snapshot) => String(snapshot.id) !== snapshotId)
                .map((snapshot) => (
                  <option key={snapshot.id} value={snapshot.id}>{snapshotLabel(snapshot)}</option>
                ))}
            </select>
          </label>
          <button className="button button-primary" type="submit" disabled={loading || !snapshotId}>
            {loading ? "Loading…" : "Confirm"}
          </button>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => void syncFromMeta()}
            disabled={loading || syncing || status?.emergency_stop}
          >
            {syncing ? "Syncing…" : "Sync from Meta"}
          </button>
        </form>
        {status?.emergency_stop && (
          <p className="analytics-alert">Sync is blocked while Emergency Stop is active.</p>
        )}
        {notice && <p className="success-message" role="status">{notice}</p>}
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </Panel>

      {!data ? (
        <EmptyState>Choose filters and confirm to load the analytics snapshot.</EmptyState>
      ) : (
        <>
          <section className="analytics-kpis" aria-label="Executive KPIs">
            {[
              ["Spend", formatMoney(currentMetrics.spend), currentMetrics.spend, baselineMetrics.spend, false],
              ["Impressions", formatCount(currentMetrics.impressions), currentMetrics.impressions, baselineMetrics.impressions, true],
              ["Clicks", formatCount(currentMetrics.clicks), currentMetrics.clicks, baselineMetrics.clicks, true],
              ["CTR", `${currentMetrics.ctr.toFixed(2)}%`, currentMetrics.ctr, baselineMetrics.ctr, true],
              ["CPC", formatMoney(currentMetrics.cpc), currentMetrics.cpc, baselineMetrics.cpc, false],
              ["CPM", formatMoney(currentMetrics.cpm), currentMetrics.cpm, baselineMetrics.cpm, false],
              ["Conversions", formatCount(currentMetrics.conversions), currentMetrics.conversions, baselineMetrics.conversions, true],
              ["ROAS", `${currentMetrics.roas.toFixed(2)}×`, currentMetrics.roas, baselineMetrics.roas, true],
            ].map((item) => (
              <article className="analytics-kpi" key={String(item[0])}>
                <div className="analytics-kpi-label">
                  <span>{String(item[0])}</span>
                  {baselineId && (
                    <DeltaBadge
                      delta={Number(item[2]) - Number(item[3])}
                      format={String(item[0])}
                      higherIsBetter={Boolean(item[4])}
                    />
                  )}
                </div>
                <strong>{String(item[1])}</strong>
              </article>
            ))}
          </section>

          <CreativeFormatCard data={data} />

          {drillCampaignId && (
            <div className="drill-banner">
              <span>Drilled down to campaign <strong>{campaignName(data.campaigns, drillCampaignId)}</strong></span>
              <button type="button" className="text-button" onClick={() => setDrillCampaignId(null)}>Clear drill-down</button>
            </div>
          )}

          <Panel title="Performance detail">
            <div className="analytics-tabs" role="tablist" aria-label="Analytics sections">
              {([
                ["campaigns", "Campaigns"],
                ["adsets", "Ad Sets & Audiences"],
                ["ads", "Ads & Creatives"],
                ["breakdowns", "Breakdowns"],
              ] as Array<[Tab, string]>).map(([tab, label]) => (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab}
                  className={activeTab === tab ? "active" : ""}
                  onClick={() => setActiveTab(tab)}
                >
                  {label}
                </button>
              ))}
            </div>

            {activeTab === "campaigns" && (
              <CampaignTable
                campaigns={drillCampaignId
                  ? data.campaigns.filter((campaign) => campaign.campaign_id === drillCampaignId)
                  : data.campaigns}
                loading={loading}
                editing={editingCampaign}
                onEditing={setEditingCampaign}
                onSave={(update) => void saveCampaign(update)}
                onDelete={(campaign) => void deleteCampaign(campaign)}
                onDrill={(campaignId) => {
                  setDrillCampaignId(campaignId);
                  setActiveTab("adsets");
                }}
              />
            )}
            {activeTab === "adsets" && <AdSetTable adsets={visibleAdSets} />}
            {activeTab === "ads" && (
              <AdTable
                ads={visibleAds}
                loading={loading}
                editing={editingAd}
                onEditing={setEditingAd}
                onSave={(update) => void saveAd(update)}
                onDelete={(ad) => void deleteAd(ad)}
              />
            )}
            {activeTab === "breakdowns" && <BreakdownSections breakdowns={data.breakdowns} />}
          </Panel>
        </>
      )}
      {syncModalOpen && syncProgress && (
        <div className="sync-modal-backdrop">
          <section
            className="sync-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="sync-modal-title"
            aria-busy={syncing}
          >
            <header className="sync-modal-header">
              <div>
                <p className="sync-modal-eyebrow">META ADS</p>
                <h2 id="sync-modal-title">Sync progress</h2>
              </div>
              <span className={`sync-status-pill ${syncProgress.error ? "is-error" : syncing ? "is-running" : "is-complete"}`}>
                <span aria-hidden="true" />
                {syncProgress.error ? "Error" : syncing ? "In progress" : "Complete"}
              </span>
            </header>
            <ol className="sync-step-list">
              {syncSteps.map((step, index) => {
                const stepNumber = index + 1;
                const completed = syncProgress.step > stepNumber
                  || (!syncing && !syncProgress.error && stepNumber === 5);
                const current = syncProgress.step === stepNumber && syncing;
                const failed = syncProgress.step === stepNumber && Boolean(syncProgress.error);
                const stateClass = completed
                  ? "is-complete"
                  : current
                    ? "is-current"
                    : failed
                      ? "is-error"
                      : "";
                return (
                  <li className={`sync-step ${stateClass}`} key={step}>
                    <span className="sync-step-indicator" aria-hidden="true">
                      {completed ? "✓" : failed ? "!" : stepNumber}
                    </span>
                    <div className="sync-step-copy">
                      <strong>{step}</strong>
                      {current && <p>{syncProgress.detail}</p>}
                    </div>
                    {current && <span className="sync-step-spinner" aria-label="In progress" />}
                  </li>
                );
              })}
            </ol>
            {syncProgress.error && (
              <p className="sync-modal-error" role="alert">{syncProgress.error}</p>
            )}
            {!syncing && (
              <footer className="sync-modal-footer">
                <button
                  className="button button-primary"
                  type="button"
                  onClick={() => setSyncModalOpen(false)}
                >
                  Close
                </button>
              </footer>
            )}
          </section>
        </div>
      )}
    </>
  );
}

export function CampaignTable({
  campaigns,
  loading,
  editing,
  onEditing,
  onSave,
  onDelete,
  onDrill,
}: {
  campaigns: ClassifiedCampaign[];
  loading: boolean;
  editing: ClassifiedCampaign | null;
  onEditing: (campaign: ClassifiedCampaign | null) => void;
  onSave: (update: Partial<ClassifiedCampaign>) => void;
  onDelete: (campaign: ClassifiedCampaign) => void;
  onDrill: (campaignId: string) => void;
}) {
  if (!campaigns.length) return <EmptyState>No campaigns are available.</EmptyState>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Campaign</th><th>Status</th><th>Objective</th><th>Budget</th><th>Spend</th><th>CTR</th><th>CPC</th><th>CPM</th><th>Conv.</th><th>ROAS</th><th>Actions</th></tr></thead>
        <tbody>
          {campaigns.map((campaign) => (
            <Fragment key={campaign.campaign_id}>
              <tr>
                <td><strong>{campaign.name || campaign.campaign_id}</strong></td>
                <td><span className={`status-tag ${campaign.status?.toLowerCase() === "active" ? "status-live" : ""}`}>{campaign.status || "Unknown"}</span></td>
                <td>{campaign.objective || "—"}</td>
                <td>{formatMoney(campaign.daily_budget ?? campaign.lifetime_budget)}</td>
                <td>{formatMoney(campaign.spend)}</td>
                <td>{percent(campaign.ctr)}</td>
                <td>{formatMoney(campaign.cpc)}</td>
                <td>{formatMoney(campaign.cpm)}</td>
                <td>{formatCount(campaign.conversions)}</td>
                <td>{roas(campaign.roas)}</td>
                <td>
                  <div className="table-actions">
                    <button type="button" className="text-button" onClick={() => onDrill(campaign.campaign_id)}>Drill Down</button>
                    <button type="button" className="text-button" disabled={loading} onClick={() => onEditing(editing?.campaign_id === campaign.campaign_id ? null : campaign)}>Edit</button>
                    <button type="button" className="text-button" disabled={loading} onClick={() => onEditing({ ...campaign, user_note: campaign.user_note ?? "" })}>Note</button>
                    <button type="button" className="text-button text-danger" disabled={loading} onClick={() => onDelete(campaign)}>Delete</button>
                  </div>
                </td>
              </tr>
              {editing?.campaign_id === campaign.campaign_id && (
                <CampaignEditor campaign={editing} loading={loading} onSave={onSave} onCancel={() => onEditing(null)} />
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CampaignEditor({
  campaign,
  loading,
  onSave,
  onCancel,
}: {
  campaign: ClassifiedCampaign;
  loading: boolean;
  onSave: (update: Partial<ClassifiedCampaign>) => void;
  onCancel: () => void;
}) {
  const [values, setValues] = useState({
    name: campaign.name ?? "",
    status: campaign.status ?? "",
    objective: campaign.objective ?? "",
    daily_budget: String(campaign.daily_budget ?? ""),
    lifetime_budget: String(campaign.lifetime_budget ?? ""),
    user_note: campaign.user_note ?? "",
  });
  return (
    <tr className="editor-row"><td colSpan={11}>
      <div className="inline-editor campaign-editor">
        <label className="field"><span>Name</span><input value={values.name} onChange={(event) => setValues({ ...values, name: event.target.value })} /></label>
        <label className="field"><span>Status</span><input value={values.status} onChange={(event) => setValues({ ...values, status: event.target.value })} /></label>
        <label className="field"><span>Objective</span><input value={values.objective} onChange={(event) => setValues({ ...values, objective: event.target.value })} /></label>
        <label className="field"><span>Daily budget</span><input type="number" value={values.daily_budget} onChange={(event) => setValues({ ...values, daily_budget: event.target.value })} /></label>
        <label className="field"><span>Lifetime budget</span><input type="number" value={values.lifetime_budget} onChange={(event) => setValues({ ...values, lifetime_budget: event.target.value })} /></label>
        <label className="field"><span>Note</span><textarea rows={2} value={values.user_note} onChange={(event) => setValues({ ...values, user_note: event.target.value })} /></label>
        <div className="editor-actions">
          <button type="button" className="button button-primary" disabled={loading} onClick={() => onSave({
            name: values.name,
            status: values.status,
            objective: values.objective,
            daily_budget: values.daily_budget === "" ? undefined : Number(values.daily_budget),
            lifetime_budget: values.lifetime_budget === "" ? undefined : Number(values.lifetime_budget),
            user_note: values.user_note,
          })}>Save</button>
          <button type="button" className="button button-secondary" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </td></tr>
  );
}

export function AdSetTable({ adsets }: { adsets: import("../types").ClassifiedAdSet[] }) {
  if (!adsets.length) return <EmptyState>No ad sets are available for this view.</EmptyState>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Ad set</th><th>Optimization</th><th>Daily budget</th><th>Audience</th><th>Spend</th><th>CTR</th><th>CPC</th><th>CPM</th><th>Conv.</th><th>ROAS</th></tr></thead>
        <tbody>
          {adsets.map((adset) => (
            <tr key={adset.adset_id}>
              <td><strong>{adset.name || adset.adset_id}</strong><small className="table-subtext">{adset.status || "Unknown"}</small></td>
              <td>{adset.optimization_goal || "—"}</td>
              <td>{formatMoney(adset.daily_budget)}</td>
              <td>
                <div className="audience-summary">
                  <span>{ageRange(adset.age_min, adset.age_max)}</span>
                  <span>{listValue(adset.genders)}</span>
                  <span>{listValue(adset.countries)}</span>
                  <span>{listValue(adset.platforms)}</span>
                  {adset.targeting_summary && <small>{adset.targeting_summary}</small>}
                </div>
              </td>
              <td>{formatMoney(adset.spend)}</td>
              <td>{percent(adset.ctr)}</td>
              <td>{formatMoney(adset.cpc)}</td>
              <td>{formatMoney(adset.cpm)}</td>
              <td>{formatCount(adset.conversions)}</td>
              <td>{roas(adset.roas)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AdTable({
  ads,
  loading,
  editing,
  onEditing,
  onSave,
  onDelete,
}: {
  ads: ClassifiedAd[];
  loading: boolean;
  editing: ClassifiedAd | null;
  onEditing: (ad: ClassifiedAd | null) => void;
  onSave: (update: Partial<ClassifiedAd>) => void;
  onDelete: (ad: ClassifiedAd) => void;
}) {
  if (!ads.length) return <EmptyState>No ads or creatives are available.</EmptyState>;
  return (
    <div className="creative-grid">
      {ads.map((ad) => (
        <article className="creative-card" key={ad.ad_id}>
          <div className="creative-card-head">
            <span className={`creative-badge ${ad.creative_type?.toLowerCase() || "other"}`}>
              {ad.creative_type || "OTHER"}
            </span>
            <span className={`status-tag ${ad.status?.toLowerCase() === "active" ? "status-live" : ""}`}>
              {ad.status || "Unknown"}
            </span>
          </div>
          <div className="creative-preview">
            {ad.thumbnail_url || ad.image_url
              ? (
                <div
                  className="creative-preview-image"
                  role="img"
                  aria-label={ad.creative_title || ad.name || "Creative preview"}
                  style={{ backgroundImage: `url("${ad.thumbnail_url || ad.image_url}")` }}
                />
              )
              : <span className="creative-placeholder">No preview</span>}
          </div>
          <div className="creative-copy">
            <strong>{ad.creative_title || ad.name || ad.ad_id}</strong>
            {ad.creative_body && <p>{ad.creative_body}</p>}
            {ad.call_to_action && <span className="cta-tag">{ad.call_to_action}</span>}
          </div>
          <div className="creative-metrics">
            <span><small>CTR</small><strong>{percent(ad.ctr)}</strong></span>
            <span><small>CPC</small><strong>{formatMoney(ad.cpc)}</strong></span>
            <span><small>CPM</small><strong>{formatMoney(ad.cpm)}</strong></span>
            <span><small>ROAS</small><strong>{roas(ad.roas)}</strong></span>
          </div>
          {ad.creative_type === "VIDEO" && (
            <div className="retention-strip">
              <span>P25 <strong>{percent(ad.video_p25)}</strong></span>
              <span>P50 <strong>{percent(ad.video_p50)}</strong></span>
              <span>P75 <strong>{percent(ad.video_p75)}</strong></span>
            </div>
          )}
          {ad.user_note && <p className="creative-note">{ad.user_note}</p>}
          <div className="table-actions creative-actions">
            <button type="button" className="text-button" disabled={loading} onClick={() => onEditing(editing?.ad_id === ad.ad_id ? null : ad)}>Edit</button>
            <button type="button" className="text-button" disabled={loading} onClick={() => onEditing({ ...ad, user_note: ad.user_note ?? "" })}>Note</button>
            <button type="button" className="text-button text-danger" disabled={loading} onClick={() => onDelete(ad)}>Delete</button>
          </div>
          {editing?.ad_id === ad.ad_id && (
            <AdEditor ad={editing} loading={loading} onSave={onSave} onCancel={() => onEditing(null)} />
          )}
        </article>
      ))}
    </div>
  );
}

function AdEditor({
  ad,
  loading,
  onSave,
  onCancel,
}: {
  ad: ClassifiedAd;
  loading: boolean;
  onSave: (update: Partial<ClassifiedAd>) => void;
  onCancel: () => void;
}) {
  const [values, setValues] = useState({
    name: ad.name ?? "",
    status: ad.status ?? "",
    creative_title: ad.creative_title ?? "",
    creative_body: ad.creative_body ?? "",
    call_to_action: ad.call_to_action ?? "",
    user_note: ad.user_note ?? "",
  });
  return (
    <div className="ad-editor">
      <label className="field"><span>Name</span><input value={values.name} onChange={(event) => setValues({ ...values, name: event.target.value })} /></label>
      <label className="field"><span>Status</span><input value={values.status} onChange={(event) => setValues({ ...values, status: event.target.value })} /></label>
      <label className="field"><span>Title</span><input value={values.creative_title} onChange={(event) => setValues({ ...values, creative_title: event.target.value })} /></label>
      <label className="field"><span>Call to action</span><input value={values.call_to_action} onChange={(event) => setValues({ ...values, call_to_action: event.target.value })} /></label>
      <label className="field"><span>Body</span><textarea rows={3} value={values.creative_body} onChange={(event) => setValues({ ...values, creative_body: event.target.value })} /></label>
      <label className="field"><span>Note</span><textarea rows={3} value={values.user_note} onChange={(event) => setValues({ ...values, user_note: event.target.value })} /></label>
      <div className="editor-actions">
        <button type="button" className="button button-primary" disabled={loading} onClick={() => onSave(values)}>Save</button>
        <button type="button" className="button button-secondary" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

function CreativeFormatCard({ data }: { data: ClassifiedResponse }) {
  const types = ["IMAGE", "VIDEO", "CAROUSEL"] as const;
  return (
    <Panel title="Creative Format Performance" action={<span className="panel-kicker">IMAGE · VIDEO · CAROUSEL</span>}>
      <div className="creative-format-grid">
        {types.map((type) => {
          const summary = data.creative_summary.find((item) => item.creative_type === type);
          const count = data.ads.filter((ad) => ad.creative_type === type).length;
          return (
            <article className="creative-format-card" key={type}>
              <div className="creative-format-head">
                <span className={`creative-badge ${type.toLowerCase()}`}>{type}</span>
                <strong>{count} ads</strong>
              </div>
              <dl>
                <div><dt>Spend</dt><dd>{formatMoney(summary?.spend)}</dd></div>
                <div><dt>CTR</dt><dd>{percent(summary?.avg_ctr)}</dd></div>
                <div><dt>CPC</dt><dd>{formatMoney(summary?.avg_cpc)}</dd></div>
                <div><dt>CPM</dt><dd>{formatMoney(summary?.avg_cpm)}</dd></div>
                <div><dt>Conversions</dt><dd>{formatCount(summary?.conversions)}</dd></div>
                <div><dt>ROAS</dt><dd>{roas(summary?.roas)}</dd></div>
              </dl>
            </article>
          );
        })}
      </div>
    </Panel>
  );
}

export function BreakdownSections({ breakdowns }: { breakdowns: import("../types").Breakdown[] }) {
  const demographics = breakdowns.filter((row) => row.breakdown_type === "age_gender");
  const placements = breakdowns.filter((row) => row.breakdown_type === "platform_device");
  return (
    <div className="breakdown-grid">
      <BreakdownSection title="Demographics" subtitle="Age & gender" rows={demographics} />
      <BreakdownSection title="Placements & Devices" subtitle="Platform & device" rows={placements} />
    </div>
  );
}

function BreakdownSection({
  title,
  subtitle,
  rows,
}: {
  title: string;
  subtitle: string;
  rows: import("../types").Breakdown[];
}) {
  return (
    <section className="breakdown-section">
      <div className="breakdown-heading"><h3>{title}</h3><span>{subtitle}</span></div>
      {rows.length ? (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Segment</th><th>Spend</th><th>Impr.</th><th>Clicks</th><th>CTR</th><th>ROAS</th></tr></thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={`${row.breakdown_type}-${row.dimension_1}-${row.dimension_2}-${index}`}>
                  <td><strong>{[row.dimension_1, row.dimension_2].filter(Boolean).join(" · ") || "Other"}</strong></td>
                  <td>{formatMoney(row.spend)}</td>
                  <td>{formatCount(row.impressions)}</td>
                  <td>{formatCount(row.clicks)}</td>
                  <td>{percent(row.ctr)}</td>
                  <td>{roas(row.roas)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <EmptyState>No breakdown data available.</EmptyState>}
    </section>
  );
}

function DeltaBadge({
  delta,
  format,
  higherIsBetter,
}: {
  delta: number;
  format: string;
  higherIsBetter: boolean;
}) {
  if (!Number.isFinite(delta) || delta === 0) {
    return <span className="delta-badge neutral">No change</span>;
  }
  const improved = higherIsBetter ? delta > 0 : delta < 0;
  const prefix = delta > 0 ? "+" : "−";
  const display = format === "Spend" || format === "CPC" || format === "CPM"
    ? formatMoney(Math.abs(delta))
    : format === "CTR"
      ? `${Math.abs(delta).toFixed(2)} pp`
      : format === "ROAS"
        ? `${Math.abs(delta).toFixed(2)}×`
        : formatCount(Math.abs(delta));
  return (
    <span className={`delta-badge ${improved ? "positive" : "negative"}`}>
      {prefix}{display}
    </span>
  );
}

function metricsForCampaigns(campaigns: ClassifiedCampaign[]): Metrics {
  const spend = campaigns.reduce((sum, campaign) => sum + Number(campaign.spend ?? 0), 0);
  const impressions = campaigns.reduce((sum, campaign) => sum + Number(campaign.impressions ?? 0), 0);
  const clicks = campaigns.reduce((sum, campaign) => sum + Number(campaign.clicks ?? 0), 0);
  const conversions = campaigns.reduce((sum, campaign) => sum + Number(campaign.conversions ?? 0), 0);
  const roas = spend
    ? campaigns.reduce((sum, campaign) => sum + Number(campaign.spend ?? 0) * Number(campaign.roas ?? 0), 0) / spend
    : 0;
  return {
    spend,
    impressions,
    clicks,
    ctr: impressions ? (clicks / impressions) * 100 : 0,
    cpc: clicks ? spend / clicks : 0,
    cpm: impressions ? (spend / impressions) * 1000 : 0,
    conversions,
    roas,
  };
}

function snapshotLabel(snapshot: Snapshot) {
  const date = new Date(snapshot.synced_at).toLocaleString("en", {
    dateStyle: "medium",
    timeStyle: "short",
  });
  return `#${snapshot.id} · ${date}`;
}

function campaignName(campaigns: ClassifiedCampaign[], campaignId: string) {
  return campaigns.find((campaign) => campaign.campaign_id === campaignId)?.name || campaignId;
}

function formatCount(value: unknown) {
  const number = Number(value ?? 0);
  return Number.isFinite(number) ? Math.round(number).toLocaleString("en") : "0";
}

function percent(value: unknown) {
  const number = Number(value ?? 0);
  return `${number.toFixed(2)}%`;
}

function roas(value: unknown) {
  return `${Number(value ?? 0).toFixed(2)}×`;
}

function ageRange(ageMin: number | undefined, ageMax: number | undefined) {
  if (ageMin == null && ageMax == null) return "Age: —";
  return `Age ${ageMin ?? "?"}–${ageMax ?? "?"}`;
}

function listValue(values: string[] | undefined) {
  if (!values?.length) return "—";
  return values.join(", ");
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
