"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, ExternalLink, Minus, Plus, X } from "lucide-react";
import type { PDFViewer } from "pdfjs-dist/web/pdf_viewer.mjs";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, loadPdf, messageOf } from "@/lib/api";
import { findQuote } from "@/lib/quote";

const FILES = "/pdfjs"; // See scripts/copy-pdfjs.mjs.

/** Where to go. A new object goes there again, also if page and quote are the same. */
export type PdfTarget = { page: number; quote: string | null };

type Props = { documentId: string; name: string; target: PdfTarget; onClose?: () => void };

/** Loaded only when a PDF is opened, because the library is large. */
async function loadLibrary() {
  const pdfjs = await import("pdfjs-dist");
  // The second part looks for the first one in a global variable, so the order matters.
  const viewer = await import("pdfjs-dist/web/pdf_viewer.mjs");
  pdfjs.GlobalWorkerOptions.workerSrc = `${FILES}/pdf.worker.min.mjs`;
  return { pdfjs, viewer };
}

/** Shows a PDF at one page, and marks a quote on it like a text marker. */
export function PdfViewer({ documentId, name, target, onClose }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const [viewer, setViewer] = useState<PDFViewer | null>(null);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(target.page);
  const [isMissing, setIsMissing] = useState(false);

  useEffect(() => {
    const element = container.current!;
    const cleanups: (() => unknown)[] = [];
    let isClosed = false;

    async function open() {
      const [{ pdfjs, viewer: parts }, file] = await Promise.all([
        loadLibrary(),
        loadPdf(documentId),
      ]);
      const data = await file.arrayBuffer();
      if (isClosed) return;
      const loading = pdfjs.getDocument({
        data,
        cMapUrl: `${FILES}/cmaps/`,
        cMapPacked: true,
        standardFontDataUrl: `${FILES}/standard_fonts/`,
        wasmUrl: `${FILES}/wasm/`,
        iccUrl: `${FILES}/iccs/`,
      });
      cleanups.push(() => loading.destroy());
      const pdf = await loading.promise;
      if (isClosed) return;

      const eventBus = new parts.EventBus();
      const linkService = new parts.SimpleLinkService({ eventBus });
      linkService.externalLinkEnabled = false;
      const created = new parts.PDFViewer({
        container: element,
        eventBus,
        linkService,
        // Draws notes and forms as a picture. globals.css hides the layer that would make
        // links and buttons from the file work.
        annotationMode: pdfjs.AnnotationMode.ENABLE,
        enableAutoLinking: false,
        removePageBorders: true,
      });
      eventBus.on("pagesinit", () => {
        created.currentScaleValue = "page-width";
        if (!isClosed) setViewer(created);
      });
      eventBus.on("pagechanging", ({ pageNumber }: { pageNumber: number }) => setPage(pageNumber));
      created.setDocument(pdf);

      const resizing = new ResizeObserver(() => {
        // Hidden pages have no width. Keep a zoom that the student chose.
        if (element.clientWidth > 0 && created.currentScaleValue === "page-width") {
          created.currentScaleValue = "page-width";
        }
      });
      resizing.observe(element);
      cleanups.push(
        () => resizing.disconnect(),
        // Its type does not allow null, but this is how the library removes a document.
        () => created.setDocument(null as unknown as typeof pdf),
      );
      setBlob(file);
    }

    open().catch((reason: unknown) => {
      if (isClosed) return;
      setError(reason instanceof ApiError ? messageOf(reason) : "This PDF cannot be shown here.");
    });
    return () => {
      isClosed = true;
      setViewer(null);
      for (const cleanup of cleanups.reverse()) void cleanup();
    };
  }, [documentId]);

  useEffect(() => {
    if (!viewer) return;
    const box = container.current!;
    const { page: number, quote } = target;
    let shouldScroll = true;

    function mark() {
      if (!quote) return;
      const view = viewer!.getPageView(number - 1) as { div: HTMLElement } | undefined;
      const layer = view?.div.querySelector<HTMLElement>(".textLayer");
      if (!view || !layer) return; // Not drawn yet. The event below will come.
      const first = drawMarks(view.div, layer, quote);
      setIsMissing(first === null);
      if (first && shouldScroll) {
        shouldScroll = false; // Only once. After that, the student scrolls.
        const top = first.getBoundingClientRect().top - box.getBoundingClientRect().top;
        box.scrollTop += top - box.clientHeight / 3;
      }
    }

    // Pages are drawn when they become visible, and again after zooming.
    const onDrawn = ({ pageNumber }: { pageNumber: number }) => pageNumber === number && mark();
    viewer.eventBus.on("textlayerrendered", onDrawn);
    viewer.eventBus.on("pagerendered", onDrawn);
    viewer.scrollPageIntoView({ pageNumber: number });
    mark();
    return () => {
      viewer.eventBus.off("textlayerrendered", onDrawn);
      viewer.eventBus.off("pagerendered", onDrawn);
      removeMarks(box);
      setIsMissing(false);
    };
  }, [viewer, target]);

  function goTo(number: number) {
    viewer?.scrollPageIntoView({ pageNumber: number });
  }

  function openTab() {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    window.open(`${url}#page=${page}`);
    setTimeout(() => URL.revokeObjectURL(url), 60_000); // Frees the memory.
  }

  const pages = viewer?.pagesCount ?? 0;
  return (
    <section aria-label={`PDF: ${name}`} className="flex min-h-0 min-w-0 flex-1 flex-col bg-muted">
      <div className="flex items-center gap-1 border-b bg-card px-2 py-1.5 text-sm">
        <span className="min-w-0 flex-1 truncate px-1 font-medium" title={name}>
          {name}
        </span>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => goTo(page - 1)}
        >
          <ChevronUp aria-hidden className="size-4" />
        </Button>
        <span aria-live="polite" className="whitespace-nowrap text-muted-foreground tabular-nums">
          {pages > 0 ? `${page} / ${pages}` : "…"}
        </span>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Next page"
          disabled={page >= pages}
          onClick={() => goTo(page + 1)}
        >
          <ChevronDown aria-hidden className="size-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Smaller"
          disabled={!viewer}
          onClick={() => viewer?.decreaseScale()}
        >
          <Minus aria-hidden className="size-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Larger"
          disabled={!viewer}
          onClick={() => viewer?.increaseScale()}
        >
          <Plus aria-hidden className="size-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Open in a new tab"
          title="Open in a new tab, for example to print"
          disabled={!blob}
          onClick={openTab}
        >
          <ExternalLink aria-hidden className="size-4" />
        </Button>
        {onClose && (
          <Button variant="ghost" size="icon" aria-label="Close the PDF" onClick={onClose}>
            <X aria-hidden className="size-4" />
          </Button>
        )}
      </div>
      {isMissing && (
        <p role="status" className="border-b bg-card px-3 py-2 text-sm text-muted-foreground">
          The quote is on page {target.page}, but it could not be marked.
        </p>
      )}
      {error && (
        <div className="p-3">
          <Alert>{error}</Alert>
        </div>
      )}
      <div className="relative min-h-0 flex-1">
        {!viewer && !error && <p className="p-4 text-sm text-muted-foreground">Opening the PDF…</p>}
        <div
          ref={container}
          tabIndex={0}
          aria-label="Pages"
          className="absolute inset-0 overflow-auto pt-3 outline-none"
        >
          <div className="pdfViewer" />
        </div>
      </div>
    </section>
  );
}

