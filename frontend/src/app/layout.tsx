import type { Metadata } from "next";
import "./globals.css";

import { DashboardShell } from "@/components/dashboard-shell";
import { AuthProvider } from "@/features/auth/AuthProvider";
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
          <AuthProvider>
            <DashboardShell>{children}</DashboardShell>
          </AuthProvider>
        </NotificationProvider>
      </body>
    </html>
  );
}
