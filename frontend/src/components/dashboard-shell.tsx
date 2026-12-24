"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { NotificationBell } from "@/features/notifications";
import { useAuth } from "@/features/auth/AuthProvider";
import { baseRequest } from "@/services/api";
import { navigation } from "@/config/navigation";
import { Icon } from "@/components/ui";

interface SafetyStatus {
  emergency_stop: boolean;
  database: { connected: boolean | null };
}

export function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, loading: authLoading, logout } = useAuth();
  const [status, setStatus] = useState<SafetyStatus | null>(null);
  const [apiOnline, setApiOnline] = useState(false);
  const [actionError, setActionError] = useState("");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [groupState, setGroupState] = useState<Record<string, boolean>>({});
  const currentPage = navigation.find((item) => item.href === pathname
    || item.children?.some((child) => child.href === pathname))?.children?.find((child) => child.href === pathname)?.label
    ?? navigation.find((item) => item.href === pathname)?.label
    ?? "Workspace";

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
      <header className="top-frame dashboard-header">
        <div className="brand-line">
          <Link className="brand" href="/meta-hierarchy/tree"><span className="brand-mark">M</span>META<span>LAB</span></Link>
          <span className="brand-caption">PERFORMANCE WORKSPACE</span>
          <span className="current-page-title">{currentPage}</span>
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
                <Icon name="right-from-bracket" /> Logout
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
            <Icon name="triangle-exclamation" /><span className="stop-indicator" />{emergencyActive ? "STOP ACTIVE" : "EMERGENCY STOP"}
          </button>
          <NotificationBell />
        </div>
      </header>
      <div className={`shell-body ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
        <aside className="sidebar">
          <button
            className="sidebar-toggle"
            type="button"
            aria-expanded={!sidebarCollapsed}
            aria-label={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
            onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
          >
            <Icon name={sidebarCollapsed ? "angles-right" : "angles-left"} />
            <span className="sidebar-toggle-label">{sidebarCollapsed ? "Expand" : "Collapse"}</span>
          </button>
          <p className="nav-heading">WORKSPACE</p>
          <nav aria-label="Main navigation">
            {navigation.filter((item) => item.enabled).map((item) => {
              const activeChild = item.children?.some((child) => child.enabled && child.href === pathname);
              const active = pathname === item.href || Boolean(activeChild);
              const expanded = groupState[item.id] ?? active;
              return (
                <div className="nav-group" key={item.id}>
                  <div className="nav-group-heading">
                    <Link className={`nav-link ${active ? "active" : ""}`} href={item.href} title={sidebarCollapsed ? item.label : undefined} aria-current={pathname === item.href ? "page" : undefined}>
                      <Icon name={item.iconKey} type={item.iconKey === "whatsapp" ? "brands" : "solid"} />
                      <span className="nav-link-label">{item.label}</span>
                    </Link>
                    {item.children?.length && !sidebarCollapsed ? (
                      <button
                        className="nav-group-toggle"
                        type="button"
                        aria-label={`${expanded ? "Collapse" : "Expand"} ${item.label}`}
                        aria-expanded={expanded}
                        onClick={() => setGroupState((current) => ({ ...current, [item.id]: !expanded }))}
                      >
                        <Icon name={expanded ? "chevron-up" : "chevron-down"} />
                      </button>
                    ) : null}
                  </div>
                  {item.children?.length && expanded && !sidebarCollapsed && (
                    <div className="nav-subgroup">
                      {item.children.filter((child) => child.enabled).map((child) => (
                        <Link className={`nav-link nav-link-child ${pathname === child.href ? "active" : ""}`} href={child.href} key={child.id} aria-current={pathname === child.href ? "page" : undefined}>
                          <Icon name={child.iconKey} type={child.iconKey === "whatsapp" ? "brands" : "solid"} />
                          <span className="nav-link-label">{child.label}</span>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </nav>
          <div className="sidebar-foot"><span className="safe-mark"><Icon name="shield-halved" /></span><div><strong>Protected by default</strong><small>Meta writes remain guarded</small></div></div>
        </aside>
        <main className="main-content">
          {actionError && <p className="shell-error" role="alert">{actionError}</p>}
          {children}
        </main>
      </div>
    </div>
  );
}
