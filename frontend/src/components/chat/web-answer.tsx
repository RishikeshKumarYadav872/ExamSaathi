import type { Message } from "@/lib/api";
import { parseAnswer } from "@/lib/answer";
import { toWebLink } from "@/lib/links";
import { Badge } from "@/components/ui/badge";

const LABELS = {
  answered: null,
  partial: "Partly found",
  conflict: "The web pages disagree",
  not_found: "Nothing reliable found",
} as const;

/** Looks different from an answer from the documents, so nobody can mix them up. */
export function WebAnswer({ answer }: { answer: Message }) {
  const citations = answer.citations.filter((citation) => citation.source_type === "web");
  const known = new Set(citations.map((citation) => citation.position));
  const label = answer.answer_status && LABELS[answer.answer_status];

  return (
    <section
      aria-label="Answer from the web"
      className="space-y-3 rounded-xl border border-dashed border-web/60 p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline" className="border-web text-web">
          Web-Sourced
        </Badge>
        {label && <Badge variant="outline">{label}</Badge>}
        <span className="text-sm text-muted-foreground">Not from your documents</span>
      </div>
      <p className="text-sm break-words text-muted-foreground">Searched for: {answer.web_query}</p>
      <div className="space-y-2">
        {parseAnswer(answer.content, known).map((line, index) => (
          <p key={index} className="break-words whitespace-pre-wrap">
            {line.text}
            {line.positions.map((position) => (
              <span
                key={position}
                className="ml-1 rounded border border-web/60 px-1.5 align-text-top text-xs font-medium text-web"
              >
                {position}
              </span>
            ))}
          </p>
        ))}
      </div>
      {citations.length > 0 && (
        <>
          <ol aria-label="Web sources" className="space-y-2 border-t pt-3 text-sm">
            {citations.map((citation) => {
              const link = toWebLink(citation.url);
              return (
                <li key={citation.position} className="flex gap-2">
                  <span className="text-muted-foreground">{citation.position}</span>
                  <div className="min-w-0">
                    {link ? (
                      <a
                        href={link.href}
                        target="_blank"
                        rel="noopener noreferrer nofollow"
                        className="font-medium break-words underline underline-offset-4"
                      >
                        {citation.title}
                      </a>
                    ) : (
                      <span className="font-medium break-words">{citation.title}</span>
                    )}
                    {/* Anybody can call a page "Wikipedia". The address shows who wrote it. */}
                    {link && <span className="ml-2 text-muted-foreground">{link.site}</span>}
                    <blockquote className="break-words text-muted-foreground">
                      “{citation.excerpt}”
                    </blockquote>
                  </div>
                </li>
              );
            })}
          </ol>
          <p className="text-sm text-muted-foreground">
            Web pages can be wrong. Open the source before you rely on it.
          </p>
        </>
      )}
    </section>
  );
}
