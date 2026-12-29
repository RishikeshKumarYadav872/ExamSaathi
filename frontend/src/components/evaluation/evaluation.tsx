"use client";

import Link from "next/link";

import { Page } from "@/components/app/page";
import { usePolled } from "@/components/app/use-polled";
import { AdminOnly } from "@/components/evaluation/admin-only";
import { Results } from "@/components/evaluation/results";
import { StartForm } from "@/components/evaluation/start-form";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { type EvaluationRun, listEvaluations } from "@/lib/api";
import { isRunning, titleOf } from "@/lib/evaluation";
import { formatWhen } from "@/lib/format";

const hasRunning = ({ items }: { items: EvaluationRun[] }) => items.some(isRunning);

export function Evaluation() {
  return (
    <AdminOnly>
      <Dashboard />
    </AdminOnly>
  );
}

function Dashboard() {
  const { data, error, reload } = usePolled(listEvaluations, hasRunning);
  const newest = (kind: EvaluationRun["kind"]) =>
    data?.items.find((run) => run.kind === kind && run.status === "completed");

  return (
    <Page title="Evaluation">
      <p className="text-muted-foreground">
        How good are search and answers? We measure with our own sample documents and questions with
        known answers, never with documents of students.
      </p>
      {error && <Alert>{error}</Alert>}
      {!data && !error && <p className="text-sm text-muted-foreground">Loading…</p>}
      {data && (
        <>
          <StartForm
            canMeasureAnswers={data.can_measure_answers}
            isBusy={hasRunning(data)}
            onStart={reload}
          />
          <Newest title="Search" run={newest("search")} />
          <Newest title="Answers" run={newest("answers")} />
          {data.items.length > 0 && <History runs={data.items} />}
        </>
      )}
    </Page>
  );
}

function Newest({ title, run }: { title: string; run?: EvaluationRun }) {
  return (
    <section className="space-y-4">
      <header className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2">
        <h2 className="font-heading text-xl font-semibold">{title}</h2>
        {run && (
          <Link
            href={`/evaluation/${run.id}`}
            className="text-sm text-muted-foreground underline underline-offset-4"
          >
            Measured {formatWhen(run.created_at)}: every question
          </Link>
        )}
      </header>
      {run?.summary ? (
        <Results summary={run.summary} />
      ) : (
        <p className="text-sm text-muted-foreground">No results yet.</p>
      )}
    </section>
  );
}

function History({ runs }: { runs: EvaluationRun[] }) {
  return (
    <section className="space-y-3">
      <h2 className="font-heading text-lg font-semibold">All measurements</h2>
      <ul className="divide-y overflow-hidden rounded-xl border bg-card text-sm">
        {runs.map((run) => (
          <li key={run.id}>
            <Link
              href={`/evaluation/${run.id}`}
              prefetch={false}
              className="flex items-center gap-3 p-3 hover:bg-accent sm:px-4"
            >
              <span className="min-w-0 flex-1">
                <span className="font-medium">{titleOf(run)}</span>
                <span className="block text-muted-foreground">Code version {run.git_commit}</span>
              </span>
              {isRunning(run) ? (
                <Badge variant="outline" className="animate-pulse">
                  In progress
                </Badge>
              ) : run.status === "failed" ? (
                <Badge variant="destructive">Stopped</Badge>
              ) : null}
              <time dateTime={run.created_at} className="shrink-0 text-muted-foreground">
                {formatWhen(run.created_at)}
              </time>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
