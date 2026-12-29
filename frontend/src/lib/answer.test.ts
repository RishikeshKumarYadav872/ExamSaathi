import { expect, test } from "vitest";

import { parseAnswer } from "./answer";

const known = new Set([1, 2, 12]);

test.each([
  ["It is atomic. [1]", { text: "It is atomic.", positions: [1] }],
  ["Both say so. [2][12]", { text: "Both say so.", positions: [2, 12] }],
  [
    "Not found in your documents: Why?",
    { text: "Not found in your documents: Why?", positions: [] },
  ],
  ["a[1] is the second item. [2]", { text: "a[1] is the second item.", positions: [2] }],
  ["The second item is a[1]", { text: "The second item is a[1]", positions: [] }],
  ["No such source. [3]", { text: "No such source. [3]", positions: [] }],
  ["One is missing. [1][3]", { text: "One is missing. [1][3]", positions: [] }],
  ["", { text: "", positions: [] }],
])("%s", (line, expected) => {
  expect(parseAnswer(line, known)).toEqual([expected]);
});

test("each line is one statement", () => {
  expect(parseAnswer("First. [1]\nSecond. [2]", known).map((line) => line.positions)).toEqual([
    [1],
    [2],
  ]);
});
