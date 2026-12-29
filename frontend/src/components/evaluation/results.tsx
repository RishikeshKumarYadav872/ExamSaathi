import type { ReactNode } from "react";

import { AnswerResults } from "@/components/evaluation/answer-results";
import { SearchResults } from "@/components/evaluation/search-results";
import type { EvaluationRun } from "@/lib/api";
import { count } from "@/lib/format";

const HEADINGS = {
  test: "Test questions",
  development: "Development questions",
};
const NOTES = {
  test: "written and saved before the first measurement. These numbers count.",
  development: "we saw these while we built the app, so good results are no surprise.",
};

/** The test questions first. The others stay closed, so nobody quotes them by mistake. */
export function Results({ summary }: { summary: NonNullable<EvaluationRun["summary"]> }) {
  const parts: { split: keyof typeof NOTES; questions: number; content: ReactNode }[] = [
    ...summary.search.map((part) => ({ ...part, content: <SearchResults summary={part} /> })),
    ...summary.answers.map((part) => ({ ...part, content: <AnswerResults summary={part} /> })),
  ];
  return parts.map(({ split, questions, content }) => (
    <details key={split} open={split === "test"} className="space-y-4">
      <summary className="cursor-pointer">
        <span className="font-heading text-lg font-semibold">{HEADINGS[split]}</span>{" "}
        <span className="text-sm text-muted-foreground">
          {count(questions, "question")}, {NOTES[split]}
        </span>
      </summary>
      {content}
    </details>
  ));
}
