"use client";

import { useCallback, useEffect, useState } from "react";

import { baseRequest } from "@/services/api";
import { AskAIButton, CollapsibleSection, EmptyState, ErrorMessage, Icon, LoadingSkeleton, NeumorphicModal, PageHeading, Panel, SubpageTabs, useToast } from "@/components/ui";

interface SystemHealth {
  status: string;
  mysql: { connected: boolean };
  wa_bridge: { reachable: boolean };
  gateway_circuits: Array<{ provider_key: string; circuit_open: boolean; consecutive_failures: number }>;
  unresolved_errors: Record<string, number>;
}

interface SystemError {
  id: number;
  request_id: string | null;
  service_name: string;
  operation: string;
  error_type: string;
  error_message: string;
  severity: string;
  resolved: boolean;
  created_at: string;
}

const serviceIcon = (service: string) => {
  if (service.includes("database")) return "database";
  if (service.includes("whatsapp")) return "comments";
  if (service.includes("meta")) return "bullhorn";
  if (service.includes("deepseek")) return "brain";
  return "server";
};

function HealthBadge({ healthy, label }: { healthy: boolean; label: string }) {
  return (
    <span className={`health-badge ${healthy ? "is-healthy" : "is-degraded"}`}>
      <Icon name={healthy ? "circle-check" : "circle-exclamation"} />
      {label}
    </span>
  );
}

