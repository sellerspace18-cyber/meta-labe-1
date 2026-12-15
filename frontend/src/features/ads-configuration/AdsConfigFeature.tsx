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

export function AdsConfigFeature() {
  const [connections, setConnections] = useState<MetaConnection[]>([]);
  const [events, setEvents] = useState<MetaEvent[]>([]);
  const [draft, setDraft] = useState<ConnectionDraft>(EMPTY_DRAFT);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [filterAccount, setFilterAccount] = useState("");
  const [filterSeverity, setFilterSeverity] = useState<EventSeverity | "">("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([adsConfigurationApi.connections(), adsConfigurationApi.events("", "")])
      .then(([connectionResult, eventResult]) => {
        if (!active) return;
        setConnections(connectionResult.connections);
        setEvents(eventResult.events);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Ads configuration could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  function setField<Key extends keyof ConnectionDraft>(key: Key, value: ConnectionDraft[Key]) {
    setDraft((current) => ({ ...current, [key]: value }));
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

  return (
    <>
      <PageHeading
        eyebrow="META ACCOUNT CONTROL"
        title="Ads Configuration"
        description="Manage encrypted Meta account credentials, verify permissions on demand, and review account health events."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}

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
                  <span className="ads-token-mark" aria-label="Masked access token">••••{connection.token_last4}</span>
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

function formatTime(value: string | null) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
