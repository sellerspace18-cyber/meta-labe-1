"use client";

import { useEffect, useState } from "react";

import { EmptyState, ErrorMessage, MetricCard, PageHeading, Panel } from "@/components/ui";
import { Account, api, SettingsData, SafetyStatus } from "@/services/api";

export default function SettingsPage() {
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [status, setStatus] = useState<SafetyStatus | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  async function loadSettings() {
    setLoading(true);
    setError("");
    try {
      const [settingsResult, statusResult, accountResult] = await Promise.all([
        api.settings(),
        api.status(),
        api.accounts(),
      ]);
      setSettings(settingsResult);
      setStatus(statusResult);
      setAccounts(accountResult.accounts);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Settings could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void Promise.all([api.settings(), api.status(), api.accounts()])
      .then(([settingsResult, statusResult, accountResult]) => {
        setSettings(settingsResult);
        setStatus(statusResult);
        setAccounts(accountResult.accounts);
      })
      .catch((requestError: unknown) => {
        setError(requestError instanceof Error ? requestError.message : "Settings could not be loaded.");
      });
  }, []);

  async function toggleAccount(account: Account) {
    setError("");
    setNotice("");
    try {
      const result = await api.toggleAccount(account.account_id, !account.enabled);
      setAccounts((current) =>
        current.map((item) =>
          item.account_id === result.account_id ? { ...item, enabled: result.enabled } : item,
        ),
      );
      setNotice(`${account.name || account.account_id} ${result.enabled ? "enabled" : "disabled"}.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Account status could not be changed.");
    }
  }

  async function activateEmergencyStop() {
    if (status?.emergency_stop) return;
    setError("");
    setNotice("");
    try {
      const result = await api.emergencyStop();
      setStatus((current) => current ? { ...current, emergency_stop: result.emergency_stop, safety_mode: result.safety_mode } : current);
      setSettings((current) => current ? { ...current, emergency_stop: result.emergency_stop, safety_mode: result.safety_mode } : current);
      setNotice("Emergency Stop is active. All Meta sync calls are blocked.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Emergency Stop could not be activated.");
    }
  }

  return <>
    <PageHeading eyebrow="SETTINGS" title="System and account controls" description="Review safety status, system configuration, and MySQL account availability." />
    <Panel title="Status controls">
      <div className="action-row">
        <button className="button button-primary" onClick={loadSettings} disabled={loading}>
          {loading ? "Loading…" : "Refresh Status"}
        </button>
        <button
          className="button button-danger"
          onClick={activateEmergencyStop}
          disabled={status?.emergency_stop}
        >
          {status?.emergency_stop ? "Emergency Stop Active" : "Activate Emergency Stop"}
        </button>
      </div>
      {notice && <p className="success-message">{notice}</p>}
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </Panel>

    {settings ? <>
      <div className="metrics-grid four-columns">
        <MetricCard label="Safety mode" value={settings.safety_mode.replace("_", "-")} note={settings.emergency_stop ? "Emergency Stop active" : "Emergency Stop off"} />
        <MetricCard label="Database" value={status?.database.connected ? "Connected" : "Unavailable"} note="MySQL status" />
        <MetricCard label="Configured safety" value={status?.configured_safety_mode || settings.safety_mode} note="Read-only system policy" />
        <MetricCard label="Max CPA" value={`$${settings.alert_max_cpa.toFixed(2)}`} note={`${settings.low_data_clicks} clicks for low-data flag`} />
      </div>
      <div className="two-column-panels">
        <Panel title="Read-only configuration">
          <div className="config-grid">
            <div className="config-item"><span>Default date preset</span><strong>{settings.default_date_preset}</strong></div>
            <div className="config-item"><span>Minimum spend</span><strong>${settings.alert_min_spend.toFixed(2)}</strong></div>
            <div className="config-item"><span>Maximum frequency</span><strong>{settings.alert_max_frequency.toFixed(2)}</strong></div>
            <div className="config-item"><span>Low-data clicks</span><strong>{settings.low_data_clicks}</strong></div>
          </div>
        </Panel>
        <Panel title="Integration status">
          <div className="integration-list">
            {Object.entries(settings.secret_status).map(([name, configured]) =>
              <div className="integration-row" key={name}>
                <span>{name.replaceAll("_", " ")}</span>
                <span className={configured ? "configured" : "not-configured"}>{configured ? "Configured" : "Not configured"}</span>
              </div>
            )}
          </div>
          <p className="muted">Secret values are never returned or displayed.</p>
        </Panel>
      </div>
    </> : <EmptyState>System configuration could not be loaded.</EmptyState>}

    <Panel title="Ad accounts" action={<span className="count-tag">{accounts.length}</span>}>
      <div className="account-list">
        {accounts.map((account) =>
          <div className="account-row" key={account.account_id}>
            <div>
              <strong>{account.name || "Ad account"}</strong>
              <small>{account.account_id} · {account.rate_limit_per_hour} requests/hour</small>
            </div>
            <button
              className={`toggle-button ${account.enabled ? "on" : ""}`}
              type="button"
              onClick={() => toggleAccount(account)}
            >
              {account.enabled ? "Active" : "Inactive"}
            </button>
          </div>
        )}
        {!accounts.length && <EmptyState>No account entries are configured.</EmptyState>}
      </div>
    </Panel>
  </>;
}
