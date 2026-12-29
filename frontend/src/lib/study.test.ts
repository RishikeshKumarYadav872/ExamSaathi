import { expect, test } from "vitest";

import type { Material, MaterialKind } from "./api";
import { itemsOf, KINDS, pagesOf, type StudyForm, subjectOf, toRequest } from "./study";

const CHAPTERS = [
  { title: "Lists", first_page: 1, last_page: 9 },
  { title: "Trees", first_page: 10, last_page: 30 },
];

function form(changes: Partial<StudyForm>): StudyForm {
  return {
    kind: "overview",
    documentId: "a",
    part: "all",
    firstPage: "",
    lastPage: "",
    count: null,
    comparedIds: [],
    topic: "",
    ...changes,
  };
}

test.each<[MaterialKind, string, object]>([
  ["overview", "summary", { document_id: "a", style: "overview" }],
  ["chapters", "summary", { document_id: "a", style: "chapters" }],
  ["notes", "summary", { document_id: "a", style: "notes" }],
  ["multiple_choice", "quiz", { document_id: "a", type: "multiple_choice", count: 10 }],
  ["short_answer", "quiz", { document_id: "a", type: "short_answer", count: 10 }],
  ["important_questions", "quiz", { document_id: "a", type: "important_questions", count: 5 }],
  ["flashcards", "flashcards", { document_id: "a", count: 10 }],
])("%s becomes the right request", (kind, path, body) => {
  expect(toRequest(form({ kind }), [])).toEqual({ path, body });
});

test("a number that the other kind does not offer is not kept", () => {
  const body = (kind: MaterialKind) => toRequest(form({ kind, count: 30 }), []);
  expect(body("flashcards")).toMatchObject({ body: { count: 30 } });
  expect(body("multiple_choice")).toMatchObject({ body: { count: 10 } });
});

test("a chapter or pages limit what is read", () => {
  expect(toRequest(form({ part: "1" }), CHAPTERS)).toMatchObject({
    body: { first_page: 10, last_page: 30 },
  });
  const pages = form({ part: "pages", firstPage: "3", lastPage: "3" });
  expect(toRequest(pages, CHAPTERS)).toMatchObject({ body: { first_page: 3, last_page: 3 } });
});

test.each<[Partial<StudyForm>, RegExp]>([
  [{ documentId: "" }, /Choose a document/],
  [{ part: "7" }, /chapter/],
  [{ part: "pages" }, /first and the last page/],
  [{ part: "pages", firstPage: "5", lastPage: "2" }, /first and the last page/],
  [{ part: "pages", firstPage: "1.5", lastPage: "2" }, /first and the last page/],
  [{ kind: "comparison", comparedIds: ["a"], topic: "trees" }, /two documents/],
  [{ kind: "comparison", comparedIds: ["a", "b"], topic: " " }, /topic/],
])("%o is explained instead of sent", (changes, problem) => {
  expect(toRequest(form(changes), CHAPTERS)).toMatch(problem);
});

test("a comparison sends only documents and topic", () => {
  const compared = form({
    kind: "comparison",
    comparedIds: ["a", "b"],
    topic: " trees ",
    part: "1",
  });
  expect(toRequest(compared, CHAPTERS)).toEqual({
    path: "compare",
    body: { document_ids: ["a", "b"], topic: "trees" },
  });
});

test("names say what it is about", () => {
  const material = {
    documents: [{ id: "a", display_name: "os.pdf" }],
    topic: null,
    first_page: 2,
    last_page: 5,
  } as Material;
  expect(subjectOf(material)).toBe("os.pdf, pages 2–5");
  expect(subjectOf({ ...material, first_page: null, last_page: null })).toBe("os.pdf");
  const two = [...material.documents, { id: "b", display_name: "db.pdf" }];
  expect(subjectOf({ ...material, documents: two, topic: "locks" })).toBe(
    "“locks” in os.pdf, db.pdf",
  );
  expect(pagesOf(4, 4)).toBe("Page 4");
  expect(Object.values(KINDS).every(({ label, about }) => label && about)).toBe(true);
});

test("items are collected from all sections", () => {
  const card = (question: string) => ({ type: "question" as const, question, answer: [] });
  const section = { title: null, first_page: 1, last_page: 2 };
  const point = { type: "point" as const, term: null, text: "x", sources: [] };
  const sections = [
    { ...section, items: [card("1"), point] },
    { ...section, items: [card("2")] },
  ];
  expect(itemsOf(sections, "question").map(({ question }) => question)).toEqual(["1", "2"]);
});
