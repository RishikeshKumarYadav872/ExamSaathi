import type { Step } from "@/lib/api";
import { cn } from "@/lib/utils";

const STAGES = ["understanding", "searching", "writing", "checking", "saving"] as const;

function describe({ stage, reading }: Step, isWeb: boolean): string {
  switch (stage) {
    case "understanding":
      return "Reading your question…";
    case "searching":
      return isWeb ? "Searching the web…" : "Searching your documents…";
    case "writing":
      return reading.length > 0 ? `Reading ${reading.join(", ")}…` : "Writing the answer…";
    case "checking":
      return "Checking that the sources really say this…";
    case "saving":
      return "Saving…";
  }
}

/**
 * What the server really does at the moment. The answer itself appears only after the check, so
 * nobody reads a sentence that is taken back later.
 */
export function Progress({ step, isWeb }: { step: Step | null; isWeb: boolean }) {
  const done = step ? STAGES.indexOf(step.stage) : -1;
  return (
    <div role="status" className="space-y-2 text-sm text-muted-foreground">
      <p className="break-words">{step ? describe(step, isWeb) : "Sending…"}</p>
      <div aria-hidden className="flex gap-1">
        {STAGES.map((stage, index) => (
          <span
            key={stage}
            className={cn(
              "h-1 w-8 rounded-full bg-border transition-colors",
              index < done && "bg-marker",
              index === done && "animate-pulse bg-marker",
            )}
          />
        ))}
      </div>
    </div>
  );
}
