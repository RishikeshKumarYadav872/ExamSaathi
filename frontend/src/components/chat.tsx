"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { Answer } from "@/components/answer";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { WebAnswer } from "@/components/web-answer";
import { WebSearchQuestion, type WebStep } from "@/components/web-search";
import {
  type AnswerMode,
  ApiError,
  ask,
  type DocumentCitation,
  type Exchange,
  loadAllowWebSearch,
  type Message,
  messageOf,
  saveAllowWebSearch,
  searchWeb,
} from "@/lib/api";

type Props = {
  isAvailable: (citation: DocumentCitation) => boolean;
  onOpen: (documentId: string, page: number) => void;
};

/** One question with its answer from the documents, and maybe a second one from the web. */
type Turn = Exchange & { webStep: WebStep | null; webAnswer: Message | null };

const MODES: { value: AnswerMode; label: string }[] = [
  { value: "document_only", label: "Documents only" },
  { value: "document_web", label: "Documents, then web" },
];

export function Chat({ isAvailable, onOpen }: Props) {
  const [exchanges, setExchanges] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<AnswerMode>("document_only");
  // null while we do not know it. The API decides anyway, this is only for the checkbox.
  const [alwaysAllow, setAlwaysAllow] = useState<boolean | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (exchanges.length > 0 || asking) end.current?.scrollIntoView({ block: "nearest" });
  }, [exchanges, asking]);

  useEffect(() => {
    if (mode === "document_web") {
      loadAllowWebSearch().then(setAlwaysAllow, (reason) => setError(messageOf(reason)));
    }
  }, [mode]);

  const question = draft.trim();
  const isSearchingWeb = exchanges.some((turn) => turn.webStep === "searching");
  const isBusy = asking !== null || isSearchingWeb;

  function update(answerId: string, change: Partial<Turn>) {
    setExchanges((list) =>
      list.map((turn) => (turn.answer.id === answerId ? { ...turn, ...change } : turn)),
    );
  }

  async function startWebSearch(answerId: string, permission: boolean) {
    update(answerId, { webStep: "searching" });
    setError(null);
    try {
      update(answerId, { webAnswer: await searchWeb(answerId, permission), webStep: null });
    } catch (reason) {
      update(answerId, { webStep: "ask" }); // So the student can try again.
      // The setting was switched off in another tab. Then we simply ask.
      if (reason instanceof ApiError && reason.code === "WEB_PERMISSION_REQUIRED") {
        setAlwaysAllow(false);
      } else {
        setError(messageOf(reason));
      }
    }
  }

  async function changeAlwaysAllow(allow: boolean) {
    setError(null);
    setAlwaysAllow(null);
    try {
      await saveAllowWebSearch(allow);
      setAlwaysAllow(allow);
    } catch (reason) {
      setAlwaysAllow(!allow);
      setError(messageOf(reason));
    }
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (question.length < 2 || isBusy) return;
    setAsking(question);
    setDraft("");
    setError(null);
    try {
      const exchange = await ask(question, exchanges.at(-1)?.conversation.id ?? null, mode);
      const webStep = exchange.web_search === "no" ? null : "ask";
      setExchanges((list) => [...list, { ...exchange, webStep, webAnswer: null }]);
      if (exchange.web_search === "allowed") void startWebSearch(exchange.answer.id, false);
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
            disabled={isBusy}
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
            {mode === "document_only"
              ? "Answers come only from your documents. If they do not contain the answer, you will be told so."
              : "Your documents come first. If they do not contain the answer, you can allow a web search."}
          </p>
        )}
        {exchanges.map(({ question: asked, answer, webStep, webAnswer }) => (
          <article key={answer.id} className="space-y-3">
            <QuestionBubble text={asked.content} />
            {asked.understood_as && (
              <p className="text-right text-sm text-muted-foreground">
                Understood as: {asked.understood_as}
              </p>
            )}
            <Answer answer={answer} isAvailable={isAvailable} onOpen={onOpen} />
            {webStep && (
              <WebSearchQuestion
                step={webStep}
                disabled={isBusy}
                onAllow={() => void startWebSearch(answer.id, true)}
                onDecline={() => update(answer.id, { webStep: "declined" })}
              />
            )}
            {webAnswer && <WebAnswer answer={webAnswer} />}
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
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <fieldset className="flex flex-wrap gap-x-4 gap-y-2">
          <legend className="sr-only">Where answers may come from</legend>
          {MODES.map(({ value, label }) => (
            <label key={value} className="flex cursor-pointer items-center gap-1.5">
              <input
                type="radio"
                name="mode"
                value={value}
                checked={mode === value}
                onChange={() => setMode(value)}
                className="accent-primary"
              />
              {label}
            </label>
          ))}
        </fieldset>
        {mode === "document_web" && (
          <label className="flex cursor-pointer items-center gap-1.5 text-muted-foreground">
            <input
              type="checkbox"
              checked={alwaysAllow ?? false}
              disabled={alwaysAllow === null}
              onChange={(event) => void changeAlwaysAllow(event.target.checked)}
              className="accent-primary"
            />
            Search the web without asking me each time
          </label>
        )}
      </div>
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
        <Button type="submit" disabled={question.length < 2 || isBusy}>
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
