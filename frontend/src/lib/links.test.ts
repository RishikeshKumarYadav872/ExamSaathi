import { expect, test } from "vitest";

import { toWebLink } from "./links";

test.each([
  ["https://www.example.com/a?b=c", "example.com"],
  ["http://en.example.org:8080/x", "en.example.org"],
  ["https://аpple.com/", "xn--pple-43d.com"], // The first letter is Cyrillic.
])("%s is a link to %s", (url, site) => {
  expect(toWebLink(url)?.site).toBe(site);
});

test.each([
  "javascript:alert(1)",
  " JavaScript:alert(1)",
  "java\nscript:alert(1)",
  "data:text/html,<script>alert(1)</script>",
  "https://bank.com@evil.example/",
  "/api/v1/auth/logout",
  "",
])("%j is not a link", (url) => {
  expect(toWebLink(url)).toBeNull();
});
