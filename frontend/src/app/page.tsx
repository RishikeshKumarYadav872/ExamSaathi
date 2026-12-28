import { Suspense } from "react";

import { SystemStatus } from "@/components/system-status";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** Temporary developer page. The real landing page is built in Phase 11. */
export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-lg flex-1 flex-col justify-center gap-6 p-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">ExamSaathi</h1>
        <p className="mt-2 text-muted-foreground">
          In development. There are no study features yet.
        </p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>System status</CardTitle>
          <CardDescription>Checked each time you load this page.</CardDescription>
        </CardHeader>
        <CardContent>
          <Suspense fallback={<p>Checking services…</p>}>
            <SystemStatus />
          </Suspense>
        </CardContent>
      </Card>
    </main>
  );
}
