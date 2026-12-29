import { useCallback, useEffect, useRef, useState } from "react";

import { type Conversation, listConversations, messageOf } from "@/lib/api";

const PAGE = 30;

/** The student's chats, last used first. More are loaded only when they are asked for. */
export function useChats() {
  const [chats, setChats] = useState<{ items: Conversation[]; total: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);

  const load = useCallback(async (offset: number) => {
    const request = ++latest.current;
    try {
      const page = await listConversations(PAGE, offset);
      if (request !== latest.current) return; // A newer request knows better.
      setChats((old) => {
        const before = offset > 0 && old ? old.items : [];
        // A new chat moves all others one place down, so a page can repeat one.
        const known = new Set(before.map(({ id }) => id));
        return { ...page, items: [...before, ...page.items.filter(({ id }) => !known.has(id))] };
      });
      setError(null);
    } catch (reason) {
      if (request === latest.current) setError(messageOf(reason));
    }
  }, []);

  const reload = useCallback(() => load(0), [load]);
  const loaded = chats?.items.length ?? 0;
  const loadMore = useCallback(() => load(loaded), [load, loaded]);

  useEffect(() => {
    const timer = setTimeout(reload, 0);
    return () => clearTimeout(timer);
  }, [reload]);

  return { chats, error, reload, loadMore };
}
