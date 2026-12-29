import { Button } from "@/components/ui/button";

type Props = { question: string; busy: boolean; onDelete: () => void; onKeep: () => void };

/** Deleting cannot be undone, so it always needs a second click. */
export function ConfirmDelete({ question, busy, onDelete, onKeep }: Props) {
  return (
    <div role="group" aria-label={question} className="flex flex-wrap items-center gap-2 text-sm">
      <span>{question}</span>
      <Button variant="danger" size="small" disabled={busy} onClick={onDelete}>
        Delete
      </Button>
      <Button variant="outline" size="small" disabled={busy} onClick={onKeep}>
        Keep
      </Button>
    </div>
  );
}
