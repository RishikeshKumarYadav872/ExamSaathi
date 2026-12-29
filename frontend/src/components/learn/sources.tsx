import type { Point, Source } from "@/lib/api";

export type OpenSource = (source: Source) => void;

/** Yellow page numbers. Each one opens the PDF at the marked words. */
export function Sources({ sources, onOpen }: { sources: Source[]; onOpen: OpenSource }) {
  return sources.map((source, index) => (
    <button
      key={index}
      type="button"
      title={source.excerpt}
      aria-label={`Source: page ${source.page_number}`}
      onClick={() => onOpen(source)}
      className="ml-1 cursor-pointer rounded bg-marker px-1.5 align-text-top text-xs font-semibold text-marker-foreground hover:brightness-95"
    >
      p. {source.page_number}
    </button>
  ));
}

export function Points({ points, onOpen }: { points: Point[]; onOpen: OpenSource }) {
  if (points.length === 1 && !points[0].term) {
    return (
      <p className="break-words">
        {points[0].text}
        <Sources sources={points[0].sources} onOpen={onOpen} />
      </p>
    );
  }
  return (
    <ul className="list-disc space-y-2 pl-5 marker:text-muted-foreground">
      {points.map(({ term, text, sources }, index) => (
        <li key={index} className="break-words">
          {term && <strong className="font-semibold">{term}: </strong>}
          {text}
          <Sources sources={sources} onOpen={onOpen} />
        </li>
      ))}
    </ul>
  );
}