function removeMarks(element: HTMLElement) {
  element.querySelectorAll(".quote-marks").forEach((marks) => marks.remove());
}

/** Draws yellow boxes over the quote. Returns the first one, or null if it was not found. */
function drawMarks(page: HTMLElement, layer: HTMLElement, quote: string): HTMLElement | null {
  removeMarks(page);
  const nodes: Text[] = [];
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  const parts = findQuote(
    nodes.map((node) => node.data),
    quote,
  );
  if (!parts) return null;

  const marks = document.createElement("div");
  marks.className = "quote-marks";
  marks.ariaHidden = "true";
  const frame = page.getBoundingClientRect();
  for (const { piece, start, end } of parts) {
    const range = document.createRange();
    range.setStart(nodes[piece], start);
    range.setEnd(nodes[piece], end);
    for (const box of range.getClientRects()) {
      const mark = document.createElement("div");
      // In percent, so the marks stay in place while the page is zoomed.
      mark.style.left = `${((box.left - frame.left) / frame.width) * 100}%`;
      mark.style.top = `${((box.top - frame.top) / frame.height) * 100}%`;
      mark.style.width = `${(box.width / frame.width) * 100}%`;
      mark.style.height = `${(box.height / frame.height) * 100}%`;
      marks.append(mark);
    }
  }
  page.append(marks);
  return marks.firstElementChild as HTMLElement | null;
}
