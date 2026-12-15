"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { NotificationBell } from "@/features/notifications";
import { baseRequest } from "@/services/api";

interface SafetyStatus {
  safety_mode: "READ_ONLY" | "DRY_RUN" | "LIVE";
  emergency_stop: boolean;
  database: { connected: boolean | null };
}

const navigation = [
  { href: "/ads", label: "Ads & Insights" },
  { href: "/ai-agent", label: "AI Agent" },
  { href: "/info", label: "App Info" },
  { href: "/settings", label: "Settings" },
];

export function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [status, setStatus] = useState<SafetyStatus | null>(null);
  const [apiOnline, setApiOnline] = useState(false);

  useEffect(() => {
    let active = true;
    async function refreshStatus() {
      try {
        await baseRequest<{ status: string }>("/api/health");
        const value = await baseRequest<SafetyStatus>("/api/status");
        if (active) {
          setStatus(value);
          setApiOnline(true);
        }
      } catch {
        if (active) setApiOnline(false);
      }
    }
    void refreshStatus();
    const interval = window.setInterval(() => void refreshStatus(), 15000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);

  async function activateEmergencyStop() {
    if (status?.emergency_stop) return;
    try {
      const value = await baseRequest<{ emergency_stop: boolean; safety_mode: "READ_ONLY" }>("/api/emergency-stop", { method: "POST" });
      setStatus((previous) => previous ? { ...previous, ...value } : null);
    } catch {
      // The shared trace notification presents the structured API error.
    }
  }

  const mode = status?.safety_mode ?? "READ_ONLY";
  const emergencyActive = status?.emergency_stop ?? false;

  return (
    <div className="app-frame">
      <header className="top-frame">
        <div className="brand-line">
          <Link className="brand" href="/ads">META<span>LAB</span></Link>
          <span className="brand-caption">Performance workspace</span>
        </div>
        <div className="safety-bar" aria-label="Safety status">
          <span className={`mode-pill mode-${mode.toLowerCase()}`}>{mode.replace("_", "-")}</span>
          <span className={`api-indicator ${apiOnline ? "online" : "offline"}`}><span className="status-dot" />API {apiOnline ? "Connected" : "Unavailable"}</span>
          <span className={`db-indicator ${status?.database.connected ? "online" : "offline"}`}><span className="status-dot" />DB {status?.database.connected ? "Connected" : "Unavailable"}</span>
          <button className={`stop-button ${emergencyActive ? "active" : ""}`} type="button" onClick={() => void activateEmergencyStop()} disabled={emergencyActive}>{emergencyActive ? "Emergency Stop Active" : "Emergency Stop"}</button>
          <NotificationBell />
        </div>
      </header>
      <div className="shell-body">
        <aside className="sidebar">
          <p className="nav-heading">WORKSPACE</p>
          <nav aria-label="Main navigation">
            {navigation.map((item) => <Link key={item.href} className={`nav-link ${pathname === item.href ? "active" : ""}`} href={item.href}><span className="nav-mark" />{item.label}</Link>)}
          </nav>
          <div className="sidebar-foot"><span className="safe-mark">✓</span><div><strong>Protected by default</strong><small>Meta writes are guarded</small></div></div>
        </aside>
        <main className="main-content">{children}</main>
      </div>
    </div>
  );
}
