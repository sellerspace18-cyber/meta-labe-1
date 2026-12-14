"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { api, SafetyStatus } from "@/services/api";

const navigation = [
  { href: "/ads", label: "Ads & Insights" },
  { href: "/settings", label: "Settings" },
];

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [status, setStatus] = useState<SafetyStatus | null>(null);
  const [apiOnline, setApiOnline] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    async function refreshStatus() {
      try {
        await api.health();
        const value = await api.status();
        if (active) {
          setStatus(value);
          setApiOnline(true);
        }
      } catch {
        if (active) setApiOnline(false);
      }
    }
    refreshStatus();
    const interval = window.setInterval(refreshStatus, 15000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);

  async function activateEmergencyStop() {
    try {
      const value = await api.emergencyStop();
      setStatus((previous) => previous ? { ...previous, ...value } : null);
      setNotice("Emergency stop is active. All write actions are blocked.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Emergency stop could not be activated.");
    }
  }

  const mode = status?.safety_mode ?? "READ_ONLY";
  const emergencyActive = status?.emergency_stop ?? false;

  return (
    <div className="app-frame">
      <header className="top-frame">
        <div className="brand-line">
          <Link className="brand" href="/">META<span>LAB</span></Link>
          <span className="brand-caption">Performance workspace</span>
        </div>
        <div className="safety-bar" aria-label="Safety status">
          <span className={`mode-pill mode-${mode.toLowerCase()}`}>{mode.replace("_", "-")}</span>
          <span className={`api-indicator ${apiOnline ? "online" : "offline"}`}>
            <span className="status-dot" /> API {apiOnline ? "Connected" : "Unavailable"}
          </span>
          <span className={`db-indicator ${status?.database.connected ? "online" : "offline"}`}>
            DB {status?.database.connected ? "Connected" : "Unavailable"}
          </span>
          <button
            className={`stop-button ${emergencyActive ? "active" : ""}`}
            type="button"
            onClick={activateEmergencyStop}
            disabled={emergencyActive}
          >
            {emergencyActive ? "Emergency Stop Active" : "Emergency Stop"}
          </button>
        </div>
      </header>
      <div className="shell-body">
        <aside className="sidebar">
          <p className="nav-heading">WORKSPACE</p>
          <nav aria-label="Main navigation">
            {navigation.map((item) => (
              <Link
                key={item.href}
                className={`nav-link ${pathname === item.href ? "active" : ""}`}
                href={item.href}
              >
                <span className="nav-mark" />{item.label}
              </Link>
            ))}
          </nav>
          <div className="sidebar-foot">
            <span className="safe-mark">✓</span>
            <div><strong>Protected by default</strong><small>Meta writes are guarded</small></div>
          </div>
        </aside>
        <main className="main-content">
          {notice && <button className="notice-banner" type="button" onClick={() => setNotice("")}>{notice}</button>}
          {children}
        </main>
      </div>
    </div>
  );
}
