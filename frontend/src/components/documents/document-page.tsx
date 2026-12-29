"use client";

import Link from "next/link";
import { use } from "react";
import { ArrowLeft, GraduationCap, MessageSquare } from "lucide-react";

import { useWorkspace } from "@/components/app/workspace";
import { type PdfTarget, PdfViewer } from "@/components/documents/pdf-viewer";
import { Alert } from "@/components/ui/alert";
import { buttonClass } from "@/components/ui/button";

const START: PdfTarget = { page: 1, quote: null };

export function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { documents: list, startNewChat } = useWorkspace();
  const document = list.documents?.find((item) => item.id === id);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between gap-2 border-b px-3 py-2">
        <Link href="/documents" className={buttonClass({ variant: "ghost" })}>
          <ArrowLeft aria-hidden className="size-4" />
          All documents
        </Link>
        {document?.status === "completed" && (
          <div className="flex flex-wrap justify-end gap-2">
            <Link href={`/learn?document=${id}`} className={buttonClass({ variant: "outline" })}>
              <GraduationCap aria-hidden className="size-4" />
              Learn with this
            </Link>
            <Link
              href={`/chat?document=${id}`}
              onClick={startNewChat}
              className={buttonClass({ variant: "outline" })}
            >
              <MessageSquare aria-hidden className="size-4" />
              Ask about this
            </Link>
          </div>
        )}
      </div>
      {document ? (
        <PdfViewer documentId={id} name={document.display_name} target={START} />
      ) : (
        <div className="p-4">
          {list.error && <Alert>{list.error}</Alert>}
          {list.documents ? (
            <Alert>This document does not exist.</Alert>
          ) : (
            !list.error && "Loading…"
          )}
        </div>
      )}
    </div>
  );
}
