import type { ReactNode } from "react";

export function PageHeading({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return <div className="page-heading"><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="page-description">{description}</p></div>;
}

export function Panel({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return <section className="panel"><div className="panel-heading"><h2>{title}</h2>{action}</div>{children}</section>;
}

export function MetricCard({ label, value, note }: { label: string; value: string; note?: string }) {
  return <div className="metric-card"><p>{label}</p><strong>{value}</strong>{note && <small>{note}</small>}</div>;
}

export function ErrorMessage({ children }: { children: ReactNode }) {
  return <div className="error-message" role="alert">{children}</div>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty-state">{children}</div>;
}

export function DatePresetField({ value, onChange }: { value: string; onChange: (value: "today" | "yesterday" | "last_7d" | "last_30d") => void }) {
  return <label className="field"><span>Date range</span><select value={value} onChange={(event) => onChange(event.target.value as "today" | "yesterday" | "last_7d" | "last_30d")}>
    <option value="today">Today</option><option value="yesterday">Yesterday</option><option value="last_7d">Last 7 days</option><option value="last_30d">Last 30 days</option>
  </select></label>;
}

export function formatMoney(value: unknown, currency = "USD"): string {
  const amount = Number(value ?? 0);
  if (!Number.isFinite(amount)) return "—";
  return new Intl.NumberFormat("en", { style: "currency", currency, maximumFractionDigits: 2 }).format(amount);
}
