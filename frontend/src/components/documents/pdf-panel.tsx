"use client";

import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { type PdfTarget, PdfViewer } from "@/components/documents/pdf-viewer";

type OpenPdf = { documentId: string; name: string; target: PdfTarget };

/**
 * Shows a source next to a chat or a summary. On a phone, it covers the page.
 * Closing it brings the keyboard back to the button that opened it.
 */
export function usePdfPanel(): {
  open: (pdf: OpenPdf) => void;
  /** Without moving the keyboard, for when the page itself changes. */
  hide: () => void;
  panel: ReactNode;
} {
  const [pdf, setPdf] = useState<OpenPdf | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  const documentId = pdf?.documentId;
  useEffect(() => {
    if (documentId) panel.current?.focus();
  }, [documentId]);

  const hide = useCallback(() => setPdf(null), []);

  function open(next: OpenPdf) {
    opener.current = document.activeElement as HTMLElement | null;
    setPdf(next);
  }

  function close() {
    setPdf(null);
    opener.current?.focus();
  }

  return {
    open,
    hide,
    panel: pdf && (
      <div
        ref={panel}
        tabIndex={-1}
        onKeyDown={(event) => event.key === "Escape" && close()}
        className="fixed inset-0 z-30 flex outline-none lg:static lg:w-1/2 lg:border-l"
      >
        <PdfViewer key={pdf.documentId} {...pdf} onClose={close} />
      </div>
    ),
  };
}
