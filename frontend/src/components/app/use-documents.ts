import { useCallback, useEffect, useRef, useState } from "react";

import { listDocuments, messageOf, type StudyDocument } from "@/lib/api";

const POLL_MS = 2000;

/** The student's documents. Asks again while one of them is still being processed. */
export function useDocuments() {
  const [documents, setDocuments] = useState<StudyDocument[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const items = await listDocuments();
      // A slow old reply must not bring back a document that was deleted since.
      if (request !== latest.current) return;
      setDocuments(items);
      setError(null);
    } catch (reason) {
      if (request === latest.current) setError(messageOf(reason));
    }
  }, []);

  const isWaiting =
    documents === null ||
    error !== null ||
    documents.some(({ status }) => status === "pending" || status === "processing");

  useEffect(() => {
    if (!isWaiting) return;
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    // The next request starts only after the last one ended, so slow replies cannot pile up.
    async function poll() {
      await reload();
      if (!stopped) timer = setTimeout(poll, POLL_MS);
    }
    timer = setTimeout(poll, documents === null ? 0 : POLL_MS);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
    // Not `documents`: every new list would restart the timer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isWaiting, reload]);

  return { documents, error, reload };
}
