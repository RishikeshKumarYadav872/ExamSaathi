import type { Metadata } from "next";

import { THEME_SCRIPT } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ExamSaathi", template: "%s · ExamSaathi" },
  description: "Ask questions about your own study material, and see the page behind every answer.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The script below changes the class before React starts, so the two can differ here.
    <html lang="en" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="flex min-h-full flex-col">{children}</body>
    </html>
  );
}
