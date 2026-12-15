"use client";

import { useEffect, useState } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { sandboxApi } from "./api";
import type { SafetyStatus, SandboxAdResult, SandboxStatus } from "./types";

export function SandboxFeature() {
  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [safety, setSafety] = useState<SafetyStatus | null>(null);
  const [result, setResult] = useState<SandboxAdResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([sandboxApi.status(), sandboxApi.safetyStatus()])
      .then(([sandboxStatus, safetyStatus]) => {
        if (!active) return;
        setSandbox(sandboxStatus);
        setSafety(safetyStatus);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Sandbox status could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function createAd() {
    setCreating(true);
    setError("");
    setResult(null);
    try {
      setResult(await sandboxApi.createAd());
    } catch (requestError) {
      setError(messageFor(requestError, "Sandbox test ad could not be created."));
    } finally {
      setCreating(false);
    }
  }

  const emergencyStop = safety?.emergency_stop ?? false;
  const disabledReason = emergencyStop
    ? "Emergency Stop is active. All Meta requests are blocked."
    : sandbox && !sandbox.sandbox_ads_enabled
      ? "Sandbox ad creation is disabled in Settings."
      : sandbox && !sandbox.token_configured
        ? "The sandbox token is not configured in the backend environment."
        : "";

  return (
    <>
      <PageHeading
        eyebrow="SAFE TEST ENVIRONMENT"
        title="Sandbox Ads"
        description="Create one paused test ad through the dedicated Meta sandbox integration."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {loading ? (
        <EmptyState>Checking Sandbox and safety status…</EmptyState>
      ) : (
        <>
          <div className="metrics-grid three-columns">
            <StatusCard label="Sandbox controls" value={sandbox?.sandbox_ads_enabled ? "Enabled" : "Disabled"} active={Boolean(sandbox?.sandbox_ads_enabled)} />
            <StatusCard label="Sandbox token" value={sandbox?.token_configured ? "Configured" : "Missing"} active={Boolean(sandbox?.token_configured)} />
            <StatusCard label="Emergency Stop" value={emergencyStop ? "Active" : "Off"} active={!emergencyStop} />
          </div>
          <Panel title="Create a test ad" action={<span className="status-tag">PAUSED ONLY</span>}>
            <p className="panel-copy">The backend creates a small test campaign, ad set, and creative with delivery paused. No ad fields are required for this server-defined test.</p>
            {disabledReason && <div className="notice-banner">{disabledReason}</div>}
            <div className="action-row">
              <button
                className="button button-primary"
                type="button"
                onClick={() => void createAd()}
                disabled={creating || Boolean(disabledReason)}
              >
                {creating ? "Creating…" : "Create Sandbox Ad"}
              </button>
              <span className="muted">Uses an enabled Sandbox connection when configured, otherwise the backend environment token; token values are never shown.</span>
            </div>
            {result && (
              <div className="result-card" role="status">
                <div><strong>Paused test ad created</strong><span>Creation completed successfully.</span></div>
                <dl>
                  <div><dt>Campaign</dt><dd>{result.campaign_id}</dd></div>
                  <div><dt>Ad set</dt><dd>{result.ad_set_id}</dd></div>
                  <div><dt>Creative</dt><dd>{result.creative_id}</dd></div>
                  <div><dt>Ad</dt><dd>{result.ad_id}</dd></div>
                </dl>
              </div>
            )}
          </Panel>
        </>
      )}
    </>
  );
}

function StatusCard({ label, value, active }: { label: string; value: string; active: boolean }) {
  return <article className="metric-card"><p>{label}</p><strong>{value}</strong><small className={active ? "configured" : "not-configured"}>{active ? "Ready" : "Requires attention"}</small></article>;
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
