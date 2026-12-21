import type { Metadata, Viewport } from "next";
import { SITE_NAME } from "@/lib/site-brand";
import "./globals.css";
import "./jhalak-fonts.css";
import "./jhalak.css";
import "./jhalak-nav.css";

export const metadata: Metadata = {
  title: { default: SITE_NAME, template: `%s · ${SITE_NAME}` },
  description:
    "Find your event photos with one selfie.",
  icons: { apple: "/jhalak/icons/apple-touch-icon.png" },
};

export const viewport: Viewport = {
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6f2ea" },
    { media: "(prefers-color-scheme: dark)", color: "#000000" },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: "try { var theme = localStorage.getItem('jhalak-theme'); if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme; } catch {}" }} />
      </head>
      <body className="antialiased">{children}</body>
    </html>
  );
}
