"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  type FormEvent,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { ArrowUp, Square } from "lucide-react";

import { useWorkspace } from "@/components/app/workspace";
import { Answer } from "@/components/chat/answer";
import { DocumentPicker } from "@/components/chat/document-picker";
import { Progress } from "@/components/chat/progress";
import { WebAnswer } from "@/components/chat/web-answer";
import { WebSearchQuestion } from "@/components/chat/web-search";
import { type PdfTarget, PdfViewer } from "@/components/documents/pdf-viewer";
import { UploadButton } from "@/components/documents/upload-button";
import { useUpload } from "@/components/documents/use-upload";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  type AnswerMode,
  ApiError,
  ask,
  type DocumentCitation,
  loadConversation,
  messageOf,
  searchWeb,
  type Step,
} from "@/lib/api";
import { toTurns, type Turn } from "@/lib/turns";

/** What the student waits for: an answer to a new question, or a web search for an old one. */
type Work = { question: string } | { answerId: string };

type OpenPdf = { documentId: string; name: string; target: PdfTarget };

const MODES: { value: AnswerMode; label: string }[] = [
  { value: "document_only", label: "Documents only" },
  { value: "document_web", label: "Documents, then web" },
];

export function Chat() {
  const { profile, setProfile, documents: list, chats, newChats } = useWorkspace();
  const upload = useUpload();
  const parameters = useSearchParams();
  const id = parameters.get("id");
  const wanted = parameters.get("document");

  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<AnswerMode>("document_only");
  const [selected, setSelected] = useState<string[] | null>(wanted ? [wanted] : null);
  const [work, setWork] = useState<Work | null>(null);
  const [step, setStep] = useState<Step | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [pdf, setPdf] = useState<OpenPdf | null>(null);

  /** The chat on the screen. After the first answer it is known before the address changes. */
  const shown = useRef<string | null>(null);
  /** Counts the chats that were opened. Late results for an older one are ignored. */
  const visit = useRef(0);
  const request = `${newChats} ${wanted}`;
  const lastRequest = useRef(request);
  /** Next.js keeps this page alive while another one is shown. Then the address is not ours. */
  const isVisible = useRef(false);
  const needsAddress = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const lastTurn = useRef<HTMLElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  useLayoutEffect(() => {
    isVisible.current = true;
    return () => {
      isVisible.current = false;
    };
  }, []);

  /** Shows another chat. A running answer is not stopped: it will be in the history. */
  const open = useCallback(async (chatId: string | null, documentId: string | null) => {
    const current = ++visit.current;
    shown.current = chatId;
    needsAddress.current = false;
    controller.current = null;
    setTurns([]);
    setDraft("");
    setWork(null);
    setError(null);
    setNote(null);
    setPdf(null);
    setMode("document_only");
    setSelected(documentId ? [documentId] : null);
    setLoading(chatId !== null);
    if (chatId === null) return;
    try {
      const { messages } = await loadConversation(chatId);
      if (current === visit.current) setTurns(toTurns(messages));
    } catch (reason) {
      if (current !== visit.current) return;
      shown.current = null; // Not a chat that could go on.
      setError(messageOf(reason));
    }
    if (current === visit.current) setLoading(false);
  }, []);

  useEffect(() => {
    const isNewRequest = request !== lastRequest.current;
    lastRequest.current = request;
    if (id === shown.current && (id !== null || !isNewRequest)) return;
    if (id === null && !isNewRequest && needsAddress.current) {
      // The first answer arrived while the student was looking at another page.
      needsAddress.current = false;
      window.history.replaceState(null, "", `/chat?id=${shown.current}`);
      return;
    }
    void open(id, wanted);
  }, [id, wanted, request, open]);

  useEffect(() => {
    if (work && "question" in work) end.current?.scrollIntoView({ block: "nearest" });
    else lastTurn.current?.scrollIntoView({ block: "start" });
  }, [turns.length, work]);

  const openPdfId = pdf?.documentId;
  useEffect(() => {
    if (openPdfId) panel.current?.focus();
  }, [openPdfId]);

  const ready = list.documents?.filter(({ status }) => status === "completed") ?? [];
  // A document can be deleted after it was chosen.
  const chosen =
    selected && selected.filter((item) => ready.some((document) => document.id === item));
  const question = draft.trim();
  const canAsk =
    question.length >= 2 && !work && !loading && ready.length > 0 && chosen?.length !== 0;

  function update(answerId: string, change: Partial<Turn>) {
    setTurns((old) =>
      old.map((turn) => (turn.answer.id === answerId ? { ...turn, ...change } : turn)),
    );
  }

  /** Does one thing at a time, shows its progress, and lets the Stop button end it. */
  async function run(
    next: Work,
    action: (
      onStep: (step: Step) => void,
      signal: AbortSignal,
      isOpen: () => boolean,
    ) => Promise<void>,
    onError: (reason: unknown) => void,
  ) {
    const current = visit.current;
    const isOpen = () => current === visit.current;
    const abort = new AbortController();
    controller.current = abort;
    setWork(next);
    setStep(null);
    setError(null);
    setNote(null);
    try {
      await action((now) => isOpen() && setStep(now), abort.signal, isOpen);
    } catch (reason) {
      if (isOpen()) {
        onError(reason);
        if (reason instanceof ApiError && reason.code === "STOPPED") {
          setNote("Stopped. No answer was saved.");
        } else {
          setError(messageOf(reason));
        }
      }
    }
    if (isOpen()) setWork(null);
    void chats.reload();
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canAsk) return;
    let toSearch: string | null = null;
    setDraft("");
    await run(
      { question },
      async (onStep, signal, isOpen) => {
        const {
          conversation,
          question: asked,
          answer,
          web_search: web,
        } = await ask(question, {
          conversationId: shown.current,
          documentIds: chosen,
          mode,
          onStep,
          signal,
        });
        if (!isOpen()) return;
        if (shown.current === null) {
          shown.current = conversation.id;
          if (isVisible.current)
            window.history.replaceState(null, "", `/chat?id=${conversation.id}`);
          else needsAddress.current = true;
        }
        const turn = { question: asked, answer, webAnswer: null, canSearchWeb: web === "ask" };
        setTurns((old) => [...old.map((one) => ({ ...one, canSearchWeb: false })), turn]);
        if (web === "allowed") toSearch = answer.id;
      },
      () => setDraft((typed) => typed || question), // Nobody should have to type it again.
    );
    if (toSearch) await startWebSearch(toSearch, false);
  }

  async function startWebSearch(answerId: string, permission: boolean) {
    await run(
      { answerId },
      async (onStep, signal, isOpen) => {
        const webAnswer = await searchWeb(answerId, permission, onStep, signal);
        if (isOpen()) update(answerId, { webAnswer, canSearchWeb: false });
      },
      (reason) => {
        update(answerId, { canSearchWeb: true }); // So the student can try again.
        // The setting was switched off in another tab. Then we ask, like everywhere else.
        if (reason instanceof ApiError && reason.code === "WEB_PERMISSION_REQUIRED") {
          setProfile({ ...profile, allow_web_search: false });
        }
      },
    );
  }

  function onKeyDown(event: KeyboardEvent) {
    // While typing Hindi, Enter can also mean "accept this word".
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  }

  function isAvailable({ document_id: documentId }: DocumentCitation) {
    if (documentId === null) return false;
    return list.documents === null || list.documents.some((document) => document.id === documentId);
  }

  function openCitation({
    document_id: documentId,
    document_name: name,
    page_number: page,
    excerpt,
  }: DocumentCitation) {
    if (documentId === null) return;
    opener.current = document.activeElement as HTMLElement | null;
    setPdf({ documentId, name, target: { page, quote: excerpt } });
  }

  const isEmpty = turns.length === 0 && !work && !loading;
  return (
    <div className="flex min-h-0 flex-1">
      <section aria-label="Chat" className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div
            aria-live="polite"
            className="mx-auto flex min-h-full max-w-3xl flex-col gap-8 p-4 sm:p-6"
          >
            {loading && <p className="text-muted-foreground">Loading the chat…</p>}
            {isEmpty && (
              <Welcome mode={mode} hasDocuments={list.documents === null || ready.length > 0} />
            )}
            {turns.map(({ question: asked, answer, webAnswer, canSearchWeb }, index) => (
              <article
                key={answer.id}
                ref={index === turns.length - 1 ? lastTurn : undefined}
                className="scroll-mt-4 space-y-3"
              >
                <QuestionBubble text={asked.content} />
                {asked.understood_as && (
                  <p className="text-right text-sm text-muted-foreground">
                    Understood as: {asked.understood_as}
                  </p>
                )}
                <Answer answer={answer} isAvailable={isAvailable} onOpen={openCitation} />
                {work && "answerId" in work && work.answerId === answer.id ? (
                  <Progress step={step} isWeb />
                ) : (
                  canSearchWeb && (
                    <WebSearchQuestion
                      disabled={work !== null}
                      onAllow={() => void startWebSearch(answer.id, true)}
                      onDecline={() => update(answer.id, { canSearchWeb: false })}
                    />
                  )
                )}
                {webAnswer && <WebAnswer answer={webAnswer} />}
              </article>
            ))}
            {work && "question" in work && (
              <div className="space-y-3">
                <QuestionBubble text={work.question} />
                <Progress step={step} isWeb={false} />
              </div>
            )}
            <div ref={end} />
          </div>
        </div>

        <div className="mx-auto w-full max-w-3xl space-y-2 px-4 pb-4 sm:px-6">
          {error && <Alert>{error}</Alert>}
          {list.error && <Alert>{list.error}</Alert>}
          {upload.problems.map((problem) => (
            <Alert key={problem}>{problem}</Alert>
          ))}
          {note && (
            <p role="status" className="text-sm text-muted-foreground">
              {note}
            </p>
          )}
          {chosen?.length === 0 && ready.length > 0 && (
            <p className="text-sm text-muted-foreground">
              Choose at least one document to search in.
            </p>
          )}
          <form
            onSubmit={submit}
            className="rounded-2xl border border-input bg-card focus-within:ring-3 focus-within:ring-ring/40"
          >
            <textarea
              aria-label="Your question"
              placeholder={turns.length > 0 ? "Ask a follow-up question" : "Ask a question"}
              rows={2}
              maxLength={1000}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onKeyDown}
              className="block w-full resize-none bg-transparent px-4 pt-3 outline-none"
            />
            <div className="flex items-end gap-2 p-2">
              <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-2 text-xs">
                <DocumentPicker documents={ready} selected={chosen} onChange={setSelected} />
                <UploadButton upload={upload} variant="ghost" size="small">
                  Add PDFs
                </UploadButton>
                <fieldset className="flex flex-wrap gap-x-3 gap-y-1 px-1">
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
              </div>
              {work ? (
                <Button
                  size="icon"
                  aria-label="Stop"
                  title="Stop"
                  onClick={() => controller.current?.abort()}
                >
                  <Square aria-hidden className="size-3.5 fill-current" />
                </Button>
              ) : (
                <Button type="submit" size="icon" aria-label="Ask" title="Ask" disabled={!canAsk}>
                  <ArrowUp aria-hidden className="size-4" />
                </Button>
              )}
            </div>
          </form>
          {mode === "document_web" && (
            <p className="text-xs text-muted-foreground">
              {profile.allow_web_search
                ? "If your documents are not enough, the web is searched without asking. "
                : "If your documents are not enough, you will be asked before the web is searched. "}
              <Link href="/settings" className="underline underline-offset-4">
                Change this
              </Link>
            </p>
          )}
        </div>
      </section>

      {pdf && (
        <div
          ref={panel}
          tabIndex={-1}
          onKeyDown={(event) => event.key === "Escape" && closePdf()}
          className="fixed inset-0 z-30 flex outline-none lg:static lg:w-1/2 lg:border-l"
        >
          <PdfViewer key={pdf.documentId} {...pdf} onClose={closePdf} />
        </div>
      )}
    </div>
  );

  function closePdf() {
    setPdf(null);
    opener.current?.focus();
  }
}

function Welcome({ mode, hasDocuments }: { mode: AnswerMode; hasDocuments: boolean }) {
  return (
    <div className="m-auto max-w-md space-y-3 text-center">
      <h1 className="font-heading text-2xl font-semibold text-balance">
        {hasDocuments ? "What do you want to know?" : "Add a PDF to begin"}
      </h1>
      <p className="text-pretty text-muted-foreground">
        {!hasDocuments
          ? "Answers come from your own documents, so there must be at least one that is ready."
          : mode === "document_only"
            ? "Answers come only from your documents. If they do not contain the answer, you will be told so."
            : "Your documents come first. The web is never mixed into an answer from your documents."}
      </p>
    </div>
  );
}

function QuestionBubble({ text }: { text: string }) {
  return (
    <p className="ml-auto w-fit max-w-[85%] rounded-2xl bg-secondary px-4 py-2 break-words whitespace-pre-wrap text-secondary-foreground">
      {text}
    </p>
  );
}
