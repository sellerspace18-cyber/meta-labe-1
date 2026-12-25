"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { Icon } from "./Icon";

export interface DetailDrawerProps {
  title: string;
  children: ReactNode;
  trigger?: ReactNode;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export function DetailDrawer({ title, children, trigger, open, onOpenChange }: DetailDrawerProps) {
  const [internalOpen, setInternalOpen] = useState(false);
  const isOpen = open ?? internalOpen;

  const setOpen = useCallback((next: boolean) => {
    if (open === undefined) setInternalOpen(next);
    onOpenChange?.(next);
  }, [onOpenChange, open]);

  useEffect(() => {
    if (!isOpen) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [isOpen, setOpen]);

  return (
    <>
      {trigger && <span onClick={() => setOpen(true)}>{trigger}</span>}
      {isOpen && typeof document !== "undefined" && createPortal(
        <div className="detail-drawer-layer">
          <button className="detail-drawer-backdrop" type="button" aria-label="Close details" onClick={() => setOpen(false)} />
          <aside className="detail-drawer" role="dialog" aria-modal="true" aria-label={title}>
            <header className="detail-drawer-header">
              <h2>{title}</h2>
              <button className="icon-button" type="button" aria-label="Close details" onClick={() => setOpen(false)}><Icon name="xmark" /></button>
            </header>
            <div className="detail-drawer-content">{children}</div>
          </aside>
        </div>,
        document.body,
      )}
    </>
  );
}
