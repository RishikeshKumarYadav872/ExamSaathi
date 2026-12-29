import type { DocumentCitation, Message } from "@/lib/api";
import { parseAnswer } from "@/lib/answer";
import { Badge } from "@/components/ui/badge";

// Never "Verified": a document can be wrong, and so can the check.
const LABELS = {
  answered: "Supported by your documents",
  partial: "Partly found in your documents",
  conflict: "Your documents disagree",
  not_found: "Not found",
} as const;

type Props = {
  answer: Message;
  /** False after the student deleted the document. */
  isAvailable: (citation: DocumentCitation) => boolean;
  onOpen: (documentId: string, page: number) => void;
};

/** An answer from the documents. Answers from the web have their own component.
 *
 * React shows all of this as plain text, so HTML inside a PDF never becomes part of the page.
 */
export function Answer({ answer, isAvailable, onOpen }: Props) {
  const sources = answer.citations.filter((citation) => citation.source_type === "documents");
  const citations = new Map(sources.map((citation) => [citation.position, citation]));

  function open({ document_id: id, page_number: page }: DocumentCitation) {
    if (id) onOpen(id, page);
  }

  return (
    <div className="space-y-3">
      {answer.answer_status && (
        <Badge variant={answer.answer_status === "answered" ? "secondary" : "outline"}>
          {LABELS[answer.answer_status]}
        </Badge>
      )}
      <div className="space-y-2">
        {parseAnswer(answer.content, new Set(citations.keys())).map((line, index) => (
          <p key={index} className="break-words whitespace-pre-wrap">
            {line.text}
            {line.positions.map((position) => {
              const citation = citations.get(position)!;
              return (
                <button
                  key={position}
                  type="button"
                  disabled={!isAvailable(citation)}
                  onClick={() => open(citation)}
                  aria-label={`Source ${position}: ${citation.document_name}, page ${citation.page_number}`}
                  className="ml-1 cursor-pointer rounded bg-muted px-1.5 align-text-top text-xs font-medium hover:bg-primary hover:text-primary-foreground disabled:pointer-events-none"
                >
                  {position}
                </button>
              );
            })}
          </p>
        ))}
      </div>
      {sources.length > 0 && (
        <ol aria-label="Sources" className="space-y-2 border-t pt-3 text-sm">
          {sources.map((citation) => (
            <li key={citation.position} className="flex gap-2">
              <span className="text-muted-foreground">{citation.position}</span>
              <div className="min-w-0">
                {isAvailable(citation) ? (
                  <>
                    <button
                      type="button"
                      onClick={() => open(citation)}
                      className="cursor-pointer text-left font-medium break-words underline-offset-4 hover:underline"
                    >
                      {citation.document_name}, page {citation.page_number}
                    </button>
                    <blockquote className="break-words text-muted-foreground">
                      “{citation.excerpt}”
                    </blockquote>
                  </>
                ) : (
                  <span className="break-words text-muted-foreground">
                    {citation.document_name}, page {citation.page_number} (deleted)
                  </span>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
