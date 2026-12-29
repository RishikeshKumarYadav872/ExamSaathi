import { expect, test } from "vitest";

import { findQuote } from "./quote";

const marked = (pieces: string[], quote: string) =>
  findQuote(pieces, quote)?.map(({ piece, start, end }) => pieces[piece].slice(start, end));

test("a quote can start and end in the middle of a line, and cross lines", () => {
  const page = [
    "Chapter 1. In a deadlock, pro-",
    "cesses wait for each",
    "other in a circle. The end.",
  ];
  expect(marked(page, "In a deadlock, processes wait for each other in a circle.")).toEqual([
    "In a deadlock, pro",
    "cesses wait for each",
    "other in a circle",
  ]);
});

test("capital letters, spaces, ligatures, accents and curly quotes do not matter", () => {
  expect(marked(["CHAPTER ONE: Processes"], "Chapter one")).toEqual(["CHAPTER ONE"]);
  expect(
    marked(["The ef", "ﬁ", "ciency  of “R\u00e9my’s” tree"], 'efficiency of "Re\u0301my\'s"'),
  ).toEqual(["ef", "ﬁ", "ciency  of “R\u00e9my’s"]);
});

test("letters outside the basic plane keep the positions right", () => {
  expect(marked(["𠀀𠀁 means two apples"], "two apples")).toEqual(["two apples"]);
  expect(marked(["𝒙𝒙 equals two apples"], "two apples")).toEqual(["two apples"]);
});

test("Hindi text is found too", () => {
  expect(marked(["भारत की राजधानी", "नई दिल्ली है।"], "राजधानी नई दिल्ली")).toEqual([
    "राजधानी",
    "नई दिल्ली",
  ]);
});

test("nothing is marked if the quote is not there or too short", () => {
  expect(findQuote(["Bananas are rich in potassium."], "processes wait")).toBeNull();
  expect(findQuote(["a + b"], "+")).toBeNull();
  expect(findQuote([], "processes")).toBeNull();
});
