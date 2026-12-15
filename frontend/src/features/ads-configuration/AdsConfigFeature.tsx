"use client";

import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { adsConfigurationApi } from "./api";
import type {
  AccountType,
  ConnectionDraft,
  ConnectionStatus,
  EventSeverity,
  MetaConnection,
  MetaEvent,
  VaultCategory,
  VaultDraft,
  VaultHistoryItem,
  VaultItem,
} from "./types";

const EMPTY_DRAFT: ConnectionDraft = {
  business_name: "",
  account_id: "",
  account_type: "PRODUCTION",
  app_id: "",
  page_id: "",
  access_token: "",
  app_secret: "",
  rate_limit_per_hour: 30,
  enabled: true,
};

const EMPTY_VAULT_DRAFT: VaultDraft = {
  config_key: "",
  category: "AI",
  value: "",
  is_secret: true,
  note: "",
  change_reason: "",
};

export function AdsConfigFeature() {
  const [connections, setConnections] = useState<MetaConnection[]>([]);
  const [events, setEvents] = useState<MetaEvent[]>([]);
  const [vaultItems, setVaultItems] = useState<VaultItem[]>([]);
  const [draft, setDraft] = useState<ConnectionDraft>(EMPTY_DRAFT);
  const [vaultDraft, setVaultDraft] = useState<VaultDraft>(EMPTY_VAULT_DRAFT);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [filterAccount, setFilterAccount] = useState("");
  const [filterSeverity, setFilterSeverity] = useState<EventSeverity | "">("");
  const [activeTab, setActiveTab] = useState<"connections" | "vault">("connections");
  const [revealedTokens, setRevealedTokens] = useState<Record<number, string>>({});
  const [revealedVaultValues, setRevealedVaultValues] = useState<Record<string, string>>({});
  const [historyKey, setHistoryKey] = useState<string | null>(null);
  const [historyItems, setHistoryItems] = useState<VaultHistoryItem[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [vaultLoading, setVaultLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [busyVaultKey, setBusyVaultKey] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      adsConfigurationApi.connections(),
      adsConfigurationApi.events("", ""),
      adsConfigurationApi.vaultItems(),
    ])
      .then(([connectionResult, eventResult, vaultResult]) => {
        if (!active) return;
        setConnections(connectionResult.connections);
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

  function setField<Key extends keyof ConnectionDraft>(key: Key, value: ConnectionDraft[Key]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  function setVaultField<Key extends keyof VaultDraft>(key: Key, value: VaultDraft[Key]) {
    setVaultDraft((current) => ({ ...current, [key]: value }));
  }

  function beginEdit(connection: MetaConnection) {
    setEditingId(connection.id);
    setDraft({
      business_name: connection.business_name,
      account_id: connection.account_id,
      account_type: connection.account_type,
      app_id: connection.app_id,
      page_id: connection.page_id,
      access_token: "",
      app_secret: "",
      rate_limit_per_hour: connection.rate_limit_per_hour,
      enabled: connection.enabled,
    });
    setError("");
    setNotice("");
  }

  function cancelEdit() {
    setEditingId(null);
    setDraft(EMPTY_DRAFT);
  }

  async function saveConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const { access_token, app_secret, ...details } = draft;
      const values = {
        ...details,
        ...(access_token ? { access_token } : {}),
        ...(app_secret ? { app_secret } : {}),
      };
      if (editingId === null) {
        if (!access_token) {
          setError("Enter an access token to create a connection.");
          return;
        }
        await adsConfigurationApi.create({ ...draft, access_token });
      } else {
        await adsConfigurationApi.update(editingId, values);
      }
      await refreshConnections();
      cancelEdit();
      setNotice(editingId === null ? "Connection created." : "Connection changes saved.");
    } catch (requestError) {
      setError(messageFor(requestError, "The connection could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  async function saveVaultItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const configKey = vaultDraft.config_key.trim();
    if (!window.confirm(`Save configuration item ${configKey}?`)) return;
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

  async function verifyConnection(id: number) {
    setBusyId(id);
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
      setBusyId(null);
      return;
    }

    try {
      await reloadEvents();
    } catch (requestError) {
      setError(`Verification succeeded, but the events log could not be refreshed: ${messageFor(requestError, "request failed.")}`);
    } finally {
      setBusyId(null);
    }
  }

  async function reloadEvents() {
    const result = await adsConfigurationApi.events(filterAccount.trim(), filterSeverity);
    setEvents(result.events);
  }

  async function toggleConnection(connection: MetaConnection) {
    setBusyId(connection.id);
    setError("");
    setNotice("");
    try {
      const updated = await adsConfigurationApi.update(connection.id, {
        enabled: !connection.enabled,
      });
      setConnections((current) => current.map((item) => item.id === updated.id ? updated : item));
      setNotice(`Connection ${updated.enabled ? "enabled" : "paused"}.`);
    } catch (requestError) {
      setError(messageFor(requestError, "Connection status could not be updated."));
    } finally {
      setBusyId(null);
    }
  }

  async function deleteConnection(connection: MetaConnection) {
    if (!window.confirm(`Delete the connection for ${connection.business_name}?`)) return;
    setBusyId(connection.id);
    setError("");
    setNotice("");
    try {
      await adsConfigurationApi.remove(connection.id);
      setConnections((current) => current.filter((item) => item.id !== connection.id));
      if (editingId === connection.id) cancelEdit();
      setNotice("Connection deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "Connection could not be deleted."));
    } finally {
      setBusyId(null);
    }
  }

  async function toggleConnectionToken(connection: MetaConnection) {
    if (revealedTokens[connection.id]) {
      setRevealedTokens((current) => {
        const next = { ...current };
        delete next[connection.id];
        return next;
      });
      return;
    }
    setBusyId(connection.id);
    setError("");
    try {
      const result = await adsConfigurationApi.revealToken(connection.id);
      setRevealedTokens((current) => ({
        ...current,
        [connection.id]: result.access_token,
      }));
    } catch (requestError) {
      setError(messageFor(requestError, "The Meta access token could not be revealed."));
    } finally {
      setBusyId(null);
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

  async function toggleHistory(configKey: string) {
    if (historyKey === configKey) {
      setHistoryKey(null);
      setHistoryItems([]);
      return;
    }
    setHistoryKey(configKey);
    setHistoryItems([]);
    setError("");
    try {
      const result = await adsConfigurationApi.vaultHistory(configKey);
      setHistoryItems(result.history);
    } catch (requestError) {
      setHistoryKey(null);
      setError(messageFor(requestError, "Configuration history could not be loaded."));
    }
  }

  return (
    <>
      <PageHeading
        eyebrow="META ACCOUNT CONTROL"
        title="Ads Configuration"
        description="Manage encrypted Meta account credentials, verify permissions on demand, and review account health events."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}

      <div className="ads-config-tabs" role="tablist" aria-label="Ads configuration sections">
        <button
          id="connections-tab"
          className={`ads-config-tab ${activeTab === "connections" ? "active" : ""}`}
          type="button"
          role="tab"
          aria-selected={activeTab === "connections"}
          aria-controls="connections-panel"
          onClick={() => {
            setRevealedVaultValues({});
            setActiveTab("connections");
          }}
        >
          Meta Connections &amp; Events
        </button>
        <button
          id="vault-tab"
          className={`ads-config-tab ${activeTab === "vault" ? "active" : ""}`}
          type="button"
          role="tab"
          aria-selected={activeTab === "vault"}
          aria-controls="vault-panel"
          onClick={() => {
            setRevealedTokens({});
            setActiveTab("vault");
          }}
        >
          Config Vault &amp; AI Keys
        </button>
      </div>

      {activeTab === "connections" ? (
      <div id="connections-panel" role="tabpanel" aria-labelledby="connections-tab">
      <Panel title={editingId === null ? "Add Business & Ad Account" : "Edit Business & Ad Account"} action={<span className="panel-kicker">SECRETS ARE WRITE-ONLY</span>}>
        <p className="panel-copy">Credentials are encrypted before storage. Existing token and app-secret values are never shown or prefilled.</p>
        <form className="ads-config-form" onSubmit={(event) => void saveConnection(event)}>
          <label className="field"><span>Business name</span><input required maxLength={255} value={draft.business_name} onChange={(event) => setField("business_name", event.target.value)} /></label>
          <label className="field"><span>Ad account ID</span><input required maxLength={128} value={draft.account_id} onChange={(event) => setField("account_id", event.target.value)} /></label>
          <label className="field"><span>Account type</span><select value={draft.account_type} onChange={(event) => setField("account_type", event.target.value as AccountType)}><option value="PRODUCTION">Production</option><option value="SANDBOX">Sandbox</option></select></label>
          <label className="field"><span>App ID</span><input maxLength={128} value={draft.app_id} onChange={(event) => setField("app_id", event.target.value)} /></label>
          <label className="field"><span>Page ID</span><input maxLength={128} value={draft.page_id} onChange={(event) => setField("page_id", event.target.value)} /></label>
          <label className="field"><span>Access token {editingId !== null && "(leave blank to keep current)"}</span><input type="password" autoComplete="new-password" required={editingId === null} maxLength={8192} value={draft.access_token} onChange={(event) => setField("access_token", event.target.value)} /></label>
          <label className="field"><span>App secret {editingId !== null && "(leave blank to keep current)"}</span><input type="password" autoComplete="new-password" maxLength={8192} value={draft.app_secret} onChange={(event) => setField("app_secret", event.target.value)} /></label>
          <label className="field"><span>Rate limit per hour</span><input type="number" min={1} max={10000} value={draft.rate_limit_per_hour} onChange={(event) => setField("rate_limit_per_hour", Number(event.target.value) || 1)} /></label>
          <label className="toggle-control ads-config-enabled"><span>{draft.enabled ? "Enabled" : "Disabled"}</span><input type="checkbox" checked={draft.enabled} onChange={(event) => setField("enabled", event.target.checked)} /></label>
          <div className="ads-config-form-actions">
            {editingId !== null && <button className="button button-secondary" type="button" onClick={cancelEdit}>Cancel</button>}
            <button className="button button-primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Confirm & Save"}</button>
          </div>
        </form>
      </Panel>

      <Panel title="Business & Ad Account Connections" action={<span className="count-tag">{connections.length} configured</span>}>
        {loading ? <EmptyState>Loading configured accounts…</EmptyState> : connections.length ? (
          <div className="ads-connection-list">
            {connections.map((connection) => (
              <article className="ads-connection-card" key={connection.id}>
                <div className="ads-connection-heading">
                  <div><h3>{connection.business_name}</h3><span>{connection.account_id} · {connection.account_type}</span></div>
                  <span className={`status-tag ${statusClass(connection.status)}`}>{connection.status.replaceAll("_", " ")}</span>
                </div>
                <div className="ads-connection-meta">
                  <span className="ads-token-mark" aria-label={revealedTokens[connection.id] ? "Revealed access token" : "Masked access token"}>
                    {revealedTokens[connection.id] || `••••${connection.token_last4}`}
                  </span>
                  <span>{connection.enabled ? "Enabled" : "Disabled"}</span>
                  <span>Last verified: {formatTime(connection.last_verified_at)}</span>
                  <span>Rate: {connection.rate_limit_per_hour}/hour</span>
                </div>
                <div className="ads-permissions">
                  {connection.permissions_json.length ? connection.permissions_json.map((permission) => (
                    <span className={`ads-permission ${permission.status.toUpperCase() === "GRANTED" ? "granted" : ""}`} key={permission.permission}>{permission.permission}</span>
                  )) : <span className="muted">No permissions verified yet</span>}
                </div>
                <div className="action-row ads-connection-actions">
                  <button className="button button-primary" type="button" disabled={busyId === connection.id || !connection.enabled} onClick={() => void verifyConnection(connection.id)}>{busyId === connection.id ? "Working…" : "Verify Connection"}</button>
                  <button className="text-button" type="button" disabled={busyId === connection.id} aria-pressed={Boolean(revealedTokens[connection.id])} onClick={() => void toggleConnectionToken(connection)}>
                    {busyId === connection.id ? "Loading…" : revealedTokens[connection.id] ? "Mask Token" : "Show Token"}
                  </button>
                  <button className="text-button" type="button" onClick={() => beginEdit(connection)}>Edit</button>
                  <button className="text-button" type="button" disabled={busyId === connection.id} onClick={() => void toggleConnection(connection)}>{connection.enabled ? "Disable" : "Enable"}</button>
                  <button className="text-button text-danger" type="button" disabled={busyId === connection.id} onClick={() => void deleteConnection(connection)}>Delete</button>
                </div>
              </article>
            ))}
          </div>
        ) : <EmptyState>No Meta connections are configured. Add one above to manage its credentials and health.</EmptyState>}
      </Panel>

      <Panel title="Meta Status & Ban-Prevention Events Log" action={<span className="panel-kicker">MANUAL FILTER</span>}>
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
      ) : (
      <div id="vault-panel" role="tabpanel" aria-labelledby="vault-tab">
        <Panel title="Add or Rotate Configuration" action={<span className="panel-kicker">ENCRYPTED IN MYSQL</span>}>
          <p className="panel-copy">
            Manage AI_PROVIDER, AI_MODEL, OPENAI_API_KEY, GEMINI_API_KEY, and app settings.
            Values are encrypted before storage; the list never returns plaintext.
          </p>
          <form className="ads-config-form ads-vault-form" onSubmit={(event) => void saveVaultItem(event)}>
            <label className="field">
              <span>Config key</span>
              <input
                required
                maxLength={128}
                pattern="[A-Z][A-Z0-9_]*"
                value={vaultDraft.config_key}
                onChange={(event) => setVaultField("config_key", event.target.value.toUpperCase())}
                placeholder="OPENAI_API_KEY"
              />
            </label>
            <label className="field">
              <span>Category</span>
              <select value={vaultDraft.category} onChange={(event) => setVaultField("category", event.target.value as VaultCategory)}>
                <option value="AI">AI</option>
                <option value="META">Meta</option>
                <option value="APP">App</option>
              </select>
            </label>
            <label className="field">
              <span>Value</span>
              <input
                required
                type={vaultDraft.is_secret ? "password" : "text"}
                autoComplete="new-password"
                maxLength={8192}
                value={vaultDraft.value}
                onChange={(event) => setVaultField("value", event.target.value)}
              />
            </label>
            <label className="toggle-control ads-config-enabled">
              <span>Secret value</span>
              <input type="checkbox" checked={vaultDraft.is_secret} onChange={(event) => setVaultField("is_secret", event.target.checked)} />
            </label>
            <label className="field">
              <span>Note</span>
              <input maxLength={4000} value={vaultDraft.note} onChange={(event) => setVaultField("note", event.target.value)} />
            </label>
            <label className="field">
              <span>Change reason</span>
              <input maxLength={4000} value={vaultDraft.change_reason} onChange={(event) => setVaultField("change_reason", event.target.value)} />
            </label>
            <div className="ads-config-form-actions">
              <button className="button button-primary" type="submit" disabled={saving}>
                {saving ? "Saving…" : "Confirm & Save"}
              </button>
            </div>
          </form>
        </Panel>

        <Panel title="Config Vault & AI Keys" action={<span className="count-tag">{vaultItems.length} configured</span>}>
          {vaultLoading ? <EmptyState>Loading configuration vault…</EmptyState> : vaultItems.length ? (
            <div className="ads-vault-list">
              {vaultItems.map((item) => {
                const revealedValue = revealedVaultValues[item.config_key];
                return (
                  <article className="ads-vault-card" key={item.config_key}>
                    <div className="ads-vault-heading">
                      <div>
                        <h3>{item.config_key}</h3>
                        <span>{item.category} · Updated {formatTime(item.updated_at)}</span>
                      </div>
                      <span className={`status-tag ${vaultStatusClass(item.status)}`}>{item.status}</span>
                    </div>
                    <div className="ads-vault-value-row">
                      <code className="ads-token-mark">{revealedValue || item.value}</code>
                      <span className="muted">{item.is_secret ? "Secret" : "Non-secret"}</span>
                    </div>
                    {item.note && <p className="ads-vault-note">{item.note}</p>}
                    <div className="action-row ads-connection-actions">
                      <button
                        className="text-button"
                        type="button"
                        disabled={busyVaultKey === item.config_key}
                        aria-pressed={Boolean(revealedValue)}
                        onClick={() => void toggleVaultValue(item)}
                      >
                        {busyVaultKey === item.config_key ? "Loading…" : revealedValue ? "Mask" : "Show"}
                      </button>
                      {revealedValue && (
                        <button className="text-button" type="button" onClick={() => void copyRevealedValue(revealedValue)}>
                          Copy
                        </button>
                      )}
                      <button className="text-button" type="button" onClick={() => void toggleHistory(item.config_key)}>
                        {historyKey === item.config_key ? "Hide History" : "History"}
                      </button>
                    </div>
                    {historyKey === item.config_key && (
                      <div className="ads-vault-history">
                        <h4>Version history and error log</h4>
                        {historyItems.length ? (
                          <div className="ads-vault-history-list">
                            {historyItems.map((history) => (
                              <div className="ads-vault-history-item" key={history.id}>
                                <div>
                                  <code>{history.value}</code>
                                  <span className={`status-tag ${vaultStatusClass(history.status)}`}>{history.status}</span>
                                  <time>{formatTime(history.created_at)}</time>
                                </div>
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
          ) : <EmptyState>No configuration items are saved in the vault yet.</EmptyState>}
        </Panel>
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
