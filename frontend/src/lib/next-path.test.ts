import { expect, test } from "vitest";

import { safeNextPath } from "./next-path";

test.each([
  "/chat?id=1",
  "/documents/abc",
  "/learn/abc",
  "/learn?document=1",
  "/history",
  "/settings",
  "/evaluation/abc",
  "/dashboard",
])("%s is ours", (path) => {
  expect(safeNextPath(path)).toBe(path);
});

test.each([
  null,
  "",
  "/",
  "https://evil.example",
  "//evil.example/chat",
  "/\\evil.example",
  "/chatter",
  "javascript:alert(1)",
  " /chat",
])("%s leads to the dashboard", (path) => {
  expect(safeNextPath(path)).toBe("/dashboard");
});
