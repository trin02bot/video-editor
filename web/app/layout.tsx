import "./globals.css";
import { APP_NAME, POWERED_BY } from "@/lib/brand";
import type { ReactNode } from "react";
import AppShell from "@/components/AppShell";

const DESCRIPTION = `AI multicam editing for podcasts and TV shows. Upload your footage and brand kit, get back the edited episode, trailer, vertical clips, transcript and captions. Powered by ${POWERED_BY}.`;

export const metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || "https://video-editor-mu-gold.vercel.app"),
  title: { default: APP_NAME, template: `%s · ${APP_NAME}` },
  description: DESCRIPTION,
  applicationName: APP_NAME,
  openGraph: { title: APP_NAME, description: DESCRIPTION, siteName: APP_NAME, type: "website" },
  twitter: { card: "summary_large_image", title: APP_NAME, description: DESCRIPTION },
};
export const viewport = { themeColor: "#050505", colorScheme: "dark" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