export function SystemHealthFeature() {
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [errors, setErrors] = useState<SystemError[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [selectedError, setSelectedError] = useState<SystemError | null>(null);
  const toast = useToast();

  const refresh = useCallback(async (quiet = false) => {
    if (quiet) setRefreshing(true);
    else setLoading(true);
    setError("");
    try {
      const [healthResult, errorsResult] = await Promise.all([
        baseRequest<SystemHealth>("/api/system/health"),
        baseRequest<{ errors: SystemError[] }>("/api/system/errors?resolved=false&limit=100"),
      ]);
      setHealth(healthResult);
      setErrors(errorsResult.errors);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "System health could not be loaded.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(() => refresh());
  }, [refresh]);

  async function resolveError(item: SystemError) {
    try {
      await baseRequest<{ id: number; resolved: boolean }>(`/api/system/errors/${item.id}/resolve`, { method: "POST" });
      setErrors((current) => current.filter((entry) => entry.id !== item.id));
      setHealth((current) => {
        if (!current || typeof current.unresolved_errors[item.service_name] !== "number") return current;
        return {
          ...current,
          unresolved_errors: {
            ...current.unresolved_errors,
            [item.service_name]: Math.max(0, current.unresolved_errors[item.service_name] - 1),
          },
        };
      });
      setSelectedError(null);
      toast.success("Error marked as resolved.");
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The error could not be resolved.";
      setError(message);
      toast.error(message);
    }
  }

  const errorCounts = health?.unresolved_errors ?? {};

  return (
    <>
      <PageHeading eyebrow="NOYAU CONTROL CENTER" title="System Health & Errors" description="Review service availability and investigate unresolved operational errors." />
      <SubpageTabs tabs={[
        { label: "Providers", href: "/ads-configuration", icon: "plug" },
        { label: "Variables & Keys", href: "/ads-configuration/variables", icon: "key" },
        { label: "Traffic & Shield", href: "/ads-configuration/traffic", icon: "shield-halved" },
        { label: "System Health", href: "/ads-configuration/health", icon: "heart-pulse" },
      ]} />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <Panel
        title="Service status"
        description="Live status returned by the system health endpoint."
        action={<button className="button button-secondary" type="button" disabled={refreshing} onClick={() => void refresh(true)}><Icon name={refreshing ? "spinner" : "rotate"} className={refreshing ? "fa-spin" : ""} /> Refresh</button>}
      >
        {loading ? <LoadingSkeleton rows={3} /> : health ? (
          <div className="health-services">
            <article className="health-service-card">
              <span className="health-service-icon"><Icon name="server" /></span>
              <div><strong>Application</strong><small>Core service availability</small></div>
              <HealthBadge healthy={health.status === "ok"} label={health.status === "ok" ? "Healthy" : "Degraded"} />
            </article>
            <article className="health-service-card">
              <span className="health-service-icon"><Icon name="database" /></span>
              <div><strong>MySQL</strong><small>Database connection</small></div>
              <HealthBadge healthy={health.mysql.connected} label={health.mysql.connected ? "Connected" : "Unavailable"} />
            </article>
            <article className="health-service-card">
              <span className="health-service-icon"><Icon name="comments" /></span>
              <div><strong>WhatsApp bridge</strong><small>Bridge reachability</small></div>
              <HealthBadge healthy={health.wa_bridge.reachable} label={health.wa_bridge.reachable ? "Reachable" : "Unavailable"} />
            </article>
            {health.gateway_circuits.map((circuit) => (
              <article className="health-service-card" key={circuit.provider_key}>
                <span className="health-service-icon"><Icon name="shield-halved" /></span>
                <div><strong>{circuit.provider_key}</strong><small>{circuit.consecutive_failures} consecutive failures</small></div>
                <HealthBadge healthy={!circuit.circuit_open} label={circuit.circuit_open ? "Circuit open" : "Healthy"} />
              </article>
            ))}
          </div>
        ) : <EmptyState>Health data is not available.</EmptyState>}
      </Panel>
      <CollapsibleSection title="Unresolved errors" description="Inspect the full error context before resolving an item.">
        {loading ? <LoadingSkeleton rows={4} /> : errors.length ? (
          <div className="table-wrap">
            <table className="noyau-data-table">
              <thead><tr><th>Service</th><th>Operation</th><th>Error type</th><th>Severity</th><th>Occurrences</th><th>Reported</th><th>Details</th></tr></thead>
              <tbody>
                {errors.map((item) => (
                  <tr key={item.id}>
                    <td><Icon name={serviceIcon(item.service_name)} /> {item.service_name}</td>
                    <td>{item.operation || "—"}</td>
                    <td>{item.error_type || "—"}</td>
                    <td><span className={`status-tag ${item.severity.toLowerCase() === "critical" ? "status-failed" : "status-warning"}`}><Icon name={item.severity.toLowerCase() === "critical" ? "circle-exclamation" : "triangle-exclamation"} /> {item.severity}</span></td>
                    <td>{errorCounts[item.service_name] ?? "—"}</td>
                    <td>{item.created_at ? new Date(item.created_at).toLocaleString() : "—"}</td>
                    <td>
                      <button className="text-button" type="button" onClick={() => setSelectedError(item)}><Icon name="arrow-up-right-from-square" /> Inspect</button>
                      <AskAIButton
                        scope="system_error"
                        title={`Explain error · ${item.service_name}`}
                        buttonLabel="Explain with AI"
                        data={{
                          service_name: item.service_name,
                          operation: item.operation,
                          error_type: item.error_type,
                          error_message: item.error_message,
                          severity: item.severity,
                          created_at: item.created_at,
                        }}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState>No unresolved errors were returned.</EmptyState>}
      </CollapsibleSection>
      {selectedError && (
        <NeumorphicModal
          title="Error details"
          description={`${selectedError.service_name} · ${selectedError.error_type}`}
          onClose={() => setSelectedError(null)}
        >
          <div className="detail-list">
            <p>{selectedError.error_message || "No error message was provided."}</p>
            <dl>
              <div><dt>Service</dt><dd>{selectedError.service_name}</dd></div>
              <div><dt>Operation</dt><dd>{selectedError.operation || "—"}</dd></div>
              <div><dt>Error type</dt><dd>{selectedError.error_type || "—"}</dd></div>
              <div><dt>Severity</dt><dd>{selectedError.severity || "—"}</dd></div>
              <div><dt>Request ID</dt><dd>{selectedError.request_id || "—"}</dd></div>
              <div><dt>Reported</dt><dd>{selectedError.created_at || "—"}</dd></div>
            </dl>
            <button className="button button-primary" type="button" onClick={() => void resolveError(selectedError)}><Icon name="check" /> Resolve error</button>
          </div>
        </NeumorphicModal>
      )}
    </>
  );
}
