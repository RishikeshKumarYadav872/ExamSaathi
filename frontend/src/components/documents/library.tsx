"use client";

import Link from "next/link";
import { type DragEvent, useState } from "react";
import { FileText, GraduationCap, MessageSquare, Pencil, Trash2 } from "lucide-react";

import { Page } from "@/components/app/page";
import { useWorkspace } from "@/components/app/workspace";
import { UploadButton } from "@/components/documents/upload-button";
import { useUpload } from "@/components/documents/use-upload";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClass } from "@/components/ui/button";
import { ConfirmDelete } from "@/components/ui/confirm-delete";
import { RenameForm } from "@/components/ui/rename-form";
import {
  deleteDocument,
  messageOf,
  renameDocument,
  retryDocument,
  type StudyDocument,
} from "@/lib/api";
import { count, formatSize, formatWhen } from "@/lib/format";
import { cn } from "@/lib/utils";

export const STATUS = {
  pending: "Waiting",
  processing: "Processing",
  completed: "Ready",
  failed: "Failed",
} as const;

const MAX_NAME_LENGTH = 200;

export function Library() {
  const { documents, error } = useWorkspace().documents;
  const upload = useUpload();
  const [isOver, setIsOver] = useState(false);

  function drop(event: DragEvent) {
    event.preventDefault();
    setIsOver(false);
    void upload.start(Array.from(event.dataTransfer.files));
  }

  return (
    <Page title="Documents" action={<UploadButton upload={upload} />}>
      {error && <Alert>{error}</Alert>}
      {upload.problems.map((problem) => (
        <Alert key={problem}>{problem}</Alert>
      ))}
      <div
        onDragOver={(event) => {
          event.preventDefault(); // Without this, the browser opens the dropped file.
          setIsOver(true);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsOver(false);
        }}
        onDrop={drop}
        className="space-y-4"
      >
        <p
          className={cn(
            "rounded-xl border border-dashed border-input p-5 text-center text-sm text-muted-foreground transition-colors",
            isOver && "border-ring bg-accent text-foreground",
          )}
        >
          Drop PDF files here, up to 25 MB each. They must contain real text: scanned pages cannot
          be read yet.
        </p>
        {documents === null && !error && (
          <p className="text-sm text-muted-foreground">Loading your documents…</p>
        )}
        <ul className="divide-y overflow-hidden rounded-xl border bg-card empty:hidden">
          {documents?.map((document) => (
            <DocumentItem key={document.id} document={document} />
          ))}
        </ul>
      </div>
    </Page>
  );
}

function DocumentItem({ document }: { document: StudyDocument }) {
  const { documents, startNewChat } = useWorkspace();
  const [open, setOpen] = useState<"rename" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { id, display_name: name, status, page_count: pages, pages_with_text: readable } = document;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setOpen(null);
    } catch (reason) {
      setError(messageOf(reason));
    }
    await documents.reload();
    setBusy(false);
  }

  return (
    <li className="space-y-2 p-3 text-sm sm:px-4">
      <div className="flex items-start gap-3">
        <FileText aria-hidden className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          {open === "rename" ? (
            <RenameForm
              label="New name"
              name={name}
              maxLength={MAX_NAME_LENGTH}
              busy={busy}
              onSave={(value) => void run(() => renameDocument(id, value))}
              onCancel={() => setOpen(null)}
            />
          ) : (
            <Link
              href={`/documents/${id}`}
              prefetch={false}
              className="font-medium break-words underline-offset-4 hover:underline"
            >
              {name}
            </Link>
          )}
          <p className="text-muted-foreground">
            {count(pages, "page")} · {formatSize(document.size_bytes)} · added{" "}
            {formatWhen(document.created_at)}
          </p>
        </div>
        <Badge
          role="status"
          variant={
            status === "failed" ? "destructive" : status === "completed" ? "secondary" : "outline"
          }
          className={cn((status === "pending" || status === "processing") && "animate-pulse")}
        >
          {STATUS[status]}
        </Badge>
      </div>
      <div className="flex flex-wrap items-center gap-1 pl-7">
        {status === "completed" && (
          <>
            <Link
              href={`/chat?document=${id}`}
              onClick={startNewChat}
              className={buttonClass({ variant: "ghost", size: "small" })}
            >
              <MessageSquare aria-hidden className="size-3.5" />
              Ask about this
            </Link>
            <Link
              href={`/learn?document=${id}`}
              className={buttonClass({ variant: "ghost", size: "small" })}
            >
              <GraduationCap aria-hidden className="size-3.5" />
              Learn with this
            </Link>
          </>
        )}
        {document.error_code === "PROCESSING_FAILED" && (
          <Button
            variant="outline"
            size="small"
            disabled={busy}
            onClick={() => void run(() => retryDocument(id))}
          >
            Try again
          </Button>
        )}
        <Button variant="ghost" size="small" disabled={busy} onClick={() => setOpen("rename")}>
          <Pencil aria-hidden className="size-3.5" />
          Rename
        </Button>
        <Button variant="ghost" size="small" disabled={busy} onClick={() => setOpen("delete")}>
          <Trash2 aria-hidden className="size-3.5" />
          Delete
        </Button>
      </div>
      {document.error_message && <p className="text-destructive">{document.error_message}</p>}
      {status === "completed" && readable !== null && readable < pages && (
        <p className="text-muted-foreground">
          Only {readable} of {pages} pages contain text we can read.
        </p>
      )}
      {error && <Alert>{error}</Alert>}
      {open === "delete" && (
        <ConfirmDelete
          question="Delete this document for good? Summaries and quizzes made from it are deleted too. Old answers keep only its name and page."
          busy={busy}
          onDelete={() => void run(() => deleteDocument(id))}
          onKeep={() => setOpen(null)}
        />
      )}
    </li>
  );
}
