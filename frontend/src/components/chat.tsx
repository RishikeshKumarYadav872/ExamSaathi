"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { Answer } from "@/components/answer";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ask, type Citation, type Exchange, messageOf } from "@/lib/api";

type Props = {
  isAvailable: (citation: Citation) => boolean;
  onOpen: (documentId: string, page: number) => void;
};

export function Chat({ isAvailable, onOpen }: Props) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState("");
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (exchanges.length > 0 || asking) end.current?.scrollIntoView({ block: "nearest" });
  }, [exchanges, asking]);

  const question = draft.trim();

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (question.length < 2 || asking) return;
    setAsking(question);
    setDraft("");
    setError(null);
    try {
      const exchange = await ask(question, exchanges.at(-1)?.conversation.id ?? null);
      setExchanges((list) => [...list, exchange]);
    } catch (reason) {
      setError(messageOf(reason));
      setDraft((typed) => typed || question); // Nobody should have to type it again.
    }
    setAsking(null);
  }

  function onKeyDown(event: KeyboardEvent) {
    // While typing Hindi, Enter can also mean "accept this word".
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <section aria-labelledby="chat-title" className="flex min-h-0 flex-1 flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <h2 id="chat-title" className="font-medium">
          Ask your documents
        </h2>
        {exchanges.length > 0 && (
          <Button
            variant="outline"
            disabled={asking !== null}
            onClick={() => {
              setExchanges([]);
              setError(null);
            }}
          >
            New chat
          </Button>
        )}
      </div>

      <div aria-live="polite" className="min-h-0 flex-1 space-y-6 lg:overflow-y-auto">
        {exchanges.length === 0 && !asking && (
          <p className="text-muted-foreground">
            Answers come only from your documents. If they do not contain the answer, you will be
            told so.
          </p>
        )}
        {exchanges.map(({ question: asked, answer }) => (
          <article key={answer.id} className="space-y-3">
            <QuestionBubble text={asked.content} />
            {asked.understood_as && (
              <p className="text-right text-sm text-muted-foreground">
                Understood as: {asked.understood_as}
              </p>
            )}
            <Answer answer={answer} isAvailable={isAvailable} onOpen={onOpen} />
          </article>
        ))}
        {asking && (
          <div className="space-y-3">
            <QuestionBubble text={asking} />
            <p className="animate-pulse text-muted-foreground">
              Searching your documents and checking the answer…
            </p>
          </div>
        )}
        <div ref={end} />
      </div>

      {error && <Alert>{error}</Alert>}
      <form onSubmit={submit} className="flex items-end gap-2">
        <textarea
          aria-label="Your question"
          placeholder={exchanges.length > 0 ? "Ask a follow-up question" : "Ask a question"}
          rows={2}
          maxLength={1000}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          className="min-w-0 flex-1 resize-none rounded-lg border bg-background px-3 py-2 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        />
        <Button type="submit" disabled={question.length < 2 || asking !== null}>
          Ask
        </Button>
      </form>
    </section>
  );
}

function QuestionBubble({ text }: { text: string }) {
  return (
    <p className="ml-auto w-fit max-w-[85%] rounded-2xl bg-muted px-4 py-2 break-words whitespace-pre-wrap">
      {text}
    </p>
  );
}
