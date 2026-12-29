import { expect, test } from "vitest";

import { config } from "../proxy";
import { API_POLICY, FILE_POLICY, pagePolicy } from "./csp";

const rule = (policy: string, name: string) =>
  policy
    .split("; ")
    .find((part) => part.startsWith(`${name} `))
    ?.split(" ")
    .slice(1);

test("a page runs only scripts that know the secret number of this reply", () => {
  expect(rule(pagePolicy("n1", false), "script-src")).toEqual([
    "'self'",
    "'nonce-n1'",
    "'strict-dynamic'",
  ]);
});

test("eval() is only possible during development", () => {
  expect(pagePolicy("n1", false)).not.toContain("eval");
  expect(pagePolicy("n1", true)).toContain("'unsafe-eval'");
});

test("nobody can show our pages inside theirs, or send our forms elsewhere", () => {
  const policy = pagePolicy("n1", false);
  expect(rule(policy, "frame-ancestors")).toEqual(["'none'"]);
  expect(rule(policy, "form-action")).toEqual(["'self'"]);
  expect(rule(policy, "base-uri")).toEqual(["'none'"]);
  expect(rule(policy, "object-src")).toEqual(["'none'"]);
});

test("files and API replies can never run anything written inside them", () => {
  for (const policy of [FILE_POLICY, API_POLICY]) expect(policy).not.toContain("unsafe");
  expect(rule(API_POLICY, "default-src")).toEqual(["'none'"]);
  expect(API_POLICY).toContain("sandbox");
});

test("every page gets the policy, and only files and the API do without it", () => {
  const matches = (path: string) => new RegExp(`^${config.matcher}$`).test(path);
  for (const page of ["/", "/login", "/chat", "/documents/d1", "/apis", "/nothing-here"]) {
    expect(matches(page), page).toBe(true);
  }
  for (const file of ["/api/v1/chat", "/_next/static/a.js", "/pdfjs/pdf.worker.min.mjs"]) {
    expect(matches(file), file).toBe(false);
  }
});
