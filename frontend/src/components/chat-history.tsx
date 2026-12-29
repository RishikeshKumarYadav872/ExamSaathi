"use client";

import Link from "next/link";
import { useState } from "react";
import { MessageSquarePlus, Pencil, Trash2 } from "lucide-react";

import { Page } from "@/components/app/page";
import { useWorkspace } from "@/components/app/workspace";
import { Alert } from "@/components/ui/alert";
import { Button, buttonClass } from "@/components/ui/button";
import { ConfirmDelete } from "@/components/ui/confirm-delete";
import { RenameForm } from "@/components/ui/rename-form";
import { type Conversation, deleteConversation, messageOf, renameConversation } from "@/lib/api";
import { count, formatWhen } from "@/lib/format";

const MAX_TITLE_LENGTH = 100;

export function ChatHistory() {
  const { chats: history, startNewChat } = useWorkspace();
  const { chats, error, loadMore } = history;
  const [loading, setLoading] = useState(false);

  return (
    <Page
      title="Chat history"
      action={
        <Link href="/chat" onClick={startNewChat} className={buttonClass()}>
          <MessageSquarePlus aria-hidden className="size-4" />
          New chat
        </Link>
      }
    >
      {error && <Alert>{error}</Alert>}
      {chats === null && !error && (
        <p className="text-sm text-muted-foreground">Loading your chats…</p>
      )}
      {chats?.total === 0 && (
        <p className="rounded-xl border border-dashed border-input p-5 text-sm text-muted-foreground">
          No chats yet. Every question you ask is saved here with its answer.
        </p>
      )}
      <ul className="divide-y overflow-hidden rounded-xl border bg-card empty:hidden">
        {chats?.items.map((chat) => (
          <ChatItem key={chat.id} chat={chat} />
        ))}
      </ul>
      {chats && chats.items.length < chats.total && (
        <Button
          variant="outline"
          disabled={loading}
          onClick={async () => {
            setLoading(true);
            await loadMore();
            setLoading(false);
          }}
        >
          Show more ({count(chats.total - chats.items.length, "older chat")})
        </Button>
      )}
    </Page>
  );
}

function ChatItem({ chat }: { chat: Conversation }) {
  const { chats } = useWorkspace();
  const [open, setOpen] = useState<"rename" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setOpen(null);
      await chats.reload();
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  return (
    <li className="space-y-2 p-3 text-sm sm:px-4">
      {open === "rename" ? (
        <RenameForm
          label="New title"
          name={chat.title}
          maxLength={MAX_TITLE_LENGTH}
          busy={busy}
          onSave={(title) => void run(() => renameConversation(chat.id, title))}
          onCancel={() => setOpen(null)}
        />
      ) : (
        <div className="flex items-center gap-2">
          <Link
            href={`/chat?id=${chat.id}`}
            prefetch={false}
            className="min-w-0 flex-1 font-medium break-words underline-offset-4 hover:underline"
          >
            {chat.title}
          </Link>
          <time dateTime={chat.updated_at} className="shrink-0 text-muted-foreground">
            {formatWhen(chat.updated_at)}
          </time>
          <Button
            variant="ghost"
            size="icon"
            aria-label={`Rename ${chat.title}`}
            disabled={busy}
            onClick={() => setOpen("rename")}
          >
            <Pencil aria-hidden className="size-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label={`Delete ${chat.title}`}
            disabled={busy}
            onClick={() => setOpen("delete")}
          >
            <Trash2 aria-hidden className="size-4" />
          </Button>
        </div>
      )}
      {error && <Alert>{error}</Alert>}
      {open === "delete" && (
        <ConfirmDelete
          question="Delete this chat for good?"
          busy={busy}
          onDelete={() => void run(() => deleteConversation(chat.id))}
          onKeep={() => setOpen(null)}
        />
      )}
    </li>
  );
}
