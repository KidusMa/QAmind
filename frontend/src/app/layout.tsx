import type { Metadata, Viewport } from "next";
import "@fontsource-variable/mona-sans/wght.css";
import "@fontsource/ibm-plex-mono";
import "./globals.css";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { THEME_SCRIPT } from "@/lib/theme-script";

const description =
  "QAMind reads requirements and designs, writes and runs tests, explains failures, and tells you whether a release is ready.";

export const metadata: Metadata = {
  title: { default: "QAMind AI", template: "%s · QAMind AI" },
  description,
  applicationName: "QAMind AI",
  openGraph: { title: "QAMind AI", description, type: "website", siteName: "QAMind AI" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f4f8f8" },
    { media: "(prefers-color-scheme: dark)", color: "#081013" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The script sets the theme class before the first paint, so the server's HTML differs from it.
    <html lang="en" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="min-h-full">
        <TooltipProvider>{children}</TooltipProvider>
        <Toaster />
      </body>
    </html>
  );
}
