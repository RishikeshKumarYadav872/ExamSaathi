"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useCallback, useState } from "react";
import { ArrowLeft, Trash2 } from "lucide-react";

import { usePolled } from "@/components/app/use-polled";
import { usePdfPanel } from "@/components/documents/pdf-panel";
import { Comparison } from "@/components/learn/comparison";
import { Flashcards } from "@/components/learn/flashcards";
import { OpenQuestions } from "@/components/learn/open-questions";
import { Quiz } from "@/components/learn/quiz";
import type { OpenSource } from "@/components/learn/sources";
import { Summary } from "@/components/learn/summary";
import { Alert } from "@/components/ui/alert";
import { Button, buttonClass } from "@/components/ui/button";
import { ConfirmDelete } from "@/components/ui/confirm-delete";
import {
  deleteMaterial,
  loadMaterial,
  type MaterialDetail,
  messageOf,
  retryMaterial,
} from "@/lib/api";
import { formatMoment } from "@/lib/format";
import { isRunning, itemsOf, KINDS, subjectOf } from "@/lib/study";

export function MaterialPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <MaterialView key={id} id={id} />;
}

function MaterialView({ id }: { id: string }) {
  const router = useRouter();
  const load = useCallback(() => loadMaterial(id), [id]);
  const { data: material, error: loadError, reload } = usePolled(load, isRunning);
  const { open, panel } = usePdfPanel();
  const [isDeleting, setIsDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  const openSource: OpenSource = ({ document_id: documentId, page_number: page, excerpt }) => {
    const name = material?.documents.find((one) => one.id === documentId)?.display_name ?? "PDF";
    open({ documentId, name, target: { page, quote: excerpt } });
  };

  return (
    <div className="flex min-h-0 flex-1">
      <div className="relative min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-4 sm:p-8">
          <div className="flex items-center justify-between gap-2">
            <Link href="/learn" className={buttonClass({ variant: "ghost", size: "small" })}>
              <ArrowLeft aria-hidden className="size-4" />
              All study material
            </Link>
            {material && (
              <Button
                variant="ghost"
                size="small"
                disabled={busy}
                onClick={() => setIsDeleting(true)}
              >
                <Trash2 aria-hidden className="size-3.5" />
                Delete
              </Button>
            )}
          </div>
          {isDeleting && (
            <ConfirmDelete
              question="Delete this for good? Your document stays."
              busy={busy}
              onDelete={() =>
                void run(async () => {
                  await deleteMaterial(id);
                  router.replace("/learn");
                })
              }
              onKeep={() => setIsDeleting(false)}
            />
          )}
          {loadError && <Alert>{loadError}</Alert>}
          {error && <Alert>{error}</Alert>}
          {!material && !loadError && <p className="text-muted-foreground">Loading…</p>}
          {material && (
            <>
              <header className="space-y-1">
                <h1 className="font-heading text-2xl font-semibold tracking-tight">
                  {KINDS[material.kind].label}
                </h1>
                <p className="break-words text-muted-foreground">{subjectOf(material)}</p>
              </header>
              {isRunning(material) && <Working material={material} />}
              {material.status === "failed" && (
                <div className="space-y-3">
                  <Alert>{material.error_message}</Alert>
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await retryMaterial(id);
                        await reload();
                      })
                    }
                  >
                    Try again
                  </Button>
                </div>
              )}
              {material.status === "completed" && (
                <Content material={material} onOpen={openSource} />
              )}
            </>
          )}
        </div>
      </div>
      {panel}
    </div>
  );
}

function Working({ material }: { material: MaterialDetail }) {
  const { steps_done: done, steps_total: total } = material;
  return (
    <div className="space-y-2 text-sm">
      <progress
        aria-label="Progress"
        value={done}
        max={total}
        className="h-1.5 w-full overflow-hidden rounded-full accent-primary [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:bg-primary"
      />
      <p role="status">
        {material.continues_at
          ? `The free AI calls for now are used up. This continues by itself: ${formatMoment(material.continues_at)}.`
          : material.status === "pending"
            ? done > 0
              ? "The AI service is busy. This continues by itself in a few minutes."
              : "Waiting to start…"
            : total > 1
              ? `Reading your document and checking every fact: step ${Math.min(done + 1, total)} of ${total}`
              : "Reading your documents and checking every fact…"}
      </p>
      <p className="text-muted-foreground">You can leave this page. The work goes on.</p>
    </div>
  );
}

function Content({ material, onOpen }: { material: MaterialDetail; onOpen: OpenSource }) {
  const { kind, sections, question_count: wanted } = material;
  const questions = itemsOf(sections, "question");
  const choices = itemsOf(sections, "choice");
  const found = questions.length + choices.length;
  return (
    <>
      <p className="text-sm text-muted-foreground">
        Everything here comes from your {material.documents.length > 1 ? "documents" : "document"}.
        The yellow page numbers open the place where it is written. An AI wrote this, so check the
        source if something matters.
        {wanted !== null &&
          found < wanted &&
          ` You asked for ${wanted}. We found ${found} that your document clearly supports.`}
      </p>
      {kind === "comparison" ? (
        <Comparison
          aspects={itemsOf(sections, "aspect")}
          documents={material.documents}
          onOpen={onOpen}
        />
      ) : kind === "multiple_choice" ? (
        <Quiz questions={choices} onOpen={onOpen} />
      ) : kind === "flashcards" ? (
        <Flashcards cards={questions} onOpen={onOpen} />
      ) : questions.length > 0 ? (
        <OpenQuestions questions={questions} onOpen={onOpen} />
      ) : (
        <Summary sections={sections} onOpen={onOpen} />
      )}
    </>
  );
}
