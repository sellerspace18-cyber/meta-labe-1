"use client";

import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { settingsApi } from "./api";
import type { Account, SettingsData } from "./types";

type SettingsDraft = Pick<
  SettingsData,
  "auto_sync_enabled" | "auto_sync_interval_minutes" | "sandbox_ads_enabled" | "emergency_stop"
>;

export function SettingsFeature() {
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [draft, setDraft] = useState<SettingsDraft | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountDraft, setAccountDraft] = useState<Record<string, boolean>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([settingsApi.settings(), settingsApi.accounts()])
      .then(([settingsResult, accountResult]) => {
        if (!active) return;
        setSettings(settingsResult);
        setDraft(toDraft(settingsResult));
        setAccounts(accountResult.accounts);
        setAccountDraft(Object.fromEntries(accountResult.accounts.map((account) => [account.account_id, account.enabled])));
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Project settings could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function saveSettings(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const saved = await settingsApi.save(draft);
      setSettings(saved);
      setDraft(toDraft(saved));
      for (const account of accounts) {
        const enabled = accountDraft[account.account_id] ?? account.enabled;
        if (enabled === account.enabled) continue;
        const result = await settingsApi.toggleAccount(account.account_id, enabled);
        setAccounts((current) => current.map((item) => item.account_id === result.account_id ? { ...item, enabled: result.enabled } : item));
        setAccountDraft((current) => ({ ...current, [result.account_id]: result.enabled }));
      }
      setNotice("Project controls and account changes are saved.");
    } catch (requestError) {
      setError(messageFor(requestError, "Project settings could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  function updateDraft<Key extends keyof SettingsDraft>(key: Key, value: SettingsDraft[Key]) {
    setDraft((current) => current ? { ...current, [key]: value } : current);
  }

  return (
    <>
      <PageHeading
        eyebrow="PROJECT CONTROL CENTER"
        title="Settings"
        description="Review and stage operational controls. Nothing is written until you confirm and save."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      {loading ? (
        <EmptyState>Loading settings from the backend…</EmptyState>
      ) : draft ? (
        <form onSubmit={(event) => void saveSettings(event)}>
          <div className="settings-layout">
            <Panel title="Automation & safety" action={<span className="panel-kicker">PENDING CHANGES</span>}>
              <div className="control-list">
                <ControlRow
                  title="Automatic Meta sync"
                  description="Schedule read-only syncs for enabled accounts."
                  checked={draft.auto_sync_enabled}
                  onChange={(value) => updateDraft("auto_sync_enabled", value)}
                />
                <div className="control-row interval-control">
                  <div><strong>Sync interval</strong><small>Choose a cadence from 20 to 60 minutes.</small></div>
                  <label className="field compact-field"><span>Minutes</span><input type="number" min={20} max={60} step={1} value={draft.auto_sync_interval_minutes} onChange={(event) => updateDraft("auto_sync_interval_minutes", Math.min(60, Math.max(20, Number(event.target.value) || 20)))} /></label>
                </div>
                <ControlRow
                  title="Sandbox ad creation"
                  description="Allow explicit creation of paused Meta test ads."
                  checked={draft.sandbox_ads_enabled}
                  onChange={(value) => updateDraft("sandbox_ads_enabled", value)}
                />
                <ControlRow
                  title="Emergency Stop"
                  description="Block all Meta requests and syncs while active."
                  checked={draft.emergency_stop}
                  danger
                  onChange={(value) => updateDraft("emergency_stop", value)}
                />
              </div>
            </Panel>

            <Panel title="MySQL ad accounts" action={<span className="count-tag">{accounts.length} accounts</span>}>
              {accounts.length ? (
                <div className="account-list">
                  {accounts.map((account) => (
                    <div className="account-row" key={account.account_id}>
                      <div><strong>{account.name || "Ad account"}</strong><small>{account.account_id}</small></div>
                      <label className="toggle-control">
                        <span>{accountDraft[account.account_id] ? "Enabled" : "Disabled"}</span>
                        <input
                          type="checkbox"
                          checked={accountDraft[account.account_id] ?? account.enabled}
                          onChange={(event) => setAccountDraft((current) => ({ ...current, [account.account_id]: event.target.checked }))}
                          aria-label={`Enable ${account.name || account.account_id}`}
                        />
                      </label>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState>No MySQL ad accounts are configured.</EmptyState>
              )}
            </Panel>
          </div>
          <div className="save-bar">
            <span className="muted">Changes stay local until saved.</span>
            <button className="button button-primary" type="submit" disabled={saving}>
              {saving ? "Saving…" : "Confirm & Save"}
            </button>
          </div>
        </form>
      ) : (
        <EmptyState>Settings are unavailable. Use the notification bell for the API error trace.</EmptyState>
      )}
      {settings && (
        <Panel title="Current configuration" action={<span className="panel-kicker">READ ONLY</span>}>
          <div className="config-grid">
            <div className="config-item"><span>Safety mode</span><strong>{settings.safety_mode.replace("_", "-")}</strong></div>
            <div className="config-item"><span>Default date range</span><strong>{settings.default_date_preset.replaceAll("_", " ")}</strong></div>
            <div className="config-item"><span>Maximum CPA alert</span><strong>{settings.alert_max_cpa.toLocaleString("en", { style: "currency", currency: "USD" })}</strong></div>
            <div className="config-item"><span>Minimum spend alert</span><strong>{settings.alert_min_spend.toLocaleString("en", { style: "currency", currency: "USD" })}</strong></div>
          </div>
        </Panel>
      )}
    </>
  );
}

function ControlRow({
  title,
  description,
  checked,
  danger = false,
  onChange,
}: {
  title: string;
  description: string;
  checked: boolean;
  danger?: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <div className={`control-row ${danger ? "danger-control" : ""}`}>
      <div><strong>{title}</strong><small>{description}</small></div>
      <label className="toggle-control">
        <span>{checked ? "On" : "Off"}</span>
        <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} aria-label={title} />
      </label>
    </div>
  );
}

function toDraft(settings: SettingsData): SettingsDraft {
  return {
    auto_sync_enabled: settings.auto_sync_enabled,
    auto_sync_interval_minutes: settings.auto_sync_interval_minutes,
    sandbox_ads_enabled: settings.sandbox_ads_enabled,
    emergency_stop: settings.emergency_stop,
  };
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
