import { Button } from "@/components/ui/button";

export type WebStep = "ask" | "searching" | "declined";

type Props = { step: WebStep; disabled: boolean; onAllow: () => void; onDecline: () => void };

/** Asks before anything is sent to the search service. */
export function WebSearchQuestion({ step, disabled, onAllow, onDecline }: Props) {
  if (step === "declined") return null;
  if (step === "searching") {
    return (
      <p className="animate-pulse text-muted-foreground">
        Searching the web and checking the answer…
      </p>
    );
  }
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <p className="font-medium">Search the web for this question?</p>
      <p className="text-sm text-muted-foreground">
        Only your question goes to the search service Tavily, never text from your documents.
        Tavily may use questions to improve its products.
      </p>
      <div className="flex gap-2">
        <Button disabled={disabled} onClick={onAllow}>
          Search the web
        </Button>
        <Button variant="outline" disabled={disabled} onClick={onDecline}>
          No
        </Button>
      </div>
    </div>
  );
}
