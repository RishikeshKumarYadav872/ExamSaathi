import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, messageOf } from "@/lib/api";

const POLL_MS = 2000;

/**
 * Loads something each time the page is shown, and again and again while it still changes.
 * `load` and `isChanging` must stay the same functions.
 */
export function usePolled<T>(load: () => Promise<T>, isChanging: (data: T) => boolean) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** Such as "does not exist". Asking again would not help. */
  const [isFinal, setIsFinal] = useState(false);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const loaded = await load();
      // A slow old reply must not bring back something that was deleted since.
      if (request !== latest.current) return;
      setData(loaded);
      setError(null);
      setIsFinal(false);
    } catch (reason) {
      if (request !== latest.current) return;
      setError(messageOf(reason));
      setIsFinal(reason instanceof ApiError && (reason.status === 404 || reason.status === 422));
    }
  }, [load]);

  useEffect(() => {
    const timer = setTimeout(reload, 0);
    return () => clearTimeout(timer);
  }, [reload]);

  const isWaiting = !isFinal && (error !== null || (data !== null && isChanging(data)));
  useEffect(() => {
    if (!isWaiting) return;
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    // The next request starts only after the last one ended, so slow replies cannot pile up.
    async function poll() {
      await reload();
      if (!stopped) timer = setTimeout(poll, POLL_MS);
    }
    timer = setTimeout(poll, POLL_MS);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [isWaiting, reload]);

  return { data, error, reload };
}
