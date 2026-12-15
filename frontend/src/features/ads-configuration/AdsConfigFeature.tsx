"use client";

import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { adsConfigurationApi } from "./api";
import type {
  AIConnection,
  AIConnectionDraft,
  AIConnectionStatus,
  AIProviderName,
  AccountType,
  ConnectionDraft,
  ConnectionStatus,
  EventSeverity,
  MetaConnection,
  MetaConnectionHistory,
  MetaEvent,
  VaultCategory,
  VaultDraft,
  VaultHistoryItem,
  VaultItem,
} from "./types";

const EMPTY_DRAFT: ConnectionDraft = {
  token_name: "",
  business_name: "",
  account_id: "",
  account_type: "PRODUCTION",
  app_id: "",
  api_version: "v21.0",
  page_id: "",
  access_token: "",
  app_secret: "",
  rate_limit_per_hour: 30,
  enabled: true,
  change_reason: "",
};

const EMPTY_AI_DRAFT: AIConnectionDraft = {
  provider_name: "GEMINI",
  token_name: "",
  model_name: "",
  base_url: "",
  api_key: "",
  is_default: false,
  enabled: true,
  change_reason: "",
};

const EMPTY_VAULT_DRAFT: VaultDraft = {
  config_key: "",
  category: "AI",
  value: "",
  is_secret: true,
  note: "",
  change_reason: "",
};

type ActiveTab = "meta" | "ai" | "vault";
type HistoryTarget = { kind: "meta" | "ai"; id: number; name: string };
type RevealedMetaSecrets = { access_token: string; app_secret: string };

