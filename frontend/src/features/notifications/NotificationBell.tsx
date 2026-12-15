"use client";

import { useNotifications } from "./NotificationProvider";
import { NotificationDrawer } from "./NotificationDrawer";

export function NotificationBell() {
  const { unreadCount, drawerOpen, setDrawerOpen } = useNotifications();

  return (
    <>
      <button
        className="notification-bell"
        type="button"
        aria-label={`Notifications, ${unreadCount} unread`}
        onClick={() => setDrawerOpen(!drawerOpen)}
      >
        <span aria-hidden="true">◎</span>
        {unreadCount > 0 && <span className="notification-count">{unreadCount}</span>}
      </button>
      {drawerOpen && <NotificationDrawer />}
    </>
  );
}
