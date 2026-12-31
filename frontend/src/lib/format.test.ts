import { expect, test } from "vitest";

import { count, formatMoment, formatSize, formatWhen } from "./format";

test("sizes", () => {
  expect([1, 2048, 1024 * 1024, 26214400].map(formatSize)).toEqual([
    "1 KB",
    "2 KB",
    "1.0 MB",
    "25.0 MB",
  ]);
});

test("dates are as short as possible", () => {
  const now = new Date(2026, 11, 29, 18, 0);
  const at = (...parts: [number, number, number, number, number]) =>
    formatWhen(new Date(...parts).toISOString(), now);
  expect(at(2026, 11, 29, 9, 5)).toBe("09:05");
  expect(at(2026, 11, 28, 23, 59)).toBe("28 Dec");
  expect(at(2025, 11, 29, 9, 5)).toBe("29 Dec 2025");
});

test("a moment in the next hours has a date and a time", () => {
  expect(formatMoment(new Date(2027, 0, 1, 13, 30).toISOString())).toBe("1 Jan, 13:30");
});

test("one or many", () => {
  expect([count(1, "page"), count(0, "page"), count(2, "reply", "replies")]).toEqual([
    "1 page",
    "0 pages",
    "2 replies",
  ]);
});
