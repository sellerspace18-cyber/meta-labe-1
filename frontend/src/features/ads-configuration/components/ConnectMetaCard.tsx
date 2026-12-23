"use client";

import { useEffect, useState } from "react";

import { metaConnectApi, type MetaAsset, type MetaDiscoveryResult } from "../api";
import styles from "./ConnectMetaCard.module.css";

type Choice = "facebook" | "token";
type SelectionKey =
  | "selected_business_ids"
  | "selected_ad_account_ids"
  | "selected_page_ids"
  | "selected_waba_ids";

const GROUPS: Array<{
  key: SelectionKey;
  resultKey: "businesses" | "ad_accounts" | "pages" | "whatsapp_accounts";
  label: string;
}> = [
  { key: "selected_business_ids", resultKey: "businesses", label: "Businesses" },
  { key: "selected_ad_account_ids", resultKey: "ad_accounts", label: "Ad Accounts" },
  { key: "selected_page_ids", resultKey: "pages", label: "Pages" },
  { key: "selected_waba_ids", resultKey: "whatsapp_accounts", label: "WhatsApp Business Accounts" },
];

type Selections = Record<SelectionKey, string[]>;

const EMPTY_SELECTIONS: Selections = {
  selected_business_ids: [],
  selected_ad_account_ids: [],
  selected_page_ids: [],
  selected_waba_ids: [],
};

