import type { ReactNode } from "react";

export interface EmptyStateProps {
  message?: string;
  icon?: ReactNode;
  children?: ReactNode;
}

export function EmptyState({ message, icon, children }: EmptyStateProps) {
  return (
    <div className="empty-state" role="status">
      {icon && <span className="empty-state-icon" aria-hidden="true">{icon}</span>}
      <span>{children ?? message}</span>
    </div>
  );
}
