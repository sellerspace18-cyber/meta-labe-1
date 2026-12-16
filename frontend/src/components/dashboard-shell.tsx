"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { NotificationBell } from "@/features/notifications";
import { useAuth } from "@/features/auth/AuthProvider";
import { baseRequest } from "@/services/api";

interface SafetyStatus {
  emergency_stop: boolean;
  database: { connected: boolean | null };
}

const navigation = [
  { href: "/ads", label: "Ads & Compare" },
  { href: "/ads-configuration", label: "Noyau / Connections" },
  { href: "/messaging", label: "Messaging" },
  { href: "/whatsapp-web", label: "WhatsApp Web" },
  { href: "/pages", label: "Pages" },
  { href: "/sandbox", label: "Sandbox Ads" },
  { href: "/ai-agent", label: "AI Agent" },
  { href: "/settings", label: "Settings" },
];

export function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, loading: authLoading, logout } = useAuth();
  const [status, setStatus] = useState<SafetyStatus | null>(null);
  const [apiOnline, setApiOnline] = useState(false);
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    if (pathname === "/login" || authLoading) return;
    let active = true;
    async function refreshStatus() {
      try {
        await baseRequest<{ status: string }>("/api/health");
        if (active) setApiOnline(true);
      } catch {
        if (active) {
          setApiOnline(false);
          setStatus(null);
        }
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
    const interval = window.setInterval(() => {
      if (active) void refreshStatus();
    }, 20000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [authLoading, pathname]);

  if (pathname === "/login") return <>{children}</>;
  if (authLoading) return <main className="auth-loading">Checking your session…</main>;

  async function toggleEmergencyStop() {
    const currentlyActive = status?.emergency_stop ?? false;
    if (currentlyActive && !window.confirm("Deactivate Emergency Stop and allow Meta sync requests again?")) return;
    setActionError("");
    try {
      const value = currentlyActive
        ? await baseRequest<{ emergency_stop: boolean }>("/api/settings", {
          method: "PUT",
          body: JSON.stringify({ emergency_stop: false }),
        }, { successMessage: "Emergency Stop deactivated." })
        : await baseRequest<{ emergency_stop: boolean }>("/api/emergency-stop", {
          method: "POST",
        }, { successMessage: "Emergency Stop activated." });
      setStatus((previous) => previous ? { ...previous, ...value } : null);
    } catch (requestError) {
      setActionError(requestError instanceof Error ? requestError.message : "Emergency Stop could not be updated.");
    }
  }

  const emergencyActive = status?.emergency_stop ?? false;

  return (
    <div className="app-frame">
      <header className="top-frame">
        <div className="brand-line">
          <Link className="brand" href="/ads"><span className="brand-mark">M</span>META<span>LAB</span></Link>
          <span className="brand-caption">PERFORMANCE WORKSPACE</span>
        </div>
        <div className="safety-bar" aria-label="Safety status">
          <span className={`api-indicator ${apiOnline ? "online" : "offline"}`}><span className="status-dot" />Backend <strong>{apiOnline ? "Online" : "Offline"}</strong></span>
          <span className={`db-indicator ${status?.database.connected ? "online" : "offline"}`}><span className="status-dot" />MySQL <strong>{status?.database.connected ? "Connected" : "Unavailable"}</strong></span>
          {user && (
            <div className="session-user" aria-label="Signed-in user">
              <span>{user.username}</span>
              <span className="role-badge">{user.role}</span>
              <button
                className="button button-secondary logout-button"
                type="button"
                onClick={() => void logout().catch((error: unknown) => {
                  setActionError(error instanceof Error ? error.message : "Logout failed.");
                })}
              >
                Logout
              </button>
            </div>
          )}
          <button
            className={`stop-button ${emergencyActive ? "active" : ""}`}
            type="button"
            onClick={() => void toggleEmergencyStop()}
            aria-pressed={emergencyActive}
            title={emergencyActive ? "Click to deactivate Emergency Stop" : "Click to activate Emergency Stop"}
          >
            <span className="stop-indicator" />{emergencyActive ? "STOP ACTIVE" : "EMERGENCY STOP"}
          </button>
          <NotificationBell />
        </div>
      </header>
      <div className="shell-body">
        <aside className="sidebar">
          <p className="nav-heading">WORKSPACE</p>
          <nav aria-label="Main navigation">
            {navigation.map((item) => <Link key={item.href} className={`nav-link ${pathname === item.href ? "active" : ""}`} href={item.href}><span className="nav-mark" />{item.label}</Link>)}
          </nav>
          <div className="sidebar-foot"><span className="safe-mark">✓</span><div><strong>Protected by default</strong><small>Meta writes remain guarded</small></div></div>
        </aside>
        <main className="main-content">
          {actionError && <p className="shell-error" role="alert">{actionError}</p>}
          {children}
        </main>
      </div>
    </div>
  );
}
