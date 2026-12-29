import type { Chapter, Material, MaterialKind, MaterialRequest, MaterialSection } from "./api";

type KindInfo = {
  label: string;
  /** What the student gets, in one line. */
  about: string;
  request: Pick<MaterialRequest, "path" | "body">;
  /** Only for questions and cards. The first number is the default. */
  counts?: number[];
};

export const KINDS: Record<MaterialKind, KindInfo> = {
  overview: {
    label: "Summary",
    about: "The most important points in a short list.",
    request: { path: "summary", body: { style: "overview" } },
  },
  chapters: {
    label: "Chapter summaries",
    about: "The main points of each chapter.",
    request: { path: "summary", body: { style: "chapters" } },
  },
  notes: {
    label: "Revision notes",
    about: "Definitions, rules and steps, sorted by chapter.",
    request: { path: "summary", body: { style: "notes" } },
  },
  multiple_choice: {
    label: "Quiz",
    about: "Multiple-choice questions with instant feedback.",
    request: { path: "quiz", body: { type: "multiple_choice" } },
    counts: [10, 5, 15],
  },
  flashcards: {
    label: "Flashcards",
    about: "Short questions to repeat until you know them all.",
    request: { path: "flashcards", body: {} },
    counts: [10, 20, 30],
  },
  short_answer: {
    label: "Short questions",
    about: "Exam questions with a one-sentence answer.",
    request: { path: "quiz", body: { type: "short_answer" } },
    counts: [10, 5, 15],
  },
  important_questions: {
    label: "Important questions",
    about: "Longer exam questions with the points of a full answer.",
    request: { path: "quiz", body: { type: "important_questions" } },
    counts: [5, 10, 15],
  },
  comparison: {
    label: "Comparison",
    about: "What two to four documents say about one topic.",
    request: { path: "compare", body: {} },
  },
};

export const MAX_COMPARED = 4;

/** What the student filled in. Everything stays when they switch to another kind and back. */
export type StudyForm = {
  kind: MaterialKind;
  documentId: string;
  /** "all", "pages", or the position of a chapter. */
  part: string;
  firstPage: string;
  lastPage: string;
  count: number | null;
  comparedIds: string[];
  topic: string;
};

/** The request for the API, or a sentence that says what is missing. */
export function toRequest(form: StudyForm, chapters: Chapter[]): MaterialRequest | string {
  const { counts, request } = KINDS[form.kind];
  if (form.kind === "comparison") {
    if (form.comparedIds.length < 2) return "Choose at least two documents to compare.";
    const topic = form.topic.trim();
    if (topic.length < 2) return "Write the topic that you want to compare.";
    return { path: request.path, body: { document_ids: form.comparedIds, topic } };
  }
  if (!form.documentId) return "Choose a document.";
  const body: Record<string, unknown> = { document_id: form.documentId, ...request.body };
  if (counts)
    body.count = form.count !== null && counts.includes(form.count) ? form.count : counts[0];
  if (form.part === "pages") {
    const [first, last] = [Number(form.firstPage), Number(form.lastPage)];
    if (!Number.isInteger(first) || !Number.isInteger(last) || first < 1 || last < first) {
      return "Write the first and the last page, for example 10 and 25.";
    }
    Object.assign(body, { first_page: first, last_page: last });
  } else if (form.part !== "all") {
    const chapter = chapters[Number(form.part)];
    if (!chapter) return "Choose a chapter.";
    Object.assign(body, { first_page: chapter.first_page, last_page: chapter.last_page });
  }
  return { path: request.path, body };
}

export function pagesOf(first: number | null, last: number | null): string | null {
  if (first === null || last === null) return null;
  return first === last ? `Page ${first}` : `Pages ${first}–${last}`;
}

/** What a material is about, for lists and headings. */
export function subjectOf(material: Material): string {
  const names = material.documents.map(({ display_name: name }) => name).join(", ");
  const pages = pagesOf(material.first_page, material.last_page)?.toLowerCase();
  if (material.topic) return `“${material.topic}” in ${names}`;
  return pages ? `${names}, ${pages}` : names;
}

export const isRunning = ({ status }: Pick<Material, "status">) =>
  status === "pending" || status === "processing";

/** All items of one type, in the order of the document. */
export function itemsOf<T extends MaterialSection["items"][number]["type"]>(
  sections: MaterialSection[],
  type: T,
) {
  type Item = Extract<MaterialSection["items"][number], { type: T }>;
  return sections.flatMap(({ items }) => items.filter((item): item is Item => item.type === type));
}
