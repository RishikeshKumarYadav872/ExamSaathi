import { expect, test } from "vitest";

import type { Message } from "./api";
import { toTurns } from "./turns";

function message(id: string, changes: Partial<Message>): Message {
  return {
    id,
    role: "assistant",
    content: id,
    understood_as: null,
    mode: null,
    answer_status: null,
    source_type: null,
    web_answer_to: null,
    web_query: null,
    citations: [],
    ...changes,
  };
}

const question = (id: string, mode: Message["mode"] = "document_web") =>
  message(id, { role: "user", mode });
const answer = (id: string, status: Message["answer_status"] = "not_found") =>
  message(id, { source_type: "documents", answer_status: status });
const web = (id: string, to: string) =>
  message(id, { source_type: "web", answer_status: "answered", web_answer_to: to });

test("web answers go to the question they belong to", () => {
  // The first web search was allowed only after the second question.
  const turns = toTurns([
    question("q1"),
    answer("a1"),
    question("q2"),
    answer("a2"),
    web("w1", "a1"),
  ]);
  expect(turns.map((turn) => [turn.question.id, turn.answer.id, turn.webAnswer?.id])).toEqual([
    ["q1", "a1", "w1"],
    ["q2", "a2", undefined],
  ]);
});

test("a web answer without its question is not shown below another one", () => {
  expect(toTurns([question("q1"), answer("a1"), web("w1", "other")])[0].webAnswer).toBeNull();
});

test("only the last question offers a web search", () => {
  const turns = toTurns([question("q1"), answer("a1"), question("q2"), answer("a2", "partial")]);
  expect(turns.map((turn) => turn.canSearchWeb)).toEqual([false, true]);
});

test.each([
  ["Document Only mode", [question("q", "document_only"), answer("a")]],
  ["the documents have the answer", [question("q"), answer("a", "answered")]],
  ["the documents disagree", [question("q"), answer("a", "conflict")]],
  ["the web was searched already", [question("q"), answer("a"), web("w", "a")]],
])("no web search is offered: %s", (_, messages) => {
  expect(toTurns(messages)[0].canSearchWeb).toBe(false);
});

test("an empty chat has no turns", () => {
  expect(toTurns([])).toEqual([]);
});
