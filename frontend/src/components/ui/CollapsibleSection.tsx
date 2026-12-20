"use client";

import { useState, type ReactNode } from "react";

export interface CollapsibleSectionProps {
  title: string;
  children: ReactNode;
  description?: string;
  defaultOpen?: boolean;
  className?: string;
}

export function CollapsibleSection({
  title,
  children,
  description,
  defaultOpen = false,
  className = "",
}: CollapsibleSectionProps) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <details className={`collapsible-section ${className}`.trim()} open={open}>
      <summary onClick={(event) => {
        event.preventDefault();
        setOpen((current) => !current);
      }}>
        <span>
          <strong>{title}</strong>
          {description && <small>{description}</small>}
        </span>
        <span className="collapsible-chevron" aria-hidden="true">⌄</span>
      </summary>
      <div className="collapsible-content"><div>{children}</div></div>
    </details>
  );
}
