"use client";

import { useNotifications } from "./NotificationProvider";

export function NotificationDrawer() {
  const { notifications, setDrawerOpen, markAllRead, clearNotifications } = useNotifications();

  async function copyTrace(notification: typeof notifications[number]) {
    const trace = JSON.stringify({
      status: notification.status,
      error_code: notification.error_code,
      message: notification.message,
      layer: notification.layer,
      endpoint: notification.endpoint,
      timestamp: notification.timestamp,
      http_status: notification.http_status,
    }, null, 2);
    await navigator.clipboard.writeText(trace);
  }

  return (
    <>
      <button className="drawer-backdrop" type="button" aria-label="Close notifications" onClick={() => setDrawerOpen(false)} />
      <aside className="notification-drawer" aria-label="Notifications">
        <div className="drawer-heading">
          <div><p className="eyebrow">ACTIVITY</p><h2>Notifications</h2></div>
          <button className="icon-button" type="button" aria-label="Close" onClick={() => setDrawerOpen(false)}>×</button>
        </div>
        <div className="drawer-actions">
          <button type="button" onClick={markAllRead}>Mark all read</button>
          <button type="button" onClick={clearNotifications}>Clear</button>
        </div>
        <div className="trace-list">
          {notifications.map((item) => (
            <article className={`trace-card ${item.status}`} key={item.id}>
              <div className="trace-card-top">
                <span className={`trace-status ${item.status}`}>{item.status}</span>
                {item.http_status && <span className="trace-status">{item.http_status}</span>}
              </div>
              <time>{new Date(item.timestamp).toLocaleString()}</time>
              <dl>
                <div><dt>Endpoint</dt><dd>{item.endpoint}</dd></div>
                <div><dt>Layer</dt><dd>{item.layer}</dd></div>
                <div><dt>Error code</dt><dd>{item.error_code}</dd></div>
              </dl>
              <p>{item.message}</p>
              <button className="button button-secondary trace-copy" type="button" onClick={() => void copyTrace(item)}>Copy Trace</button>
            </article>
          ))}
          {!notifications.length && <div className="empty-state">No trace notifications yet.</div>}
        </div>
      </aside>
    </>
  );
}
