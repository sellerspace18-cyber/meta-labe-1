"use client";

import type { CSSProperties, ReactNode } from "react";
import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { NotificationBell } from "@/features/notifications";
import { useAuth } from "@/features/auth/AuthProvider";
import { navigation } from "@/config/navigation";
import { Icon } from "@/components/ui";

export function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, loading: authLoading, logout } = useAuth();
  const [actionError, setActionError] = useState("");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() =>
    typeof window !== "undefined" && window.localStorage.getItem("meta-lab-sidebar-collapsed") === "true",
  );
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [highContrast, setHighContrast] = useState(() =>
    typeof window !== "undefined" && window.localStorage.getItem("meta-lab-high-contrast") === "true",
  );

  useEffect(() => {
    document.documentElement.dataset.contrast = highContrast ? "high" : "normal";
    window.localStorage.setItem("meta-lab-high-contrast", String(highContrast));
  }, [highContrast]);

  useEffect(() => {
    window.localStorage.setItem("meta-lab-sidebar-collapsed", String(sidebarCollapsed));
  }, [sidebarCollapsed]);

  const currentNav = navigation.find((item) =>
    pathname === item.href || Boolean(item.children?.some((child) => child.href === pathname)),
  );
  const currentChild = currentNav?.children?.find((child) => child.href === pathname);
  const pageTitle = currentChild?.label ?? currentNav?.label ?? (pathname === "/admin" ? "Admin & System" : "Workspace");

  const navItems = navigation.filter((item) => item.enabled);

  if (pathname === "/login") return <>{children}</>;
  if (authLoading) return <main className="auth-loading">Checking your session…</main>;

  return (
    <div className={`app-frame ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      {drawerOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="Close navigation"
          onClick={() => setDrawerOpen(false)}
        />
      )}
      <aside className={`sidebar ${drawerOpen ? "drawer-open" : ""}`} aria-label="Primary navigation">
        <div className="sidebar-brand-row">
          <Link className="brand" href="/" aria-label="Meta Lab home">
            <span className="brand-mark">M</span>
            <span className="brand-label">META LAB</span>
          </Link>
          <button
            className="icon-button sidebar-toggle"
            type="button"
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-pressed={!sidebarCollapsed}
            onClick={() => setSidebarCollapsed((value) => !value)}
          >
            <Icon name={sidebarCollapsed ? "angles-right" : "angles-left"} />
          </button>
        </div>
        <nav className="sidebar-nav">
          {navItems.map((item) => {
            const active = pathname === item.href || Boolean(item.children?.some((child) => child.href === pathname));
            return (
              <div className="sidebar-nav-group" key={item.id}>
                <Link
                  className={`sidebar-link ${active ? "active" : ""}`}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  data-tooltip={item.label}
                  onClick={() => setDrawerOpen(false)}
                  style={{ "--module-accent": item.accent ?? "#4F46E5" } as CSSProperties}
                >
                  <span className="sidebar-icon"><Icon name={item.iconKey} type={item.iconKey === "whatsapp" ? "brands" : "solid"} /></span>
                  <span className="sidebar-label">{item.label}</span>
                </Link>
                {!sidebarCollapsed && item.children && (
                  <div className="sidebar-children">
                    {item.children.map((child) => (
                      <Link
                        className={`sidebar-child ${pathname === child.href ? "active" : ""}`}
                        href={child.href}
                        key={child.id}
                        aria-current={pathname === child.href ? "page" : undefined}
                        onClick={() => setDrawerOpen(false)}
                      >
                        {child.label}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          {user?.role === "ADMIN" && (
            <Link
              className={`sidebar-link ${pathname === "/admin" ? "active" : ""}`}
              href="/admin"
              aria-current={pathname === "/admin" ? "page" : undefined}
              data-tooltip="Admin & System"
              onClick={() => setDrawerOpen(false)}
            >
              <span className="sidebar-icon"><Icon name="sliders" /></span>
              <span className="sidebar-label">Admin &amp; System</span>
            </Link>
          )}
        </nav>
      </aside>
      <header className="minimal-header">
        <div className="header-leading">
          <button
            className="icon-button mobile-menu-button"
            type="button"
            aria-label="Open navigation"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen(true)}
          >
            <Icon name="bars" />
          </button>
          <button
            className="icon-button desktop-collapse-button"
            type="button"
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setSidebarCollapsed((value) => !value)}
          >
            <Icon name={sidebarCollapsed ? "angles-right" : "angles-left"} />
          </button>
          <div className="current-page"><span>Current page</span><strong>{pageTitle}</strong></div>
        </div>
        <div className="header-controls">
          <button
            className="contrast-toggle"
            type="button"
            aria-pressed={highContrast}
            onClick={() => setHighContrast((value) => !value)}
          >
            <Icon name="circle-half-stroke" />
            <span>Contrast</span>
          </button>
          {user && (
            <div className="session-user" aria-label="Signed-in user">
              <span>{user.username}</span>
              <button
                className="icon-button logout-button"
                type="button"
                aria-label="Logout"
                title="Logout"
                onClick={() => void logout().catch((error: unknown) => {
                  setActionError(error instanceof Error ? error.message : "Logout failed.");
                })}
              >
                <Icon name="right-from-bracket" />
              </button>
            </div>
          )}
          <NotificationBell />
        </div>
      </header>
      <div className="shell-body">
        <main className={`main-content ${pathname === "/whatsapp-web" ? "main-content-wide" : ""}`}>
          {actionError && <p className="shell-error" role="alert">{actionError}</p>}
          {children}
        </main>
      </div>
    </div>
  );
}
