"use client";

import { EmptyState, Panel } from "@/components/ui";
import styles from "../WhatsAppWebFeature.module.css";
import type { WhatsAppCustomer } from "../types";

interface CustomerListPanelProps {
  sessionId: string;
  customers: WhatsAppCustomer[];
  selectedPhone: string;
  loading: boolean;
  working: string;
  onSelectCustomer: (phoneNumber: string) => void;
  onRefresh: () => void;
}

function missingValue(value: string | null | undefined) {
  return value || "—";
}

export function CustomerListPanel({
  sessionId,
  customers,
  selectedPhone,
  loading,
  working,
  onSelectCustomer,
  onRefresh,
}: CustomerListPanelProps) {
  return (
    <Panel
      title={`Customers · ${sessionId || "Select a session"}`}
      action={
        <button
          className="button button-secondary"
          type="button"
          disabled={!sessionId || working === "customers"}
          onClick={onRefresh}
        >
          {working === "customers" ? "Refreshing…" : "Refresh"}
        </button>
      }
    >
      {loading ? (
        <EmptyState>Loading stored customer profiles…</EmptyState>
      ) : !sessionId ? (
        <EmptyState>Select a session to load its customers.</EmptyState>
      ) : customers.length === 0 ? (
        <EmptyState>No stored customer profiles for this session.</EmptyState>
      ) : (
        <div className={styles.customerList}>
          {customers.map((customer) => (
            <button
              className={`${styles.customerButton} ${selectedPhone === customer.phone_number ? styles.selectedCustomer : ""}`}
              key={`${customer.session_id}:${customer.phone_number}`}
              type="button"
              onClick={() => onSelectCustomer(customer.phone_number)}
            >
              <span className={styles.customerTop}>
                <strong>{customer.phone_number}</strong>
                {customer.anomaly_flag && <span className={styles.anomalyBadge}>ANOMALY</span>}
              </span>
              <span className={styles.customerMeta}>
                <span>{missingValue(customer.extracted_name)}</span>
                <span>Product: {missingValue(customer.last_product)}</span>
                <span>Intent: {missingValue(customer.last_intent)}</span>
                <span>Tone: {missingValue(customer.last_tone)}</span>
                <span>{customer.total_messages} messages</span>
                <span className={styles.pendingBadge}>
                  Pending Draft: {customer.pending_drafts_count ?? "—"}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </Panel>
  );
}
