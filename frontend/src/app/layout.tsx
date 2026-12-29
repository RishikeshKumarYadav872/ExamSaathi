import type { Metadata } from "next";
import { headers } from "next/headers";

import { THEME_SCRIPT } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ExamSaathi", template: "%s · ExamSaathi" },
  description: "Ask questions about your own study material, and see the page behind every answer.",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Reading a header also means that every page is built for one visitor, not in advance. A
  // number that is the same for everybody would protect nobody.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    // The script below changes the class before React starts, so the two can differ here.
    <html lang="en" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <script nonce={nonce} dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="flex min-h-full flex-col">{children}</body>
    </html>
  );
}