export function AdsConfigFeature() {
  const [connections, setConnections] = useState<MetaConnection[]>([]);
  const [aiConnections, setAIConnections] = useState<AIConnection[]>([]);
  const [events, setEvents] = useState<MetaEvent[]>([]);
  const [vaultItems, setVaultItems] = useState<VaultItem[]>([]);
  const [draft, setDraft] = useState<ConnectionDraft>(EMPTY_DRAFT);
  const [aiDraft, setAIDraft] = useState<AIConnectionDraft>(EMPTY_AI_DRAFT);
  const [vaultDraft, setVaultDraft] = useState<VaultDraft>(EMPTY_VAULT_DRAFT);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editingAIId, setEditingAIId] = useState<number | null>(null);
  const [filterAccount, setFilterAccount] = useState("");
  const [filterSeverity, setFilterSeverity] = useState<EventSeverity | "">("");
  const [activeTab, setActiveTab] = useState<ActiveTab>("meta");
  const [revealedMeta, setRevealedMeta] = useState<Record<number, RevealedMetaSecrets>>({});
  const [revealedAI, setRevealedAI] = useState<Record<number, string>>({});
  const [revealedVaultValues, setRevealedVaultValues] = useState<Record<string, string>>({});
  const [historyTarget, setHistoryTarget] = useState<HistoryTarget | null>(null);
  const [metaHistory, setMetaHistory] = useState<MetaConnectionHistory[]>([]);
  const [aiHistory, setAIHistory] = useState<Awaited<ReturnType<typeof adsConfigurationApi.historyAI>>["history"]>([]);
  const [vaultHistoryKey, setVaultHistoryKey] = useState<string | null>(null);
  const [vaultHistoryItems, setVaultHistoryItems] = useState<VaultHistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [vaultLoading, setVaultLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busyMetaId, setBusyMetaId] = useState<number | null>(null);
  const [busyAIId, setBusyAIId] = useState<number | null>(null);
  const [busyVaultKey, setBusyVaultKey] = useState<string | null>(null);
  const [importingMeta, setImportingMeta] = useState(false);
  const [importingAI, setImportingAI] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([
      adsConfigurationApi.connections(),
      adsConfigurationApi.aiConnections(),
      adsConfigurationApi.events("", ""),
      adsConfigurationApi.vaultItems(),
    ])
      .then(([connectionResult, aiResult, eventResult, vaultResult]) => {
        if (!active) return;
        setConnections(connectionResult.connections);
        setAIConnections(aiResult.connections);
        setEvents(eventResult.events);
        setVaultItems(vaultResult.items);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Ads configuration could not be loaded."));
      })
      .finally(() => {
        if (active) {
          setLoading(false);
          setVaultLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!Object.keys(revealedMeta).length && !Object.keys(revealedAI).length) return;
    const timeout = window.setTimeout(() => {
      setRevealedMeta({});
      setRevealedAI({});
    }, 30_000);
    return () => window.clearTimeout(timeout);
  }, [revealedMeta, revealedAI]);

  function setField<Key extends keyof ConnectionDraft>(key: Key, value: ConnectionDraft[Key]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  function setAIField<Key extends keyof AIConnectionDraft>(key: Key, value: AIConnectionDraft[Key]) {
    setAIDraft((current) => ({ ...current, [key]: value }));
  }

  function setVaultField<Key extends keyof VaultDraft>(key: Key, value: VaultDraft[Key]) {
    setVaultDraft((current) => ({ ...current, [key]: value }));
  }

  function beginEdit(connection: MetaConnection) {
    setEditingId(connection.id);
    setDraft({
      token_name: connection.token_name,
      business_name: connection.business_name,
      account_id: connection.account_id,
      account_type: connection.account_type,
      app_id: connection.app_id,
      api_version: connection.api_version,
      page_id: connection.page_id,
      access_token: "",
      app_secret: "",
      rate_limit_per_hour: connection.rate_limit_per_hour,
      enabled: connection.enabled,
      change_reason: "",
    });
    setError("");
    setNotice("");
  }

  function cancelEdit() {
    setEditingId(null);
    setDraft(EMPTY_DRAFT);
  }

  function beginAIEdit(connection: AIConnection) {
    setEditingAIId(connection.id);
    setAIDraft({
      provider_name: connection.provider_name,
      token_name: connection.token_name,
      model_name: connection.model_name,
      base_url: connection.base_url ?? "",
      api_key: "",
      is_default: connection.is_default,
      enabled: connection.enabled,
      change_reason: "",
    });
    setError("");
    setNotice("");
  }

  function cancelAIEdit() {
    setEditingAIId(null);
    setAIDraft(EMPTY_AI_DRAFT);
  }

  async function saveConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const { access_token, app_secret, change_reason, ...details } = draft;
      if (editingId === null) {
        if (!access_token) {
          setError("Enter an access token to create a connection.");
          return;
        }
        await adsConfigurationApi.create({
          ...details,
          access_token,
          ...(app_secret ? { app_secret } : {}),
        });
      } else {
        await adsConfigurationApi.update(editingId, {
          ...details,
          ...(access_token ? { access_token } : {}),
          ...(app_secret ? { app_secret } : {}),
          ...(change_reason.trim() ? { change_reason: change_reason.trim() } : {}),
        });
      }
      await refreshConnections();
      cancelEdit();
      setNotice(editingId === null ? "Meta connection created." : "Meta connection changes saved.");
    } catch (requestError) {
      setError(messageFor(requestError, "The Meta connection could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  async function saveAIConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const { api_key, change_reason, ...details } = aiDraft;
      const normalizedDetails = { ...details, base_url: details.base_url.trim() };
      if (editingAIId === null) {
        if (!api_key) {
          setError("Enter an API key to create an AI connection.");
          return;
        }
        await adsConfigurationApi.createAI({ ...normalizedDetails, api_key });
      } else {
        await adsConfigurationApi.updateAI(editingAIId, {
          ...normalizedDetails,
          ...(api_key ? { api_key } : {}),
          ...(change_reason.trim() ? { change_reason: change_reason.trim() } : {}),
        });
      }
      await refreshAIConnections();
      cancelAIEdit();
      setNotice(editingAIId === null ? "AI connection created." : "AI connection changes saved.");
    } catch (requestError) {
      setError(messageFor(requestError, "The AI connection could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  async function saveVaultItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const configKey = vaultDraft.config_key.trim();
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const saved = await adsConfigurationApi.saveVaultItem({
        ...vaultDraft,
        config_key: configKey,
        note: vaultDraft.note.trim(),
        change_reason: vaultDraft.change_reason.trim(),
      });
      setVaultItems((current) => [
        ...current.filter((item) => item.config_key !== saved.config_key),
        saved,
      ].sort((left, right) => left.config_key.localeCompare(right.config_key)));
      setRevealedVaultValues((current) => {
        const next = { ...current };
        delete next[saved.config_key];
        return next;
      });
      setVaultDraft(EMPTY_VAULT_DRAFT);
      setNotice(`${saved.config_key} saved to the configuration vault.`);
    } catch (requestError) {
      setError(messageFor(requestError, "The configuration item could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  async function refreshConnections() {
    const result = await adsConfigurationApi.connections();
    setConnections(result.connections);
  }

  async function refreshAIConnections() {
    const result = await adsConfigurationApi.aiConnections();
    setAIConnections(result.connections);
  }

  async function importMetaConnections() {
    setImportingMeta(true);
    setError("");
    setNotice("");
    try {
      const result = await adsConfigurationApi.importConnections();
      setConnections(result.connections);
      setNotice("Meta connections imported from the server environment.");
    } catch (requestError) {
      setError(messageFor(requestError, "Meta connections could not be imported."));
    } finally {
      setImportingMeta(false);
    }
  }

  async function importAIConnections() {
    setImportingAI(true);
    setError("");
    setNotice("");
    try {
      const result = await adsConfigurationApi.importAIConnections();
      setAIConnections(result.connections);
      setNotice("AI connections imported from the server environment.");
    } catch (requestError) {
      setError(messageFor(requestError, "AI connections could not be imported."));
    } finally {
      setImportingAI(false);
    }
  }

  async function applyEventFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const result = await adsConfigurationApi.events(filterAccount.trim(), filterSeverity);
      setEvents(result.events);
    } catch (requestError) {
      setError(messageFor(requestError, "The events log could not be filtered."));
    }
  }

  async function reloadEvents() {
    const result = await adsConfigurationApi.events(filterAccount.trim(), filterSeverity);
    setEvents(result.events);
  }

  async function verifyConnection(id: number) {
    setBusyMetaId(id);
    setError("");
    setNotice("");
    try {
      const result = await adsConfigurationApi.verify(id);
      setConnections((current) => current.map((item) => item.id === id ? result.connection : item));
      setNotice(`Meta verification completed for ${result.connection.business_name}.`);
    } catch (requestError) {
      const requestMessage = messageFor(requestError, "Meta connection verification failed.");
      setError(requestMessage);
      try {
        await Promise.all([refreshConnections(), reloadEvents()]);
      } catch (refreshError) {
        setError(`${requestMessage} Status refresh failed: ${messageFor(refreshError, "the latest status could not be loaded.")}`);
      }
      setBusyMetaId(null);
      return;
    }
    try {
      await reloadEvents();
    } catch (requestError) {
      setError(`Verification succeeded, but the events log could not be refreshed: ${messageFor(requestError, "request failed.")}`);
    } finally {
      setBusyMetaId(null);
    }
  }

  async function deleteConnection(connection: MetaConnection) {
    if (!window.confirm(`Delete the connection "${connection.token_name}"?`)) return;
    setBusyMetaId(connection.id);
    setError("");
    setNotice("");
    try {
      await adsConfigurationApi.remove(connection.id);
      setConnections((current) => current.filter((item) => item.id !== connection.id));
      if (editingId === connection.id) cancelEdit();
      setNotice("Meta connection deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "Meta connection could not be deleted."));
    } finally {
      setBusyMetaId(null);
    }
  }

  async function deleteAIConnection(connection: AIConnection) {
    if (!window.confirm(`Delete the AI connection "${connection.token_name}"?`)) return;
    setBusyAIId(connection.id);
    setError("");
    setNotice("");
    try {
      await adsConfigurationApi.removeAI(connection.id);
      setAIConnections((current) => current.filter((item) => item.id !== connection.id));
      if (editingAIId === connection.id) cancelAIEdit();
      setNotice("AI connection deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "AI connection could not be deleted."));
    } finally {
      setBusyAIId(null);
    }
  }

  async function toggleMetaReveal(connection: MetaConnection) {
    if (revealedMeta[connection.id]) {
      setRevealedMeta((current) => {
        const next = { ...current };
        delete next[connection.id];
        return next;
      });
      return;
    }
    setBusyMetaId(connection.id);
    setError("");
    try {
      const secrets = await adsConfigurationApi.revealToken(connection.id);
      setRevealedMeta((current) => ({
        ...current,
        [connection.id]: { access_token: secrets.access_token, app_secret: secrets.app_secret },
      }));
    } catch (requestError) {
      setError(messageFor(requestError, "The Meta credentials could not be revealed."));
    } finally {
      setBusyMetaId(null);
    }
  }

  async function toggleAIReveal(connection: AIConnection) {
    if (revealedAI[connection.id]) {
      setRevealedAI((current) => {
        const next = { ...current };
        delete next[connection.id];
        return next;
      });
      return;
    }
    setBusyAIId(connection.id);
    setError("");
    try {
      const secrets = await adsConfigurationApi.revealAI(connection.id);
      setRevealedAI((current) => ({ ...current, [connection.id]: secrets.api_key }));
    } catch (requestError) {
      setError(messageFor(requestError, "The AI API key could not be revealed."));
    } finally {
      setBusyAIId(null);
    }
  }

  async function toggleVaultValue(item: VaultItem) {
    if (revealedVaultValues[item.config_key]) {
      setRevealedVaultValues((current) => {
        const next = { ...current };
        delete next[item.config_key];
        return next;
      });
      return;
    }
    setBusyVaultKey(item.config_key);
    setError("");
    try {
      const result = await adsConfigurationApi.revealVaultItem(item.config_key);
      setRevealedVaultValues((current) => ({
        ...current,
        [item.config_key]: result.value,
      }));
    } catch (requestError) {
      setError(messageFor(requestError, "The configuration value could not be revealed."));
    } finally {
      setBusyVaultKey(null);
    }
  }

  async function copyRevealedValue(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice("Revealed value copied to the clipboard.");
    } catch {
      setError("The value could not be copied to the clipboard.");
    }
  }

  async function openHistory(target: HistoryTarget) {
    setHistoryTarget(target);
    setHistoryLoading(true);
    setMetaHistory([]);
    setAIHistory([]);
    setError("");
    try {
      if (target.kind === "meta") {
        const result = await adsConfigurationApi.history(target.id);
        setMetaHistory(result.history);
      } else {
        const result = await adsConfigurationApi.historyAI(target.id);
        setAIHistory(result.history);
      }
    } catch (requestError) {
      setHistoryTarget(null);
      setError(messageFor(requestError, "Connection history could not be loaded."));
    } finally {
      setHistoryLoading(false);
    }
  }

  async function toggleVaultHistory(configKey: string) {
    if (vaultHistoryKey === configKey) {
      setVaultHistoryKey(null);
      setVaultHistoryItems([]);
      return;
    }
    setVaultHistoryKey(configKey);
    setVaultHistoryItems([]);
    setError("");
    try {
      const result = await adsConfigurationApi.vaultHistory(configKey);
      setVaultHistoryItems(result.history);
    } catch (requestError) {
      setVaultHistoryKey(null);
      setError(messageFor(requestError, "Configuration history could not be loaded."));
    }
  }

  function selectTab(tab: ActiveTab) {
    setRevealedMeta({});
    setRevealedAI({});
    setActiveTab(tab);
  }

  return (
    <>
      <PageHeading
        eyebrow="META ACCOUNT CONTROL"
        title="Ads Configuration"
        description="Manage Meta and AI credentials, review connection history, and maintain general app configuration."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}

      <div className="ads-config-tabs" role="tablist" aria-label="Ads configuration sections">
        <button id="meta-tab" className={`ads-config-tab ${activeTab === "meta" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "meta"} aria-controls="meta-panel" onClick={() => selectTab("meta")}>
          Meta Connections &amp; Events
        </button>
        <button id="ai-tab" className={`ads-config-tab ${activeTab === "ai" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "ai"} aria-controls="ai-panel" onClick={() => selectTab("ai")}>
          AI Connections
        </button>
        <button id="vault-tab" className={`ads-config-tab ${activeTab === "vault" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "vault"} aria-controls="vault-panel" onClick={() => selectTab("vault")}>
          App Config Vault
        </button>
      </div>

      {activeTab === "meta" ? (
        <div id="meta-panel" role="tabpanel" aria-labelledby="meta-tab">
          <Panel title={editingId === null ? "Add Meta Connection" : "Edit Meta Connection"} action={<span className="panel-kicker">CREDENTIALS ARE WRITE-ONLY</span>}>
            <p className="panel-copy">Credential fields stay blank when editing. Supplied credentials are encrypted before storage.</p>
            <form className="ads-config-form" onSubmit={(event) => void saveConnection(event)}>
              <label className="field"><span>Token name</span><input required maxLength={255} value={draft.token_name} onChange={(event) => setField("token_name", event.target.value)} /></label>
              <label className="field"><span>Business name</span><input required maxLength={255} value={draft.business_name} onChange={(event) => setField("business_name", event.target.value)} /></label>
              <label className="field"><span>Ad account ID</span><input required maxLength={128} value={draft.account_id} onChange={(event) => setField("account_id", event.target.value)} /></label>
              <label className="field"><span>Account type</span><select value={draft.account_type} onChange={(event) => setField("account_type", event.target.value as AccountType)}><option value="PRODUCTION">Production</option><option value="SANDBOX">Sandbox</option></select></label>
              <label className="field"><span>App ID</span><input maxLength={128} value={draft.app_id} onChange={(event) => setField("app_id", event.target.value)} /></label>
              <label className="field"><span>API version</span><input required maxLength={16} placeholder="v21.0" value={draft.api_version} onChange={(event) => setField("api_version", event.target.value)} /></label>
              <label className="field"><span>Page ID</span><input maxLength={128} value={draft.page_id} onChange={(event) => setField("page_id", event.target.value)} /></label>
              <label className="field"><span>Access token{editingId !== null && " (optional replacement)"}</span><input type="password" autoComplete="new-password" required={editingId === null} maxLength={8192} value={draft.access_token} onChange={(event) => setField("access_token", event.target.value)} /></label>
              <label className="field"><span>App secret{editingId !== null && " (optional replacement)"}</span><input type="password" autoComplete="new-password" maxLength={8192} value={draft.app_secret} onChange={(event) => setField("app_secret", event.target.value)} /></label>
              <label className="field"><span>Rate limit per hour</span><input type="number" min={1} max={10000} value={draft.rate_limit_per_hour} onChange={(event) => setField("rate_limit_per_hour", Number(event.target.value) || 1)} /></label>
              <label className="toggle-control ads-config-enabled"><span>{draft.enabled ? "Enabled" : "Disabled"}</span><input type="checkbox" checked={draft.enabled} onChange={(event) => setField("enabled", event.target.checked)} /></label>
              {editingId !== null && <label className="field"><span>Change reason</span><input maxLength={4000} value={draft.change_reason} onChange={(event) => setField("change_reason", event.target.value)} /></label>}
              <div className="ads-config-form-actions">
                {editingId !== null && <button className="button button-secondary" type="button" onClick={cancelEdit}>Cancel</button>}
                <button className="button button-primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Confirm & Save"}</button>
              </div>
            </form>
          </Panel>

          <Panel title="Meta Connections" action={
            <button className="button button-secondary" type="button" disabled={importingMeta} onClick={() => void importMetaConnections()}>
              {importingMeta ? "Importing…" : "Import from .env"}
            </button>
          }>
            {loading ? <EmptyState>Loading Meta connections…</EmptyState> : connections.length ? (
              <div className="ads-connection-list">
                {connections.map((connection) => {
                  const revealed = revealedMeta[connection.id];
                  return (
                    <article className="ads-connection-card" key={connection.id}>
                      <div className="ads-connection-heading">
                        <div>
                          <h3>{connection.token_name}</h3>
                          <span>{connection.business_name} · {connection.account_id}</span>
                        </div>
                        <div className="ads-badge-row">
                          <span className={`status-tag ${connection.account_type === "SANDBOX" ? "status-paused" : "status-live"}`}>{connection.account_type}</span>
                          <span className={`status-tag ${statusClass(connection.status)}`}>{connection.status.replaceAll("_", " ")}</span>
                        </div>
                      </div>
                      <div className="ads-connection-meta">
                        <span>API {connection.api_version}</span>
                        <span className="ads-token-mark" aria-label={revealed ? "Revealed Meta access token" : "Masked Meta access token"}>{revealed?.access_token || `••••${connection.token_last4}`}</span>
                        <span>{connection.enabled ? "Enabled" : "Disabled"}</span>
                        <span>Last verified: {formatTime(connection.last_verified_at)}</span>
                        <span>Rate: {connection.rate_limit_per_hour}/hour</span>
                      </div>
                      {connection.has_app_secret && (
                        <div className="ads-connection-meta">
                          <span>App secret</span>
                          <code className="ads-token-mark">{revealed?.app_secret || "••••••••"}</code>
                        </div>
                      )}
                      <div className="ads-permissions">
                        {connection.permissions_json.length ? connection.permissions_json.map((permission) => (
                          <span className={`ads-permission ${permission.status.toUpperCase() === "GRANTED" ? "granted" : ""}`} key={permission.permission}>{permission.permission}</span>
                        )) : <span className="muted">No permissions verified yet</span>}
                      </div>
                      <div className="action-row ads-connection-actions">
                        <button className="button button-primary" type="button" disabled={busyMetaId === connection.id || !connection.enabled} onClick={() => void verifyConnection(connection.id)}>{busyMetaId === connection.id ? "Working…" : "Verify"}</button>
                        <button className="text-button" type="button" disabled={busyMetaId === connection.id} aria-pressed={Boolean(revealed)} onClick={() => void toggleMetaReveal(connection)}>
                          {busyMetaId === connection.id ? "Loading…" : revealed ? "Mask" : "Show"}
                        </button>
                        {revealed?.access_token && <button className="text-button" type="button" onClick={() => void copyRevealedValue(revealed.access_token)}>Copy token</button>}
                        {revealed?.app_secret && <button className="text-button" type="button" onClick={() => void copyRevealedValue(revealed.app_secret)}>Copy app secret</button>}
                        <button className="text-button" type="button" onClick={() => void openHistory({ kind: "meta", id: connection.id, name: connection.token_name })}>History</button>
                        <button className="text-button" type="button" onClick={() => beginEdit(connection)}>Edit</button>
                        <button className="text-button text-danger" type="button" disabled={busyMetaId === connection.id} onClick={() => void deleteConnection(connection)}>Delete</button>
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : <EmptyState>No Meta connections are configured. Add one above or import from the server environment.</EmptyState>}
          </Panel>

          <Panel title="Meta Status & Ban-Prevention Events Log" action={<span className="panel-kicker">CONFIRM TO APPLY FILTERS</span>}>
            <form className="ads-events-filters" onSubmit={(event) => void applyEventFilters(event)}>
              <label className="field"><span>Account ID</span><input maxLength={128} value={filterAccount} onChange={(event) => setFilterAccount(event.target.value)} placeholder="All accounts" /></label>
              <label className="field"><span>Severity</span><select value={filterSeverity} onChange={(event) => setFilterSeverity(event.target.value as EventSeverity | "")}><option value="">All severities</option><option value="INFO">Info</option><option value="WARNING">Warning</option><option value="CRITICAL">Critical</option></select></label>
              <button className="button button-secondary" type="submit">Confirm filters</button>
            </form>
            {events.length ? (
              <div className="table-wrap">
                <table className="ads-events-table">
                  <thead><tr><th>Severity</th><th>Meta code</th><th>Account</th><th>Event</th><th>Message</th><th>Timestamp</th></tr></thead>
                  <tbody>{events.map((item) => <tr key={item.id}>
                    <td><span className={`status-tag ${severityClass(item.severity)}`}>{item.severity}</span></td>
                    <td>{item.meta_error_code || "—"}</td>
                    <td>{item.account_id}</td>
                    <td>{item.event_type}</td>
                    <td className="ads-event-message">{item.message}</td>
                    <td>{formatTime(item.created_at)}</td>
                  </tr>)}</tbody>
                </table>
              </div>
            ) : <EmptyState>No Meta events match the current filter.</EmptyState>}
          </Panel>
        </div>
      ) : activeTab === "ai" ? (
        <div id="ai-panel" role="tabpanel" aria-labelledby="ai-tab">
          <Panel title={editingAIId === null ? "Add AI Connection" : "Edit AI Connection"} action={<span className="panel-kicker">API KEY IS WRITE-ONLY</span>}>
            <p className="panel-copy">API keys are never prefilled when editing. Add a replacement only when rotating a key.</p>
            <form className="ads-config-form" onSubmit={(event) => void saveAIConnection(event)}>
              <label className="field"><span>Provider</span><select value={aiDraft.provider_name} onChange={(event) => setAIField("provider_name", event.target.value as AIProviderName)}><option value="GEMINI">Gemini</option><option value="OPENAI">OpenAI</option><option value="ANTHROPIC">Anthropic</option><option value="OPENROUTER">OpenRouter</option><option value="CUSTOM">Custom</option></select></label>
              <label className="field"><span>Token name</span><input required maxLength={255} value={aiDraft.token_name} onChange={(event) => setAIField("token_name", event.target.value)} /></label>
              <label className="field"><span>Model name</span><input maxLength={255} value={aiDraft.model_name} onChange={(event) => setAIField("model_name", event.target.value)} /></label>
              <label className="field"><span>Base URL (optional)</span><input maxLength={2000} value={aiDraft.base_url} onChange={(event) => setAIField("base_url", event.target.value)} /></label>
              <label className="field"><span>API key{editingAIId !== null && " (optional replacement)"}</span><input type="password" autoComplete="new-password" required={editingAIId === null} maxLength={8192} value={aiDraft.api_key} onChange={(event) => setAIField("api_key", event.target.value)} /></label>
              <label className="toggle-control ads-config-enabled"><span>Default connection</span><input type="checkbox" checked={aiDraft.is_default} onChange={(event) => setAIField("is_default", event.target.checked)} /></label>
              <label className="toggle-control ads-config-enabled"><span>{aiDraft.enabled ? "Enabled" : "Disabled"}</span><input type="checkbox" checked={aiDraft.enabled} onChange={(event) => setAIField("enabled", event.target.checked)} /></label>
              {editingAIId !== null && <label className="field"><span>Change reason</span><input maxLength={4000} value={aiDraft.change_reason} onChange={(event) => setAIField("change_reason", event.target.value)} /></label>}
              <div className="ads-config-form-actions">
                {editingAIId !== null && <button className="button button-secondary" type="button" onClick={cancelAIEdit}>Cancel</button>}
                <button className="button button-primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Confirm & Save"}</button>
              </div>
            </form>
          </Panel>

          <Panel title="AI Connections" action={
            <button className="button button-secondary" type="button" disabled={importingAI} onClick={() => void importAIConnections()}>
              {importingAI ? "Importing…" : "Import from .env"}
            </button>
          }>
            {loading ? <EmptyState>Loading AI connections…</EmptyState> : aiConnections.length ? (
              <div className="ads-connection-list">
                {aiConnections.map((connection) => {
                  const revealed = revealedAI[connection.id];
                  return (
                    <article className="ads-connection-card" key={connection.id}>
                      <div className="ads-connection-heading">
                        <div><h3>{connection.token_name}</h3><span>{connection.provider_name} · {connection.model_name || "Model not specified"}</span></div>
                        <div className="ads-badge-row">
                          {connection.is_default && <span className="status-tag status-live">DEFAULT</span>}
                          <span className={`status-tag ${aiStatusClass(connection.status)}`}>{connection.status.replaceAll("_", " ")}</span>
                        </div>
                      </div>
                      <div className="ads-connection-meta">
                        <span className="ads-token-mark" aria-label={revealed ? "Revealed AI API key" : "Masked AI API key"}>{revealed || `••••${connection.key_last4}`}</span>
                        <span>{connection.enabled ? "Enabled" : "Disabled"}</span>
                        {connection.base_url && <span>{connection.base_url}</span>}
                      </div>
                      <div className="action-row ads-connection-actions">
                        <button className="text-button" type="button" disabled={busyAIId === connection.id} aria-pressed={Boolean(revealed)} onClick={() => void toggleAIReveal(connection)}>
                          {busyAIId === connection.id ? "Loading…" : revealed ? "Mask" : "Show"}
                        </button>
                        {revealed && <button className="text-button" type="button" onClick={() => void copyRevealedValue(revealed)}>Copy key</button>}
                        <button className="text-button" type="button" onClick={() => void openHistory({ kind: "ai", id: connection.id, name: connection.token_name })}>History</button>
                        <button className="text-button" type="button" onClick={() => beginAIEdit(connection)}>Edit</button>
                        <button className="text-button text-danger" type="button" disabled={busyAIId === connection.id} onClick={() => void deleteAIConnection(connection)}>Delete</button>
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : <EmptyState>No AI connections are configured. Add one above or import from the server environment.</EmptyState>}
          </Panel>
        </div>
      ) : (
        <div id="vault-panel" role="tabpanel" aria-labelledby="vault-tab">
          <Panel title="Add or Rotate Configuration" action={<span className="panel-kicker">ENCRYPTED IN MYSQL</span>}>
            <p className="panel-copy">
              Manage general app variables in the configuration vault. Provider credentials can be managed in the AI Connections tab.
              Values are encrypted before storage; the list never returns plaintext.
            </p>
            <form className="ads-config-form ads-vault-form" onSubmit={(event) => void saveVaultItem(event)}>
              <label className="field">
                <span>Config key</span>
                <input required maxLength={128} pattern="[A-Z][A-Z0-9_]*" value={vaultDraft.config_key} onChange={(event) => setVaultField("config_key", event.target.value.toUpperCase())} placeholder="APP_SETTING" />
              </label>
              <label className="field">
                <span>Category</span>
                <select value={vaultDraft.category} onChange={(event) => setVaultField("category", event.target.value as VaultCategory)}>
                  <option value="APP">App</option>
                  <option value="AI">AI</option>
                  <option value="META">Meta</option>
                </select>
              </label>
              <label className="field">
                <span>Value</span>
                <input required type={vaultDraft.is_secret ? "password" : "text"} autoComplete="new-password" maxLength={8192} value={vaultDraft.value} onChange={(event) => setVaultField("value", event.target.value)} />
              </label>
              <label className="toggle-control ads-config-enabled">
                <span>Secret value</span>
                <input type="checkbox" checked={vaultDraft.is_secret} onChange={(event) => setVaultField("is_secret", event.target.checked)} />
              </label>
              <label className="field"><span>Note</span><input maxLength={4000} value={vaultDraft.note} onChange={(event) => setVaultField("note", event.target.value)} /></label>
              <label className="field"><span>Change reason</span><input maxLength={4000} value={vaultDraft.change_reason} onChange={(event) => setVaultField("change_reason", event.target.value)} /></label>
              <div className="ads-config-form-actions">
                <button className="button button-primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Confirm & Save"}</button>
              </div>
            </form>
          </Panel>

          <Panel title="App Config Vault" action={<span className="count-tag">{vaultItems.length} configured</span>}>
            {vaultLoading ? <EmptyState>Loading configuration vault…</EmptyState> : vaultItems.length ? (
              <div className="ads-vault-list">
                {vaultItems.map((item) => {
                  const revealedValue = revealedVaultValues[item.config_key];
                  return (
                    <article className="ads-vault-card" key={item.config_key}>
                      <div className="ads-vault-heading">
                        <div><h3>{item.config_key}</h3><span>{item.category} · Updated {formatTime(item.updated_at)}</span></div>
                        <span className={`status-tag ${vaultStatusClass(item.status)}`}>{item.status}</span>
                      </div>
                      <div className="ads-vault-value-row">
                        <code className="ads-token-mark">{revealedValue || item.value}</code>
                        <span className="muted">{item.is_secret ? "Secret" : "Non-secret"}</span>
                      </div>
                      {item.note && <p className="ads-vault-note">{item.note}</p>}
                      <div className="action-row ads-connection-actions">
                        <button className="text-button" type="button" disabled={busyVaultKey === item.config_key} aria-pressed={Boolean(revealedValue)} onClick={() => void toggleVaultValue(item)}>
                          {busyVaultKey === item.config_key ? "Loading…" : revealedValue ? "Mask" : "Show"}
                        </button>
                        {revealedValue && <button className="text-button" type="button" onClick={() => void copyRevealedValue(revealedValue)}>Copy</button>}
                        <button className="text-button" type="button" onClick={() => void toggleVaultHistory(item.config_key)}>
                          {vaultHistoryKey === item.config_key ? "Hide History" : "History"}
                        </button>
                      </div>
                      {vaultHistoryKey === item.config_key && (
                        <div className="ads-vault-history">
                          <h4>Version history and error log</h4>
                          {vaultHistoryItems.length ? (
                            <div className="ads-vault-history-list">
                              {vaultHistoryItems.map((history) => (
                                <div className="ads-vault-history-item" key={history.id}>
                                  <div><code>{history.value}</code><span className={`status-tag ${vaultStatusClass(history.status)}`}>{history.status}</span><time>{formatTime(history.created_at)}</time></div>
                                  {history.change_reason && <p>{history.change_reason}</p>}
                                  {history.last_error && <p className="ads-vault-error">{history.last_error}</p>}
                                </div>
                              ))}
                            </div>
                          ) : <p className="muted">No previous versions or errors are recorded.</p>}
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            ) : <EmptyState>No general app configuration items are saved in the vault yet.</EmptyState>}
          </Panel>
        </div>
      )}

      {historyTarget && (
        <div className="ads-history-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setHistoryTarget(null);
        }}>
          <section className="ads-history-dialog" role="dialog" aria-modal="true" aria-labelledby="connection-history-title">
            <div className="ads-history-heading">
              <div><p className="panel-kicker">VERSION HISTORY</p><h2 id="connection-history-title">{historyTarget.name}</h2></div>
              <button className="button button-secondary" type="button" onClick={() => setHistoryTarget(null)}>Close</button>
            </div>
            {historyLoading ? <EmptyState>Loading connection history…</EmptyState> : historyTarget.kind === "meta" ? (
              metaHistory.length ? <div className="ads-history-list">{metaHistory.map((version) => (
                <article className="ads-history-item" key={version.id}>
                  <div className="ads-history-item-heading">
                    <strong>{version.token_name}</strong>
                    <span className={`status-tag ${statusClass(version.status)}`}>{version.status.replaceAll("_", " ")}</span>
                    <time>{formatTime(version.created_at)}</time>
                  </div>
                  <p>{version.business_name} · {version.account_id} · {version.account_type} · API {version.api_version}</p>
                  <p>App ID: {version.app_id || "—"} · Token: ••••{version.token_last4} · App secret: {version.has_app_secret ? "configured" : "not configured"}</p>
                  {version.change_reason && <p>Reason: {version.change_reason}</p>}
                  {version.last_error && <p className="ads-history-error">Last error: {version.last_error}</p>}
                  {version.changed_by && <p>Changed by: {version.changed_by}</p>}
                </article>
              ))}</div> : <EmptyState>No Meta connection versions are recorded.</EmptyState>
            ) : (
              aiHistory.length ? <div className="ads-history-list">{aiHistory.map((version) => (
                <article className="ads-history-item" key={version.id}>
                  <div className="ads-history-item-heading">
                    <strong>{version.token_name}</strong>
                    <span className={`status-tag ${aiStatusClass(version.status)}`}>{version.status.replaceAll("_", " ")}</span>
                    <time>{formatTime(version.created_at)}</time>
                  </div>
                  <p>{version.provider_name} · {version.model_name || "Model not specified"} · Key: ••••{version.key_last4}</p>
                  {version.base_url && <p>Base URL: {version.base_url}</p>}
                  {version.change_reason && <p>Reason: {version.change_reason}</p>}
                  {version.last_error && <p className="ads-history-error">Last error: {version.last_error}</p>}
                  {version.changed_by && <p>Changed by: {version.changed_by}</p>}
                </article>
              ))}</div> : <EmptyState>No AI connection versions are recorded.</EmptyState>
            )}
          </section>
        </div>
      )}
    </>
  );
}

function statusClass(status: ConnectionStatus) {
  if (status === "ACTIVE") return "status-live";
  if (status === "BANNED_RISK" || status === "TOKEN_EXPIRED") return "status-critical";
  if (status === "PAUSED") return "status-paused";
  return "status-warning";
}

function aiStatusClass(status: AIConnectionStatus) {
  if (status === "ACTIVE") return "status-live";
  if (status === "PAUSED") return "status-paused";
  return "status-warning";
}

function severityClass(severity: EventSeverity) {
  return severity === "CRITICAL" ? "status-critical" : severity === "WARNING" ? "status-warning" : "status-live";
}

function vaultStatusClass(status: VaultItem["status"]) {
  if (status === "ACTIVE") return "status-live";
  if (status === "FAILED" || status === "REVOKED") return "status-critical";
  return "status-paused";
}

function formatTime(value: string | null) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
