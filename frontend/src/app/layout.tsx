import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "@fortawesome/fontawesome-free/css/all.min.css";
import "./globals.css";

import { DashboardShell } from "@/components/dashboard-shell";
import { ToastProvider } from "@/components/ui";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { NotificationProvider } from "@/features/notifications";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Meta Lab | Performance workspace",
  description: "Read-only Meta ads performance dashboard.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className={inter.variable}>
        <ToastProvider>
          <NotificationProvider>
            <AuthProvider>
              <DashboardShell>{children}</DashboardShell>
            </AuthProvider>
          </NotificationProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
