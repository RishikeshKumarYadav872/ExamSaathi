"use client";

import { useState } from "react";

import type { QuestionResult } from "@/lib/api";
import { duration, hasProblem, METHOD_ORDER, METHODS, placeOf, TYPES } from "@/lib/evaluation";
import { count } from "@/lib/format";

const STATUS = {
  answered: "Answered",
  partial: "Partly answered",
  conflict: "Documents disagree",
  not_found: "Refused: not in the documents",
};

export function Questions({ results }: { results: QuestionResult[] }) {
  const problems = results.filter(hasProblem);
  const [onlyProblems, setOnlyProblems] = useState(problems.length > 0);
  const shown = onlyProblems ? problems : results;
  return (
    <section className="space-y-3">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-heading text-lg font-semibold">Every question</h2>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={onlyProblems}
            onChange={(event) => setOnlyProblems(event.target.checked)}
          />
          Only the {problems.length} that were not perfect
        </label>
      </header>
      {shown.length === 0 && (
        <p className="text-sm text-muted-foreground">All questions were perfect.</p>
      )}
      <ul className="space-y-3">
        {shown.map((result) => (
          <li key={result.id} className="space-y-2 rounded-xl border bg-card p-4 text-sm">
            <p className="font-medium break-words">{result.question}</p>
            <p className="text-muted-foreground">
              {TYPES[result.type] ?? result.type} ·{" "}
              {result.split === "test" ? "Test question" : "Development question"}
            </p>
            {result.search && <Search search={result.search} />}
            {result.answer && <Answer result={result} answer={result.answer} />}
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted-foreground">
        {count(shown.length, "question")} of {results.length} shown.
      </p>
    </section>
  );
}

function Search({ search }: { search: NonNullable<QuestionResult["search"]> }) {
  return (
    <>
      <p className="text-muted-foreground">Position of the first useful passage:</p>
      <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
        {METHOD_ORDER.map((method) => (
          <div key={method} className="flex justify-between gap-4">
            <dt className="text-muted-foreground">{METHODS[method]}</dt>
            <dd>
              {placeOf(search[method])}
              {search[method].reciprocal_rank > 0 && search[method].recall_8 < 1 && ", one missing"}
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function Answer({
  result,
  answer,
}: {
  result: QuestionResult;
  answer: NonNullable<QuestionResult["answer"]>;
}) {
  const { judge } = answer;
  const grades = judge && [
    ["faithfulness", judge.faithfulness],
    ["relevancy", judge.answer_relevancy],
    ["context precision", judge.context_precision],
    ["context recall", judge.context_recall],
  ];
  return (
    <>
      <p>
        <span className="font-medium">{STATUS[answer.status]}</span> in{" "}
        {duration(answer.milliseconds)}
        {answer.problems.length > 0 && (
          <span className="block text-destructive">Problem: {answer.problems.join("; ")}</span>
        )}
      </p>
      <p className="break-words whitespace-pre-wrap">{answer.text}</p>
      {answer.citations.length > 0 && (
        <p className="break-words text-muted-foreground">Sources: {answer.citations.join(" · ")}</p>
      )}
      <p className="text-muted-foreground">Expected: {result.expected}</p>
      {grades && (
        <p className="text-muted-foreground tabular-nums">
          Grades:{" "}
          {grades
            .filter(([, value]) => value !== null)
            .map(([name, value]) => `${name} ${Number(value).toFixed(2)}`)
            .join(", ") || "nothing to grade"}
        </p>
      )}
    </>
  );
}
