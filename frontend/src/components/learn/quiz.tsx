"use client";

import { useEffect, useRef, useState } from "react";
import { Check, X } from "lucide-react";

import { RoundEnd } from "@/components/learn/round-end";
import { type OpenSource, Sources } from "@/components/learn/sources";
import { Button } from "@/components/ui/button";
import type { ChoiceQuestion } from "@/lib/api";
import { current, firstRound, next, startRound } from "@/lib/round";
import { cn } from "@/lib/utils";

/** One question at a time, with feedback at once. The result is not saved. */
export function Quiz({ questions, onOpen }: { questions: ChoiceQuestion[]; onOpen: OpenSource }) {
  const [round, setRound] = useState(() => firstRound(questions.length));
  const [chosen, setChosen] = useState<number | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const nextButton = useRef<HTMLButtonElement>(null);
  const index = current(round);

  useEffect(() => {
    if (chosen !== null) nextButton.current?.focus();
  }, [chosen]);

  function go(to: typeof round) {
    setRound(to);
    setChosen(null);
    // After React has shown the next question.
    requestAnimationFrame(() => heading.current?.focus());
  }

  if (index === null) {
    const total = round.order.length;
    return (
      <RoundEnd
        round={round}
        result={`You answered ${total - round.missed.length} of ${total} correctly.`}
        onRepeatMissed={() => go(startRound(round.missed))}
        onRestart={() => go(firstRound(questions.length))}
      />
    );
  }

  const { question, options, correct, sources } = questions[index];
  return (
    <section className="space-y-4 rounded-xl border bg-card p-4 sm:p-6">
      <p className="text-sm text-muted-foreground">
        Question {round.position + 1} of {round.order.length}
      </p>
      <h2 ref={heading} tabIndex={-1} className="text-lg font-medium break-words outline-none">
        {question}
      </h2>
      <ul className="space-y-2">
        {options.map((option, position) => {
          const isCorrect = chosen !== null && position === correct;
          const isWrong = position === chosen && position !== correct;
          return (
            <li key={position}>
              <button
                type="button"
                disabled={chosen !== null}
                onClick={() => setChosen(position)}
                className={cn(
                  "flex w-full items-start gap-3 rounded-lg border border-input p-3 text-left text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                  chosen === null && "cursor-pointer hover:bg-accent",
                  isCorrect && "border-success bg-success/10",
                  isWrong && "border-destructive bg-destructive/10",
                )}
              >
                <span aria-hidden className="w-4 shrink-0 font-medium text-muted-foreground">
                  {isCorrect ? (
                    <Check className="mt-0.5 size-4 text-success" />
                  ) : isWrong ? (
                    <X className="mt-0.5 size-4 text-destructive" />
                  ) : (
                    "ABCD"[position]
                  )}
                </span>
                <span className="min-w-0 break-words">
                  {option}
                  {isCorrect && <span className="sr-only"> (correct answer)</span>}
                  {isWrong && <span className="sr-only"> (your answer, wrong)</span>}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      <div aria-live="polite">
        {chosen !== null && (
          <div className="space-y-3 text-sm">
            <p className="font-medium">{chosen === correct ? "Correct." : "Not correct."}</p>
            {sources.map((source, position) => (
              <blockquote key={position} className="break-words">
                <span className="marked">{source.excerpt}</span>
                <Sources sources={[source]} onOpen={onOpen} />
              </blockquote>
            ))}
            <Button ref={nextButton} onClick={() => go(next(round, chosen === correct))}>
              {round.position + 1 < round.order.length ? "Next question" : "Show the result"}
            </Button>
          </div>
        )}
      </div>
    </section>
  );
}
