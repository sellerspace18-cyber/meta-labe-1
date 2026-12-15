"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { useTraceEmitter, type TraceRecord } from "@/services/api";
import type { NotificationItem } from "./types";
import { ToastAlerts } from "./ToastAlerts";

interface NotificationContextValue {
  notifications: NotificationItem[];
  unreadCount: number;
  drawerOpen: boolean;
  setDrawerOpen: (open: boolean) => void;
  markAllRead: () => void;
  clearNotifications: () => void;
}

const NotificationContext = createContext<NotificationContextValue | null>(null);

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [toast, setToast] = useState<NotificationItem | null>(null);
  const recentErrors = useRef(new Map<string, number>());

  const handleTrace = useCallback((trace: TraceRecord) => {
    if (trace.status === "error") {
      const key = `${trace.endpoint}:${trace.error_code}:${trace.message}`;
      const now = Date.now();
      const previousTime = recentErrors.current.get(key) ?? 0;
      if (now - previousTime < 30000) return;
      recentErrors.current.set(key, now);
      for (const [recentKey, timestamp] of recentErrors.current) {
        if (now - timestamp >= 30000) recentErrors.current.delete(recentKey);
      }
    }
    const item: NotificationItem = {
      ...trace,
      id: `${trace.timestamp}-${trace.endpoint}-${Math.random().toString(36).slice(2)}`,
      read: false,
    };
    if (trace.status === "error" || trace.error_code === "OK") {
      setNotifications((current) => [item, ...current].slice(0, 50));
    }
    if (trace.status === "error") setToast(item);
  }, []);

  useTraceEmitter(handleTrace);
  useEffect(() => {
    if (!toast) return;
    const timeout = window.setTimeout(() => setToast(null), 5000);
    return () => window.clearTimeout(timeout);
  }, [toast]);

  const value = useMemo<NotificationContextValue>(() => ({
    notifications,
    unreadCount: notifications.filter((item) => !item.read).length,
    drawerOpen,
    setDrawerOpen,
    markAllRead: () => setNotifications((current) => current.map((item) => ({ ...item, read: true }))),
    clearNotifications: () => setNotifications([]),
  }), [notifications, drawerOpen]);

  return (
    <NotificationContext.Provider value={value}>
      {children}
      <ToastAlerts item={toast} onClose={() => setToast(null)} />
    </NotificationContext.Provider>
  );
}

export function useNotifications() {
  const context = useContext(NotificationContext);
  if (!context) throw new Error("useNotifications must be used inside NotificationProvider.");
  return context;
}
