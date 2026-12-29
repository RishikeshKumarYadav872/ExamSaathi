import { expect, test } from "vitest";

import type { Comparison, QuestionResult, SearchScore } from "./api";
import {
  describeComparison,
  describeShare,
  dollars,
  duration,
  estimatedCalls,
  hasProblem,
  placeOf,
  titleOf,
} from "./evaluation";

const COMPARISON: Comparison = {
  first: "vector",
  second: "hybrid",
  measure: "recall_8",
  better: 1,
  worse: 0,
  difference: 0.02,
  interval_95: [0, 0.06],
};

test("a difference that can be zero is never sold as a success", () => {
  expect(describeComparison(COMPARISON, 25)).toEqual({
    counts: "better for 1 question, worse for 0, equal for 24",
    difference: "+0.02 (0.00 to +0.06)",
    verdict: "Could be luck",
  });
  const counts = describeComparison({ ...COMPARISON, better: 5, worse: 2 }, 25).counts;
  expect(counts).toBe("better for 5 questions, worse for 2, equal for 18");
  const verdict = (interval: [number, number], better = 5, worse = 2) =>
    describeComparison({ ...COMPARISON, better, worse, interval_95: interval }, 25).verdict;
  expect(verdict([-0.1, 0.1])).toBe("Could be luck");
  expect(verdict([0.01, 0.1])).toBe("Probably really better");
  expect(verdict([-0.1, -0.01])).toBe("Probably really worse");
  expect(verdict([-0.1, 0])).toBe("Could be luck");
  expect(verdict([0, 0], 0, 0)).toBe("No difference");
});

test("negative differences have a sign", () => {
  const worse = { ...COMPARISON, difference: -0.007, interval_95: [-0.02, 0] as [number, number] };
  expect(describeComparison(worse, 25).difference).toBe("−0.01 (−0.02 to 0.00)");
});

test("a share always comes with its uncertainty", () => {
  expect(describeShare({ count: 30, of: 30, interval_95: [0.886, 1] })).toEqual({
    value: "30 of 30",
    range: "With more questions, probably between 89% and 100%",
  });
});

test.each([
  [16.6, "17 ms"],
  [999, "999 ms"],
  [1000, "1.0 s"],
  [12_345, "12.3 s"],
])("%d ms is shown as %s", (milliseconds, text) => {
  expect(duration(milliseconds)).toBe(text);
});

test.each([
  [0, "$0"],
  [0.00001, "less than $0.0001"],
  [0.0123, "$0.0123"],
  [0.5, "$0.50"],
])("%d dollars are shown as %s", (value, text) => {
  expect(dollars(value)).toBe(text);
});

test("only answers use calls to Gemini, and grading needs most of them", () => {
  expect(estimatedCalls({ kind: "search" })).toBe(0);
  expect(estimatedCalls({ kind: "answers", judge: false })).toBe(150);
  expect(estimatedCalls({ kind: "answers", judge: true })).toBe(850);
});

test("the title says what was measured", () => {
  expect(titleOf({ kind: "search", method: null })).toBe("Search: four methods compared");
  expect(titleOf({ kind: "answers", method: "vector" })).toBe("Answers: by meaning (vectors)");
});

function score(rank: number, recall = 1): SearchScore {
  return {
    recall_1: 0,
    recall_3: 0,
    recall_5: 0,
    recall_8: recall,
    precision_3: 0,
    precision_8: 0,
    reciprocal_rank: rank,
  };
}

test("the place of the first useful passage", () => {
  expect(placeOf(score(1))).toBe("No. 1");
  expect(placeOf(score(1 / 3))).toBe("No. 3");
  expect(placeOf(score(0))).toBe("Not found");
});

test("finds the questions that are worth reading", () => {
  const base = { id: "a", type: "one_chunk", split: "test", question: "?", expected: "!" } as const;
  const searched = (hybrid: SearchScore): QuestionResult => ({
    ...base,
    answer: null,
    search: { vector: score(1), keywords: score(1), hybrid, "hybrid+": score(1) },
  });
  expect(hasProblem(searched(score(1)))).toBe(false);
  expect(hasProblem(searched(score(0.5)))).toBe(true);
  expect(hasProblem(searched(score(1, 0.5)))).toBe(true);
  const answered = (problems: string[]): QuestionResult => ({
    ...base,
    search: null,
    answer: { status: "answered", text: "", citations: [], problems, milliseconds: 1, judge: null },
  });
  expect(hasProblem(answered([]))).toBe(false);
  expect(hasProblem(answered(["missing: 40"]))).toBe(true);
});
