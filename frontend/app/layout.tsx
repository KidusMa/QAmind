import type { Metadata } from "next";
import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-mono";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "QAMind AI", template: "%s · QAMind AI" },
  description: "Find the gaps in your requirements before anyone writes code.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full">{children}</body>
    </html>
  );
}
