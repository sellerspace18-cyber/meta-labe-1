import type { ReactNode } from "react";

export interface DataCardProps {
  title: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function DataCard({ title, description = "Review the available information and actions in this section.", action, children, className = "" }: DataCardProps) {
  return (
    <section className={`panel data-card ${className}`.trim()}>
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          <p className="panel-copy">{description}</p>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
