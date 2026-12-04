import "./globals.css";
import { APP_NAME, APP_TAGLINE, POWERED_BY } from "@/lib/brand";
import type { ReactNode } from "react";
import AppShell from "@/components/AppShell";

export const metadata = { title: APP_NAME, description: `${APP_TAGLINE} Powered by ${POWERED_BY}.` };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
