import { type OpenSource, Points } from "@/components/learn/sources";
import type { OpenQuestion } from "@/lib/api";

/** The answers are hidden, so the student can think first. */
export function OpenQuestions({
  questions,
  onOpen,
}: {
  questions: OpenQuestion[];
  onOpen: OpenSource;
}) {
  return (
    <ol className="space-y-3">
      {questions.map(({ question, answer }, index) => (
        <li key={index} className="rounded-xl border bg-card p-4">
          <p className="font-medium break-words">
            {index + 1}. {question}
          </p>
          <details className="mt-2 text-sm">
            <summary className="w-fit cursor-pointer rounded text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50">
              Answer
            </summary>
            <div className="mt-2">
              <Points points={answer} onOpen={onOpen} />
            </div>
          </details>
        </li>
      ))}
    </ol>
  );
}
