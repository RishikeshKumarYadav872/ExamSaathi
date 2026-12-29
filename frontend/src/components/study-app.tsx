"use client";

import { useCallback, useEffect, useState } from "react";

import { AuthForm } from "@/components/auth-form";
import { Chat } from "@/components/chat";
import { DocumentList } from "@/components/document-list";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useDocuments } from "@/components/use-documents";
import {
  type DocumentCitation,
  loadPdf,
  logout,
  messageOf,
  restoreSession,
  setSessionEndHandler,
} from "@/lib/api";

type Session = "checking" | "logged-out" | "logged-in";

export function StudyApp() {
  const [session, setSession] = useState<Session>("checking");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setSessionEndHandler(() => {
      setNotice("Your session has ended. Please log in again.");
      setSession("logged-out");
    });
    restoreSession().then(
      (restored) => setSession(restored ? "logged-in" : "logged-out"),
      (reason) => {
        setNotice(messageOf(reason));
        setSession("logged-out");
      },
    );
  }, []);

  if (session === "checking") {
    return <p className="m-auto p-6 text-muted-foreground">Loading…</p>;
  }
  if (session === "logged-out") {
    return (
      <AuthForm
        notice={notice}
        onLogin={() => {
          setNotice(null);
          setSession("logged-in");
        }}
      />
    );
  }
  // Leaving this removes all documents and answers of the student from the page.
  return <Workspace onLogout={() => setSession("logged-out")} />;
}

function Workspace({ onLogout }: { onLogout: () => void }) {
  const { documents, error: listError, reload } = useDocuments();
  const [error, setError] = useState<string | null>(null);

  const isAvailable = useCallback(
    ({ document_id: id }: DocumentCitation) => documents?.some((document) => document.id === id) ?? false,
    [documents],
  );

  async function open(documentId: string, page = 1) {
    setError(null);
    // Open the tab during the click. Browsers block tabs that a script opens later.
    const tab = window.open("about:blank");
    if (!tab) {
      setError("Your browser blocked the new tab. Allow pop-ups for this site and try again.");
      return;
    }
    try {
      const url = URL.createObjectURL(await loadPdf(documentId));
      tab.location.replace(`${url}#page=${page}`);
      setTimeout(() => URL.revokeObjectURL(url), 60_000); // Frees the memory.
    } catch (reason) {
      tab.close();
      setError(messageOf(reason));
    }
  }

  async function leave() {
    setError(null);
    try {
      await logout();
      onLogout();
    } catch (reason) {
      setError(messageOf(reason));
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 p-4 lg:h-dvh lg:flex-none">
      <header className="flex items-center justify-between">
        <h1 className="text-xl font-semibold tracking-tight">ExamSaathi</h1>
        <Button variant="ghost" onClick={leave}>
          Log out
        </Button>
      </header>
      {error && <Alert>{error}</Alert>}
      <main className="flex min-h-0 flex-1 flex-col gap-6 lg:flex-row">
        <div className="lg:w-80 lg:shrink-0 lg:overflow-y-auto">
          <DocumentList documents={documents} error={listError} reload={reload} onOpen={open} />
        </div>
        <Chat isAvailable={isAvailable} onOpen={open} />
      </main>
    </div>
  );
}
