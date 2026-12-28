"use client";

import { type ChangeEvent, useRef, useState } from "react";
import { FileText, Trash2, Upload } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  deleteDocument,
  messageOf,
  retryDocument,
  type StudyDocument,
  uploadDocument,
} from "@/lib/api";

const STATUS = {
  pending: "Waiting",
  processing: "Processing",
  completed: "Ready",
  failed: "Failed",
} as const;

type Props = {
  documents: StudyDocument[] | null;
  error: string | null;
  reload: () => Promise<void>;
  onOpen: (documentId: string) => void;
};

export function DocumentList({ documents, error, reload, onOpen }: Props) {
  const [uploading, setUploading] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const input = useRef<HTMLInputElement>(null);

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = ""; // So the same file can be chosen again after an error.
    setProblems([]);
    // One after another: a bad file does not stop the others.
    for (const [index, file] of files.entries()) {
      setUploading(files.length > 1 ? `Uploading ${index + 1} of ${files.length}…` : "Uploading…");
      try {
        await uploadDocument(file);
      } catch (reason) {
        setProblems((list) => [...list, `${file.name}: ${messageOf(reason)}`]);
      }
      await reload();
    }
    setUploading(null);
  }

  async function change(name: string, action: () => Promise<void>) {
    setProblems([]);
    try {
      await action();
    } catch (reason) {
      setProblems([`${name}: ${messageOf(reason)}`]);
    }
    await reload();
  }

  return (
    <section aria-labelledby="documents-title" className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="documents-title" className="font-medium">
          Your documents
        </h2>
        <Button variant="outline" disabled={uploading !== null} onClick={() => input.current?.click()}>
          <Upload aria-hidden className="size-4" />
          {uploading ?? "Upload PDFs"}
        </Button>
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          aria-label="PDF files"
          onChange={upload}
        />
      </div>
      {error && <Alert>{error}</Alert>}
      {problems.map((problem) => (
        <Alert key={problem}>{problem}</Alert>
      ))}
      {documents === null && !error && (
        <p className="text-sm text-muted-foreground">Loading your documents…</p>
      )}
      {documents?.length === 0 && (
        <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
          Upload a PDF, for example your lecture notes. It must contain real text: scanned pages
          cannot be read yet.
        </p>
      )}
      <ul className="space-y-2">
        {documents?.map((document) => (
          <DocumentItem
            key={document.id}
            document={document}
            onOpen={() => onOpen(document.id)}
            onRetry={() => change(document.display_name, () => retryDocument(document.id))}
            onDelete={() => change(document.display_name, () => deleteDocument(document.id))}
          />
        ))}
      </ul>
    </section>
  );
}

function DocumentItem({
  document,
  onOpen,
  onRetry,
  onDelete,
}: {
  document: StudyDocument;
  onOpen: () => void;
  onRetry: () => Promise<void>;
  onDelete: () => Promise<void>;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const { display_name: name, status, page_count: pages, pages_with_text: readable } = document;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    await action();
    setBusy(false);
    setConfirming(false);
  }

  return (
    <li className="space-y-2 rounded-lg border bg-card p-3 text-sm">
      <div className="flex items-start gap-2">
        <FileText aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <button
            type="button"
            onClick={onOpen}
            className="cursor-pointer text-left font-medium break-words hover:underline"
          >
            {name}
          </button>
          <p className="text-muted-foreground">
            {pages} {pages === 1 ? "page" : "pages"}
          </p>
        </div>
        <Badge role="status" variant={status === "failed" ? "destructive" : "secondary"}>
          {STATUS[status]}
        </Badge>
        <Button
          variant="ghost"
          className="-m-1 p-1.5"
          aria-label={`Delete ${name}`}
          disabled={busy}
          onClick={() => setConfirming(true)}
        >
          <Trash2 aria-hidden className="size-4" />
        </Button>
      </div>
      {document.error_message && <p className="text-destructive">{document.error_message}</p>}
      {document.error_code === "PROCESSING_FAILED" && (
        <Button variant="outline" disabled={busy} onClick={() => run(onRetry)}>
          Try again
        </Button>
      )}
      {status === "completed" && readable !== null && readable < pages && (
        <p className="text-muted-foreground">
          Only {readable} of {pages} pages contain text we can read.
        </p>
      )}
      {confirming && (
        <div className="flex flex-wrap items-center gap-2">
          <span>Delete this document for good?</span>
          <Button variant="danger" disabled={busy} onClick={() => run(onDelete)}>
            Delete
          </Button>
          <Button variant="outline" disabled={busy} onClick={() => setConfirming(false)}>
            Keep
          </Button>
        </div>
      )}
    </li>
  );
}
