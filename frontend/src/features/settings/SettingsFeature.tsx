"use client";

import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { authApi } from "@/features/auth/api";
import { useAuth } from "@/features/auth/AuthProvider";
import type { ManagedUser } from "@/features/auth/types";
import { settingsApi } from "./api";
import type { Account, SettingsData } from "./types";

type SettingsDraft = Pick<
  SettingsData,
  "auto_sync_enabled" | "auto_sync_interval_minutes" | "sandbox_ads_enabled" | "emergency_stop"
>;

export function SettingsFeature() {
  const { user, updateUser } = useAuth();
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [draft, setDraft] = useState<SettingsDraft | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountDraft, setAccountDraft] = useState<Record<string, boolean>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [credentialsUsername, setCredentialsUsername] = useState(user?.username ?? "");
  const [credentialsPassword, setCredentialsPassword] = useState("");
  const [managedUsers, setManagedUsers] = useState<ManagedUser[]>([]);
  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [accessError, setAccessError] = useState("");
  const [accessNotice, setAccessNotice] = useState("");
  const [accessSaving, setAccessSaving] = useState(false);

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

  useEffect(() => {
    if (user?.role !== "ADMIN") return;
    let active = true;
    authApi.users()
      .then((result) => {
        if (active) setManagedUsers(result.users);
      })
      .catch((requestError: unknown) => {
        if (active) setAccessError(messageFor(requestError, "User list could not be loaded."));
      });
    return () => {
      active = false;
    };
  }, [user?.role]);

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

  async function saveCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user) return;
    setAccessSaving(true);
    setAccessError("");
    setAccessNotice("");
    try {
      const updated = await authApi.updateCredentials({
        username: credentialsUsername.trim(),
        ...(credentialsPassword ? { password: credentialsPassword } : {}),
      });
      updateUser(updated);
      setCredentialsUsername(updated.username);
      setCredentialsPassword("");
      setAccessNotice("Your credentials have been updated.");
    } catch (requestError) {
      setAccessError(messageFor(requestError, "Credentials could not be updated."));
    } finally {
      setAccessSaving(false);
    }
  }

  async function addUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAccessSaving(true);
    setAccessError("");
    setAccessNotice("");
    try {
      const created = await authApi.createUser(newUsername.trim(), newPassword);
      setManagedUsers((current) => [...current, created]);
      setNewUsername("");
      setNewPassword("");
      setAccessNotice(`User ${created.username} was added.`);
    } catch (requestError) {
      setAccessError(messageFor(requestError, "User could not be created."));
    } finally {
      setAccessSaving(false);
    }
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
      <Panel title="User & Access Management">
        {accessError && <ErrorMessage>{accessError}</ErrorMessage>}
        {accessNotice && <p className="success-message" role="status">{accessNotice}</p>}
        <form className="access-form" onSubmit={(event) => void saveCredentials(event)}>
          <label className="field">
            <span>Username</span>
            <input
              autoComplete="username"
              minLength={1}
              maxLength={64}
              required
              value={credentialsUsername}
              onChange={(event) => setCredentialsUsername(event.target.value)}
            />
          </label>
          <label className="field">
            <span>New password <small>(leave blank to keep current)</small></span>
            <input
              autoComplete="new-password"
              minLength={8}
              type="password"
              value={credentialsPassword}
              onChange={(event) => setCredentialsPassword(event.target.value)}
            />
          </label>
          <button className="button button-primary" type="submit" disabled={accessSaving}>
            {accessSaving ? "Saving…" : "Confirm & Save"}
          </button>
        </form>

        {user?.role === "ADMIN" && (
          <div className="user-management">
            <h3>Admin user management</h3>
            <form className="access-form" onSubmit={(event) => void addUser(event)}>
              <label className="field">
                <span>New username</span>
                <input
                  autoComplete="off"
                  maxLength={64}
                  minLength={1}
                  required
                  value={newUsername}
                  onChange={(event) => setNewUsername(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Temporary password</span>
                <input
                  autoComplete="new-password"
                  minLength={8}
                  required
                  type="password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                />
              </label>
              <button className="button button-secondary" type="submit" disabled={accessSaving}>
                Add User
              </button>
            </form>
            <div className="user-list" aria-label="Users">
              {managedUsers.length ? managedUsers.map((managedUser) => (
                <div className="user-row" key={managedUser.id}>
                  <div><strong>{managedUser.username}</strong><small>User ID {managedUser.id}</small></div>
                  <span className="role-badge">{managedUser.role}</span>
                </div>
              )) : <EmptyState>No users are available.</EmptyState>}
            </div>
          </div>
        )}
      </Panel>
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
