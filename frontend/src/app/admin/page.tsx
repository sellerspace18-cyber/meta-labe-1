"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/features/auth/AuthProvider";
import { SystemHealthFeature } from "@/features/ads-configuration/SystemHealthFeature";
import { baseRequest } from "@/services/api";
import { Icon } from "@/components/ui";

interface SafetyStatus {
  emergency_stop: boolean;
  database: { connected: boolean | null };
}

export default function AdminPage() {
  const router = useRouter();
  const { user, loading } = useAuth();
  const [status, setStatus] = useState<SafetyStatus | null>(null);
  const [actionError, setActionError] = useState("");
  const [apiOnline, setApiOnline] = useState(false);

  useEffect(() => {
    if (!loading && user?.role !== "ADMIN") router.replace("/");
  }, [loading, router, user?.role]);

  useEffect(() => {
    if (loading || user?.role !== "ADMIN") return;
    let active = true;
    async function refreshStatus() {
      try {
        await baseRequest<{ status: string }>("/api/health");
        if (active) setApiOnline(true);
      } catch {
        if (active) setApiOnline(false);
        return;
      }
      try {
        const value = await baseRequest<SafetyStatus>("/api/status");
        if (active) setStatus(value);
      } catch {
        if (active) setStatus(null);
      }
    }
    void refreshStatus();
    const interval = window.setInterval(() => void refreshStatus(), 20000);
    return () => { active = false; window.clearInterval(interval); };
  }, [loading, user?.role]);

  async function toggleEmergencyStop() {
    const active = status?.emergency_stop ?? false;
    if (active && !window.confirm("Deactivate Emergency Stop and allow Meta sync requests again?")) return;
    setActionError("");
    try {
      const value = active
        ? await baseRequest<{ emergency_stop: boolean }>("/api/settings", {
            method: "PUT",
            body: JSON.stringify({ emergency_stop: false }),
          })
        : await baseRequest<{ emergency_stop: boolean }>("/api/emergency-stop", { method: "POST" });
      setStatus((current) => current ? { ...current, ...value } : null);
    } catch (requestError) {
      setActionError(requestError instanceof Error ? requestError.message : "Emergency Stop could not be updated.");
    }
  }

  if (loading) return <main className="auth-loading">Checking permissions…</main>;
  if (user?.role !== "ADMIN") return null;
  const emergencyActive = status?.emergency_stop ?? false;
  return (
    <div className="admin-page">
      <section className="admin-control-strip" aria-label="Technical status">
        <div><span className="status-dot" /> Backend <strong>{apiOnline ? "Online" : "Offline"}</strong></div>
        <div><span className="status-dot" /> MySQL <strong>{status?.database.connected ? "Connected" : "Unavailable"}</strong></div>
        <button
          className={`button emergency-control ${emergencyActive ? "active" : ""}`}
          type="button"
          aria-pressed={emergencyActive}
          onClick={() => void toggleEmergencyStop()}
        >
          <Icon name="triangle-exclamation" />
          {emergencyActive ? "Emergency Stop active" : "Emergency Stop"}
        </button>
      </section>
      {actionError && <p className="shell-error" role="alert">{actionError}</p>}
      <SystemHealthFeature />
    </div>
  );
}
