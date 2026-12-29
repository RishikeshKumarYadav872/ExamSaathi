"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { MessageSquarePlus } from "lucide-react";

import { Page } from "@/components/app/page";
import { useWorkspace } from "@/components/app/workspace";
import { UploadButton } from "@/components/documents/upload-button";
import { useUpload } from "@/components/documents/use-upload";
import { Alert } from "@/components/ui/alert";
import { buttonClass } from "@/components/ui/button";
import { count, formatWhen } from "@/lib/format";

const SHOWN = 5;

export function Dashboard() {
  const { profile, documents: list, chats: history, startNewChat } = useWorkspace();
  const upload = useUpload();
  const { documents } = list;
  const { chats } = history;
  const ready = documents?.filter(({ status }) => status === "completed") ?? [];
  const waiting =
    documents?.filter(({ status }) => status === "pending" || status === "processing") ?? [];
  const pages = ready.reduce((sum, document) => sum + (document.pages_with_text ?? 0), 0);

  return (
    <Page
      title={`Hello, ${profile.full_name}`}
      action={
        <div className="flex flex-wrap gap-2">
          <UploadButton upload={upload} variant="outline" />
          {ready.length > 0 && (
            <Link href="/chat" onClick={startNewChat} className={buttonClass()}>
              <MessageSquarePlus aria-hidden className="size-4" />
              Ask a question
            </Link>
          )}
        </div>
      }
    >
      {[list.error, history.error, ...upload.problems].map(
        (problem) => problem && <Alert key={problem}>{problem}</Alert>,
      )}
      {documents && (
        <p className="font-heading text-lg leading-relaxed text-pretty">
          {ready.length > 0 ? (
            <>
              You can ask about <span className="marked">{count(pages, "page")}</span> from{" "}
              {count(ready.length, "document")}.
            </>
          ) : waiting.length > 0 ? (
            "Your first document is being read. You can ask questions as soon as it is ready."
          ) : (
            "Upload your lecture notes or a chapter as a PDF, then ask your first question."
          )}
          {ready.length > 0 &&
            waiting.length > 0 &&
            ` ${count(waiting.length, "more is", "more are")} being read.`}
        </p>
      )}
      <div className="grid gap-6 md:grid-cols-2">
        <Panel
          title="Continue a chat"
          href="/history"
          isEmpty={chats?.total === 0}
          empty="Your chats will appear here."
        >
          {chats?.items.slice(0, SHOWN).map((chat) => (
            <Row
              key={chat.id}
              href={`/chat?id=${chat.id}`}
              name={chat.title}
              note={formatWhen(chat.updated_at)}
            />
          ))}
        </Panel>
        <Panel
          title="Newest documents"
          href="/documents"
          isEmpty={documents?.length === 0}
          empty="No documents yet."
        >
          {documents?.slice(0, SHOWN).map((document) => (
            <Row
              key={document.id}
              href={`/documents/${document.id}`}
              name={document.display_name}
              note={document.status === "failed" ? "Failed" : count(document.page_count, "page")}
            />
          ))}
        </Panel>
      </div>
    </Page>
  );
}

function Panel({
  title,
  href,
  isEmpty,
  empty,
  children,
}: {
  title: string;
  href: string;
  isEmpty: boolean | undefined;
  empty: string;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border bg-card p-4 text-sm">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h2 className="font-medium">{title}</h2>
        {!isEmpty && (
          <Link href={href} className="text-muted-foreground underline-offset-4 hover:underline">
            Show all
          </Link>
        )}
      </div>
      {isEmpty ? <p className="text-muted-foreground">{empty}</p> : <ul>{children}</ul>}
    </section>
  );
}

function Row({ href, name, note }: { href: string; name: string; note: string }) {
  return (
    <li>
      <Link
        href={href}
        prefetch={false}
        className="-mx-2 flex items-baseline gap-3 rounded-lg px-2 py-2 hover:bg-accent"
      >
        <span className="min-w-0 flex-1 truncate">{name}</span>
        <span className="shrink-0 text-muted-foreground">{note}</span>
      </Link>
    </li>
  );
}
