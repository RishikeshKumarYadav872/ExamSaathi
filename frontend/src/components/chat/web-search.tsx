import { Button } from "@/components/ui/button";

type Props = { disabled: boolean; onAllow: () => void; onDecline: () => void };

/** Asks before anything is sent to the search service. */
export function WebSearchQuestion({ disabled, onAllow, onDecline }: Props) {
  return (
    <div className="space-y-2 rounded-xl border border-dashed border-web/50 p-3 text-sm">
      <p className="font-medium">Search the web for this question?</p>
      <p className="text-muted-foreground">
        The search service Tavily gets only what you asked, never text from your documents. It may
        use questions to improve its products.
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
