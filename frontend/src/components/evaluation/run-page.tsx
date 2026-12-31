"use client";

import Link from "next/link";
import { use, useCallback, useState } from "react";
import { ArrowLeft } from "lucide-react";

import { usePolled } from "@/components/app/use-polled";
import { AdminOnly } from "@/components/evaluation/admin-only";
import { Questions } from "@/components/evaluation/questions";
import { Results } from "@/components/evaluation/results";
import { RunStatus } from "@/components/evaluation/run-status";
import { Alert } from "@/components/ui/alert";
import { Button, buttonClass } from "@/components/ui/button";
import { continueEvaluation, loadEvaluation, messageOf } from "@/lib/api";
import { isRunning, titleOf } from "@/lib/evaluation";
import { formatWhen } from "@/lib/format";

export function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <AdminOnly>
      <RunView key={id} id={id} />
    </AdminOnly>
  );
}

function RunView({ id }: { id: string }) {
  const load = useCallback(() => loadEvaluation(id), [id]);
  const { data: run, error: loadError, reload } = usePolled(load, isRunning);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function resume() {
    setBusy(true);
    setError(null);
    try {
      await continueEvaluation(id);
      await reload();
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  return (
    <div className="relative min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-4xl space-y-6 p-4 sm:p-8">
        <Link href="/evaluation" className={buttonClass({ variant: "ghost", size: "small" })}>
          <ArrowLeft aria-hidden className="size-4" />
          Evaluation
        </Link>
        {loadError && <Alert>{loadError}</Alert>}
        {error && <Alert>{error}</Alert>}
        {!run && !loadError && <p className="text-muted-foreground">Loading…</p>}
        {run && (
          <>
            <header className="space-y-1">
              <h1 className="font-heading text-2xl font-semibold tracking-tight">{titleOf(run)}</h1>
              <p className="text-muted-foreground">Started {formatWhen(run.created_at)}</p>
            </header>
            <RunStatus run={run} />
            {run.status === "failed" && run.error_code !== "SETTINGS_CHANGED" && (
              <Button variant="outline" disabled={busy} onClick={() => void resume()}>
                Continue
              </Button>
            )}
            {run.summary && <Results summary={run.summary} />}
            {run.results.length > 0 && <Questions results={run.results} />}
            <details className="text-sm">
              <summary className="cursor-pointer font-medium">Settings of this measurement</summary>
              <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
                {Object.entries({ code_version: run.git_commit, ...run.settings }).map(
                  ([name, value]) => (
                    <div key={name} className="contents">
                      <dt className="text-muted-foreground">{name.replaceAll("_", " ")}</dt>
                      <dd className="min-w-0 break-words">{value}</dd>
                    </div>
                  ),
                )}
              </dl>
            </details>
          </>
        )}
      </div>
    </div>
  );
}
