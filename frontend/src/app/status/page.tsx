import { Suspense } from "react";

import { SystemStatus } from "@/components/system-status";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** For developers: is everything that the app needs running? */
export default function StatusPage() {
  return (
    <main className="mx-auto flex w-full max-w-lg flex-1 flex-col justify-center gap-6 p-6">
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
