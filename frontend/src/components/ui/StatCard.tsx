import type { ReactNode } from "react";

export interface StatCardProps {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
}

export function StatCard({ label, value, note, action, icon }: StatCardProps) {
  return (
    <article className="metric-card stat-card">
      <div className="metric-card-top">
        <p>{icon && <span className="stat-card-icon">{icon}</span>}{label}</p>
        {action}
      </div>
      <strong>{value}</strong>
      {note && <small>{note}</small>}
    </article>
  );
}