export function ConnectMetaCard({ onSaved }: { onSaved: () => void | Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState<Choice>("facebook");
  const [oauthConfigured, setOauthConfigured] = useState<boolean | null>(null);
  const [accessToken, setAccessToken] = useState("");
  const [assets, setAssets] = useState<MetaDiscoveryResult | null>(null);
  const [selections, setSelections] = useState<Selections>(EMPTY_SELECTIONS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!open || choice !== "facebook") return;
    let active = true;
    metaConnectApi.oauthStatus()
      .then((result) => {
        if (!active) return;
        setOauthConfigured(result.configured);
      })
      .catch(() => {
        if (active) {
          setOauthConfigured(null);
          setError("Facebook sign-in setup could not be checked. Try again shortly.");
        }
      });
    return () => {
      active = false;
    };
  }, [open, choice]);

  function close() {
    setOpen(false);
    setAccessToken("");
    setAssets(null);
    setSelections(EMPTY_SELECTIONS);
    setError("");
    setNotice("");
  }

  async function continueWithFacebook() {
    setBusy(true);
    setError("");
    try {
      const result = await metaConnectApi.oauthStart();
      window.location.assign(result.auth_url);
    } catch (requestError) {
      setError(errorMessage(requestError, "Facebook sign-in could not be started."));
      setBusy(false);
    }
  }

  async function discover() {
    if (!accessToken.trim()) {
      setError("Enter your Meta access token to discover assets.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await metaConnectApi.discover(accessToken);
      setAssets(result);
      setSelections({
        selected_business_ids: result.businesses.map((item) => item.id),
        selected_ad_account_ids: result.ad_accounts.map((item) => item.id),
        selected_page_ids: result.pages.map((item) => item.id),
        selected_waba_ids: result.whatsapp_accounts.map((item) => item.id),
      });
    } catch (requestError) {
      setError(errorMessage(requestError, "Meta assets could not be discovered."));
      setAssets(null);
    } finally {
      setBusy(false);
    }
  }

  async function saveSelected() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await metaConnectApi.save({
        connection_name: "My Meta App",
        access_token: accessToken,
        ...selections,
      });
      setNotice(`${result.provider_name} is saved in Noyau Connections.`);
      await onSaved();
      setAccessToken("");
      setAssets(null);
      setSelections(EMPTY_SELECTIONS);
    } catch (requestError) {
      setError(errorMessage(requestError, "Selected Meta assets could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  function toggleSelection(key: SelectionKey, id: string) {
    setSelections((current) => ({
      ...current,
      [key]: current[key].includes(id)
        ? current[key].filter((selected) => selected !== id)
        : [...current[key], id],
    }));
  }

  return (
    <>
      <button className="button button-secondary" type="button" onClick={() => setOpen(true)}>
        Connect Meta
      </button>
      {open && (
        <div className={styles.backdrop} role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) close();
        }}>
          <section
            className={styles.dialog}
            role="dialog"
            aria-modal="true"
            aria-labelledby="connect-meta-title"
          >
            <header className={styles.header}>
              <div>
                <p className={styles.eyebrow}>NOYAU CONNECTION</p>
                <h2 id="connect-meta-title">Connect Meta</h2>
                <p>Bring your Meta assets into one secure Noyau connection.</p>
              </div>
              <button className="icon-button" type="button" aria-label="Close" onClick={close}>×</button>
            </header>

            <div className={styles.tabs} role="tablist" aria-label="Meta connection method">
              <button
                type="button"
                role="tab"
                aria-selected={choice === "facebook"}
                className={choice === "facebook" ? styles.activeTab : ""}
                onClick={() => { setChoice("facebook"); setError(""); }}
              >
                Continue with Facebook
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={choice === "token"}
                className={choice === "token" ? styles.activeTab : ""}
                onClick={() => { setChoice("token"); setError(""); }}
              >
                Paste One Meta Token
              </button>
            </div>

            {choice === "facebook" ? (
              <div className={styles.choicePanel}>
                <h3>Continue with Facebook</h3>
                <p>Recommended. Sign in with Meta and choose the assets you want to connect.</p>
                {oauthConfigured === false ? (
                  <p className={styles.setupNote}>
                    Add App ID and App Secret inside
                    <br />
                    Noyau Connections (Meta App → Advanced).
                    <br />
                    Meta Development Mode requires Testers/Admins.
                  </p>
                ) : (
                  <button
                    className="button button-primary"
                    type="button"
                    disabled={oauthConfigured !== true || busy}
                    onClick={() => void continueWithFacebook()}
                  >
                    {busy ? "Opening Facebook..." : "Continue with Facebook"}
                  </button>
                )}
              </div>
            ) : (
              <div className={styles.choicePanel}>
                <h3>Paste One Meta Token</h3>
                <p>Your token is sent securely to the server and is never shown back.</p>
                <label className="field">
                  <span>Access Token</span>
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={accessToken}
                    onChange={(event) => setAccessToken(event.target.value)}
                    placeholder="Paste your Meta access token"
                    spellCheck={false}
                  />
                </label>
                <button className="button button-primary" type="button" disabled={busy} onClick={() => void discover()}>
                  {busy ? "Discovering..." : "Discover My Meta Assets"}
                </button>

                {assets && (
                  <div className={styles.results}>
                    <section className={styles.assetGroup}>
                      <h4>Profile</h4>
                      <p className={styles.profile}>
                        {assets.profile?.name || "Profile detected"}
                        {assets.profile?.id ? ` · ${assets.profile.id}` : ""}
                        <span>Auto-detected</span>
                      </p>
                    </section>
                    {GROUPS.map((group) => (
                      <AssetGroup
                        key={group.key}
                        label={group.label}
                        assets={assets[group.resultKey]}
                        checkedIds={selections[group.key]}
                        onToggle={(id) => toggleSelection(group.key, id)}
                        note={group.resultKey === "pages"
                          ? "Page tokens are handled automatically in the background."
                          : undefined}
                      />
                    ))}
                    {assets.warnings.length > 0 && (
                      <ul className={styles.warnings} aria-label="Discovery warnings">
                        {assets.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                      </ul>
                    )}
                    <button className="button button-primary" type="button" disabled={busy} onClick={() => void saveSelected()}>
                      {busy ? "Saving..." : "Save Selected Assets"}
                    </button>
                  </div>
                )}
              </div>
            )}

            {error && <p className={styles.error} role="alert">{error}</p>}
            {notice && <p className={styles.notice} role="status">{notice}</p>}
          </section>
        </div>
      )}
    </>
  );
}

function AssetGroup({
  label,
  assets,
  checkedIds,
  onToggle,
  note,
}: {
  label: string;
  assets: MetaAsset[];
  checkedIds: string[];
  onToggle: (id: string) => void;
  note?: string;
}) {
  return (
    <section className={styles.assetGroup}>
      <h4>{label}</h4>
      {note && <p className={styles.groupNote}>{note}</p>}
      {assets.length ? assets.map((asset) => (
        <label className={styles.asset} key={asset.id}>
          <input
            type="checkbox"
            checked={checkedIds.includes(asset.id)}
            onChange={() => onToggle(asset.id)}
          />
          <span>
            <strong>{asset.name || asset.id}</strong>
            <small>{asset.id}{asset.account_id ? ` · ${asset.account_id}` : ""}</small>
          </span>
        </label>
      )) : <p className={styles.empty}>No assets found.</p>}
    </section>
  );
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}
