import type { Metadata } from "next";
import "./globals.css";

import { DashboardShell } from "@/components/dashboard-shell";
import { NotificationProvider } from "@/features/notifications";

export const metadata: Metadata = {
  title: "Meta Lab | Performance workspace",
  description: "Read-only Meta ads performance dashboard.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <NotificationProvider>
          <DashboardShell>{children}</DashboardShell>
        </NotificationProvider>
      </body>
    </html>
  );
}
