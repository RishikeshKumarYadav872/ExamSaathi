import { Alert } from "@/components/ui/alert";
import type { EvaluationRun } from "@/lib/api";

export function RunStatus({ run }: { run: EvaluationRun }) {
  const { status, steps_done: done, steps_total: total } = run;
  if (status === "completed") return null;
  if (status === "failed") {
    return (
      <>
        <Alert>{run.error_message}</Alert>
        {done > 0 && (
          <p className="text-sm">
            Stopped after step {done} of {total}. The numbers below are not final.
          </p>
        )}
      </>
    );
  }
  return (
    <div className="space-y-2 text-sm">
      <progress
        aria-label="Progress"
        // One step only: we cannot say how far it is.
        {...(total > 1 ? { value: done, max: total } : {})}
        className="h-1.5 w-full overflow-hidden rounded-full accent-primary [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:bg-primary"
      />
      <p role="status">
        {done > 0
          ? `Step ${done} of ${total} is done. The numbers below are not final.`
          : status === "pending"
            ? "Waiting to start…"
            : "Measuring…"}
      </p>
    </div>
  );
}
