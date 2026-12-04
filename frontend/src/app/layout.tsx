import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SharedSync — Multi-User Shared Google Calendar",
  description:
    "Real-time multi-user shared Google Calendar with timezone-aware conflict detection and MCP/AI Skill synchronization.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
