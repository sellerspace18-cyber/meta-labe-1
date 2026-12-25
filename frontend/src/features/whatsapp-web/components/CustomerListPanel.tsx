"use client";

import { EmptyState, Panel } from "@/components/ui";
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
}

function missingValue(value: string | null | undefined) {
  return value || "—";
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
}: CustomerListPanelProps) {
  return (
    <Panel
      title="Conversations"
      action={
        <button
          className="button button-secondary"
          type="button"
          disabled={!sessions.length || working === "customers"}
          onClick={onRefresh}
        >
          {working === "customers" ? "Refreshing…" : "Refresh"}
        </button>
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
                          <span className={styles.customerTop}><strong>{customer.phone_number}</strong></span>
                          <span className={styles.customerMeta}>
                            <span>{missingValue(customer.extracted_name)}</span>
                            <span>Product: {missingValue(customer.last_product)}</span>
                            <span>Intent: {missingValue(customer.last_intent)}</span>
                            <span>{customer.total_messages} messages</span>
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
                    <span className={styles.customerTop}>
                      <strong>{customer.phone_number}</strong>
                      {customer.anomaly_flag && <span className={styles.anomalyBadge}>ANOMALY</span>}
                    </span>
                    <span className={styles.customerMeta}>
                      <span className={styles.conversationSession}>
                        <span className={styles.sessionColorDot} style={{ backgroundColor: color }} aria-hidden="true" />
                        {label?.display_name || label?.phone_number || customer.session_id}
                      </span>
                      <span>{missingValue(customer.extracted_name)}</span>
                      <span>Product: {missingValue(customer.last_product)}</span>
                      <span>Intent: {missingValue(customer.last_intent)}</span>
                      <span>{customer.total_messages} messages</span>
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
