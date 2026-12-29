"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/field";
import { type EvaluationRequest, messageOf, type SearchMethod, startEvaluation } from "@/lib/api";
import { estimatedCalls, METHOD_ORDER, METHODS } from "@/lib/evaluation";

export function StartForm({
  canMeasureAnswers,
  isBusy,
  onStart,
}: {
  canMeasureAnswers: boolean;
  isBusy: boolean;
  onStart: () => Promise<void>;
}) {
  const [method, setMethod] = useState<SearchMethod>("hybrid+");
  const [judge, setJudge] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start(request: EvaluationRequest) {
    setSending(true);
    setError(null);
    try {
      await startEvaluation(request);
      await onStart();
    } catch (reason) {
      setError(messageOf(reason));
    }
    setSending(false);
  }

  return (
    <section aria-label="New measurement" className="space-y-3">
      {error && <Alert>{error}</Alert>}
      <div className="grid gap-3 md:grid-cols-2">
        <div className="space-y-3 rounded-xl border bg-card p-4 text-sm">
          <h2 className="font-heading text-base font-semibold">Measure search</h2>
          <p className="text-muted-foreground">
            Compares four ways to find the right passages. Free, and takes about a minute.
          </p>
          <Button disabled={isBusy || sending} onClick={() => void start({ kind: "search" })}>
            Measure search
          </Button>
        </div>
        <div className="space-y-3 rounded-xl border bg-card p-4 text-sm">
          <h2 className="font-heading text-base font-semibold">Measure answers</h2>
          {canMeasureAnswers ? (
            <>
              <SelectField
                label="Find passages"
                value={method}
                onChange={(event) => setMethod(event.target.value as SearchMethod)}
              >
                {METHOD_ORDER.map((one) => (
                  <option key={one} value={one}>
                    {METHODS[one]}
                  </option>
                ))}
              </SelectField>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={judge}
                  onChange={(event) => setJudge(event.target.checked)}
                />
                Let an AI judge grade the answers
              </label>
              <p className="text-muted-foreground">
                Needs about {estimatedCalls({ kind: "answers", judge })} calls to Gemini. If the
                free limit ends, you can continue later.
              </p>
              <Button
                disabled={isBusy || sending}
                onClick={() => void start({ kind: "answers", method, judge })}
              >
                Measure answers
              </Button>
            </>
          ) : (
            <p className="text-muted-foreground">
              This server has no key for Gemini, so answers cannot be measured yet.
            </p>
          )}
        </div>
      </div>
      {isBusy && (
        <p className="text-sm text-muted-foreground">
          Only one measurement can run at a time, because two would slow each other down.
        </p>
      )}
    </section>
  );
}
