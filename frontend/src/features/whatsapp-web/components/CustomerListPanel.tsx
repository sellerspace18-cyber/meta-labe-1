"use client";

import { EmptyState, Panel } from "@/components/ui";
import { PanelLeftClose, PanelLeftOpen, RefreshCw, Smartphone } from "lucide-react";
import styles from "../WhatsAppWebFeature.module.css";
import type { WhatsAppCustomer, WhatsAppSession } from "../types";

interface CustomerListPanelProps {
  sessions: WhatsAppSession[];
  sessionFilterId: string | null;
  sessionColors: Record<string, string>;
  customers: WhatsAppCustomer[];
  selectedPhone: string;
  selectedSessionId: string;
  loading: boolean;
  working: string;
  onSelectCustomer: (sessionId: string, phoneNumber: string) => void;
  onFilterSession: (sessionId: string | null) => void;
  onRefresh: () => void;
  collapsed: boolean;
  onToggleCollapsed: () => void;
}

function formatPhone(value: string) {
  const digits = value.replace(/\D/g, "");
  return digits ? `+${digits}` : value;
}

function formatTimestamp(value: string | null | undefined) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] || "?").concat(parts.length > 1 ? parts[parts.length - 1]?.[0] || "" : "").toUpperCase();
}

export function CustomerListPanel({
  sessions,
  sessionFilterId,
  sessionColors,
  customers,
  selectedPhone,
  selectedSessionId,
  loading,
  working,
  onSelectCustomer,
  onFilterSession,
  onRefresh,
  collapsed,
  onToggleCollapsed,
}: CustomerListPanelProps) {
  function CustomerAvatar({ customer, color }: { customer: WhatsAppCustomer; color: string }) {
    const name = customer.display_name || customer.extracted_name || formatPhone(customer.phone_number);
    return (
      <span className={styles.customerAvatar} style={{ background: `color-mix(in srgb, ${color} 20%, #fff)`, borderColor: color }}>
        {customer.avatar_url
          ? <img src={customer.avatar_url} alt="" onError={(event) => { event.currentTarget.style.display = "none"; }} />
          : null}
        <span>{initials(name)}</span>
      </span>
    );
  }
  return (
    <Panel
      title="Conversations"
      action={
        <div className={styles.paneActions}>
          <button
            className="button button-secondary"
            type="button"
            disabled={!sessions.length || working === "customers"}
            onClick={onRefresh}
          >
            {working === "customers" ? "Refreshing…" : <><RefreshCw size={14} /> Refresh</>}
          </button>
          <button
            className={styles.iconButton}
            type="button"
            title={collapsed ? "Expand conversations" : "Collapse conversations"}
            aria-label={collapsed ? "Expand conversations" : "Collapse conversations"}
            onClick={onToggleCollapsed}
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>
      }
    >
      {loading ? (
        <EmptyState>Loading stored customer profiles…</EmptyState>
      ) : !sessions.length ? (
        <EmptyState>Select a session to load its customers.</EmptyState>
      ) : (
        <>
          <div className={styles.numberFilters} aria-label="Filter conversations by WhatsApp number">
            <button
              className={`${styles.numberFilter} ${sessionFilterId === null ? styles.selectedNumberFilter : ""}`}
              type="button"
              aria-pressed={sessionFilterId === null}
              onClick={() => onFilterSession(null)}
            >
              <Smartphone size={12} />
              All Numbers
            </button>
            {sessions.map((session) => {
              const label = session.display_name || session.phone_number || session.session_id;
              const color = sessionColors[session.session_id];
              return (
                <button
                  className={`${styles.numberFilter} ${sessionFilterId === session.session_id ? styles.selectedNumberFilter : ""}`}
                  key={session.session_id}
                  type="button"
                  aria-pressed={sessionFilterId === session.session_id}
                  onClick={() => onFilterSession(session.session_id)}
                >
                  <span className={styles.sessionColorDot} style={{ backgroundColor: color }} aria-hidden="true" />
                  {label}
                </button>
              );
            })}
          </div>
          {customers.length === 0 ? (
            <EmptyState>
              {sessionFilterId === null
                ? "No stored customer profiles across your numbers yet."
                : "No stored customer profiles for this number yet."}
            </EmptyState>
          ) : (
            <div className={styles.customerList}>
              {sessionFilterId === null && sessions.map((session) => {
                const grouped = customers.filter((customer) => customer.session_id === session.session_id);
                if (!grouped.length) return null;
                const color = sessionColors[session.session_id];
                const label = session.display_name || session.phone_number || session.session_id;
                return (
                  <div className={styles.sessionGroup} key={session.session_id}>
                    <div className={styles.sessionGroupHeader} style={{ background: `color-mix(in srgb, ${color} 16%, #fff)` }}>
                      <span className={styles.sessionColorDot} style={{ backgroundColor: color }} aria-hidden="true" />
                      <strong>{label}</strong>
                      <span>{grouped.length} conversations</span>
                    </div>
                    {grouped.map((customer) => {
                      const selected = selectedSessionId === customer.session_id
                        && selectedPhone === customer.phone_number;
                      const name = customer.display_name || customer.extracted_name || formatPhone(customer.phone_number);
                      const preview = customer.last_message_preview || "";
                      return (
                        <button
                          className={`${styles.customerButton} ${selected ? styles.selectedCustomer : ""}`}
                          key={`${customer.session_id}:${customer.phone_number}`}
                          type="button"
                          aria-current={selected ? "true" : undefined}
                          style={{
                            borderLeftColor: color,
                            background: selected
                              ? `color-mix(in srgb, ${color} 24%, #fff)`
                              : `color-mix(in srgb, ${color} 12%, #fff)`,
                          }}
                          onClick={() => onSelectCustomer(customer.session_id, customer.phone_number)}
                        >
                          <CustomerAvatar customer={customer} color={color} />
                          <span className={styles.customerContent}>
                            <span className={styles.customerTop}>
                              <strong>{name}</strong>
                              <time>{formatTimestamp(customer.last_message_at)}</time>
                            </span>
                            <span className={styles.customerPhone}>{formatPhone(customer.phone_number)}</span>
                            {preview && <span className={styles.customerPreview}>{preview}</span>}
                            {(customer.unread_count ?? 0) > 0 && (
                              <span className={styles.unreadBadge}>{customer.unread_count}</span>
                            )}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                );
              })}
              {sessionFilterId !== null && customers.map((customer) => {
                const color = sessionColors[customer.session_id];
                const label = sessions.find((session) => session.session_id === customer.session_id);
                const selected = selectedSessionId === customer.session_id
                  && selectedPhone === customer.phone_number;
                const name = customer.display_name || customer.extracted_name || formatPhone(customer.phone_number);
                const preview = customer.last_message_preview || "";
                return (
                  <button
                    className={`${styles.customerButton} ${selected ? styles.selectedCustomer : ""}`}
                    key={`${customer.session_id}:${customer.phone_number}`}
                    type="button"
                    aria-current={selected ? "true" : undefined}
                    style={{
                      borderLeftColor: color,
                      background: selected
                        ? `color-mix(in srgb, ${color} 24%, #fff)`
                        : `color-mix(in srgb, ${color} 12%, #fff)`,
                    }}
                    onClick={() => onSelectCustomer(customer.session_id, customer.phone_number)}
                  >
                    <CustomerAvatar customer={customer} color={color} />
                    <span className={styles.customerContent}>
                      <span className={styles.customerTop}>
                        <strong>{name}</strong>
                        <time>{formatTimestamp(customer.last_message_at)}</time>
                      </span>
                      <span className={styles.customerPhone}>
                        {formatPhone(customer.phone_number)}
                        {label?.display_name || label?.phone_number ? ` · ${label?.display_name || label?.phone_number}` : ""}
                      </span>
                      {preview && <span className={styles.customerPreview}>{preview}</span>}
                      {(customer.unread_count ?? 0) > 0 && (
                        <span className={styles.unreadBadge}>{customer.unread_count}</span>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </>
      )}
    </Panel>
  );
}
