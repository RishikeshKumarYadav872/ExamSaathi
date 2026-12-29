"use client";

import { createContext, type ReactNode, use, useCallback, useEffect, useState } from "react";

import { useChats } from "@/components/app/use-chats";
import { useDocuments } from "@/components/app/use-documents";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  hasSession,
  loadProfile,
  logout,
  messageOf,
  type Profile,
  restoreSession,
  setSessionEndHandler,
} from "@/lib/api";

type Workspace = {
  profile: Profile;
  setProfile: (profile: Profile) => void;
  documents: ReturnType<typeof useDocuments>;
  chats: ReturnType<typeof useChats>;
  /** Counts the clicks on "New chat". The chat page can be open already, and must notice. */
  newChats: number;
  startNewChat: () => void;
  leave: () => Promise<void>;
};

const Context = createContext<Workspace | null>(null);

export function useWorkspace(): Workspace {
  const workspace = use(Context);
  if (!workspace) throw new Error("This part works only inside <WorkspaceGate>.");
  return workspace;
}

/**
 * Loads the whole page again, not only a new view. Next.js keeps the last pages in memory, and
 * on a shared computer nobody must find the notes of the student before them.
 */
function goToLogin(hasEnded: boolean) {
  const next = encodeURIComponent(window.location.pathname + window.location.search);
  window.location.replace(`/login?next=${next}${hasEnded ? "&ended=1" : ""}`);
}

/** Shows its children only to a student who is logged in. The API checks every request anyway. */
export function WorkspaceGate({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);

  const enter = useCallback(async () => {
    try {
      if (!hasSession() && !(await restoreSession())) return goToLogin(false);
      setProfile(await loadProfile());
    } catch (reason) {
      setError(messageOf(reason));
    }
  }, []);

  useEffect(() => {
    setSessionEndHandler(() => goToLogin(true));
    const timer = setTimeout(enter, 0);
    // The "Back" button can bring back a whole page from the browser's memory, also after a
    // logout. Loading it again asks for the login first.
    const onShow = (event: PageTransitionEvent) => event.persisted && window.location.reload();
    window.addEventListener("pageshow", onShow);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pageshow", onShow);
    };
  }, [enter]);

  if (profile) {
    return (
      <Loaded profile={profile} setProfile={setProfile}>
        {children}
      </Loaded>
    );
  }
  return (
    <div className="m-auto flex max-w-sm flex-col items-center gap-3 p-6">
      {error ? (
        <>
          <Alert>{error}</Alert>
          <Button
            variant="outline"
            onClick={() => {
              setError(null);
              void enter();
            }}
          >
            Try again
          </Button>
        </>
      ) : (
        <p className="text-muted-foreground">Loading…</p>
      )}
    </div>
  );
}

function Loaded({
  profile,
  setProfile,
  children,
}: {
  profile: Profile;
  setProfile: (profile: Profile) => void;
  children: ReactNode;
}) {
  const documents = useDocuments();
  const chats = useChats();
  const [newChats, setNewChats] = useState(0);

  const workspace: Workspace = {
    profile,
    setProfile,
    documents,
    chats,
    newChats,
    startNewChat: () => setNewChats((count) => count + 1),
    leave: async () => {
      await logout();
      window.location.replace("/");
    },
  };
  return <Context value={workspace}>{children}</Context>;
}
