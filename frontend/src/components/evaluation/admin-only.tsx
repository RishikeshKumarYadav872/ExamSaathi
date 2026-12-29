"use client";

import type { ReactNode } from "react";

import { Page } from "@/components/app/page";
import { useWorkspace } from "@/components/app/workspace";

/** Only so that others see a clear sentence. The API itself refuses everybody else. */
export function AdminOnly({ children }: { children: ReactNode }) {
  const { profile } = useWorkspace();
  if (profile.role === "admin") return children;
  return (
    <Page title="Evaluation">
      <p className="text-muted-foreground">This page is only for the people who run ExamSaathi.</p>
    </Page>
  );
}
