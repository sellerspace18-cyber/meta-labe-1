import type { Metadata } from "next";
import "./globals.css";

import { DashboardShell } from "@/components/dashboard-shell";

export const metadata: Metadata = {
  title: "Meta Lab | Performance workspace",
  description: "Read-only Meta ads performance dashboard.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body><DashboardShell>{children}</DashboardShell></body></html>;
}
