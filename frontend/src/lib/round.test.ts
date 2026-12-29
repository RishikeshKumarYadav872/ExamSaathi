import { expect, test } from "vitest";

import { current, firstRound, next, startRound } from "./round";

test("a round goes through everything once and remembers what was missed", () => {
  let round = firstRound(3);
  expect(current(round)).toBe(0);
  round = next(round, true);
  round = next(round, false);
  round = next(round, false);
  expect(current(round)).toBeNull();
  expect(round.missed).toEqual([1, 2]);
  expect(next(round, false)).toBe(round); // A second click on the last one counts nothing.
});

test("the next round has only the missed ones", () => {
  let round = startRound([1, 2]);
  round = next(next(round, false), true);
  expect(round.missed).toEqual([1]);
  expect(current(startRound(round.missed))).toBe(1);
});
