import { readFileSync } from "node:fs";
import { createServer, type IncomingMessage, type Server } from "node:http";
import type { AddressInfo } from "node:net";

import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { forward } from "./forward";

/** A real server, because streaming and cookies behave differently in a mock. */
let server: Server;
let received: { method?: string; url?: string; headers: IncomingMessage["headers"]; body: string };
let hits = 0;
let reply: { status: number; headers: Record<string, string | string[]>; body: string };

beforeEach(async () => {
  hits = 0;
  reply = { status: 200, headers: { "Content-Type": "application/json" }, body: "{}" };
  server = createServer(async (request, response) => {
    hits += 1;
    let body = "";
    for await (const chunk of request) body += chunk;
    received = { method: request.method, url: request.url, headers: request.headers, body };
    response.writeHead(reply.status, reply.headers).end(reply.body);
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  vi.stubEnv("BACKEND_URL", `http://127.0.0.1:${(server.address() as AddressInfo).port}`);
});

afterEach(async () => {
  vi.unstubAllEnvs();
  server.closeAllConnections();
  await new Promise((resolve) => server.close(resolve));
});

const PAGE = "http://localhost:3000/api/v1";

test("passes on the question, but only the headers that the API needs", async () => {
  const response = await forward(
    new Request(`${PAGE}/chat?x=1`, {
      method: "POST",
      headers: {
        Authorization: "Bearer token",
        "Content-Type": "application/json",
        Cookie: "refresh_token=secret; other=1",
        Origin: "http://localhost:3000",
        "X-Forwarded-For": "1.2.3.4",
      },
      body: '{"question":"क्या?"}',
    }),
    ["chat"],
  );
  expect(response.status).toBe(200);
  expect(received).toMatchObject({
    method: "POST",
    url: "/api/v1/chat?x=1",
    body: '{"question":"क्या?"}',
  });
  expect(received.headers).toMatchObject({
    authorization: "Bearer token",
    origin: "http://localhost:3000",
  });
  // The login cookie goes only to the login endpoints, as the API asked for.
  expect(received.headers.cookie).toBeUndefined();
  expect(received.headers["x-forwarded-for"]).toBeUndefined();
});

test.each([
  ["203.0.113.7", "203.0.113.7"],
  // The visitor wrote the first address, and our proxy added the real one.
  ["1.2.3.4, 203.0.113.7", "203.0.113.7"],
  ["2001:db8::7", "2001:db8::7"],
  ["203.0.113.7, not-an-address", undefined],
  ["", undefined],
])("behind our proxy, passes on the visitor's address (%s)", async (header, expected) => {
  vi.stubEnv("BEHIND_PROXY", "true");
  await forward(new Request(`${PAGE}/auth/login`, { headers: { "X-Forwarded-For": header } }), [
    "auth",
    "login",
  ]);
  expect(received.headers["x-forwarded-for"]).toBe(expected);
});

test("login cookies travel in both directions, other cookies do not", async () => {
  const cookie = "refresh_token=new; HttpOnly; Path=/api/v1/auth; SameSite=strict";
  reply.headers["Set-Cookie"] = [cookie];
  const response = await forward(
    new Request(`${PAGE}/auth/refresh`, {
      method: "POST",
      headers: { Cookie: "other=1; refresh_token=old; not_refresh_token=2" },
    }),
    ["auth", "refresh"],
  );
  expect(received.headers.cookie).toBe("refresh_token=old");
  expect(response.headers.getSetCookie()).toEqual([cookie]);
});

test("errors and their headers arrive unchanged", async () => {
  reply = {
    status: 429,
    headers: { "Content-Type": "application/json", "Retry-After": "60", Server: "internal" },
    body: '{"error":{"code":"TOO_MANY_REQUESTS"}}',
  };
  const response = await forward(new Request(`${PAGE}/documents`), ["documents"]);
  expect(response.status).toBe(429);
  expect(response.headers.get("retry-after")).toBe("60");
  expect(response.headers.get("server")).toBeNull();
  expect(await response.json()).toEqual({ error: { code: "TOO_MANY_REQUESTS" } });
});

test("an expired login is reported as 401, also for a question or an upload", async () => {
  // fetch() itself turns this reply into a network error, unless it is told not to.
  reply = { status: 401, headers: {}, body: '{"error":{"code":"NOT_AUTHENTICATED"}}' };
  const response = await forward(new Request(`${PAGE}/chat`, { method: "POST", body: "{}" }), [
    "chat",
  ]);
  expect(response.status).toBe(401);
  expect(await response.text()).toContain("NOT_AUTHENTICATED");
});

test("a reply without a body works", async () => {
  reply = { status: 204, headers: {}, body: "" };
  const response = await forward(new Request(`${PAGE}/documents/1`, { method: "DELETE" }), [
    "documents",
    "1",
  ]);
  expect(response.status).toBe(204);
});

test.each([
  [["documents", "..", "..", "..", "docs"]],
  [["documents", "."]],
  [["documents", ""]],
  [["..", "ready"]],
  [["search"]],
  [["openapi.json"]],
])("%j is not passed on", async (path) => {
  expect((await forward(new Request(`${PAGE}/x`), path)).status).toBe(404);
  expect(hits).toBe(0);
});

test("a slash inside one part stays inside it", async () => {
  await forward(new Request(`${PAGE}/x`), ["documents", "../../docs?a=b#c"]);
  expect(received.url).toBe("/api/v1/documents/..%2F..%2Fdocs%3Fa%3Db%23c");
});

test("a stopped API is a clear error without internal details", async () => {
  vi.stubEnv("BACKEND_URL", "http://127.0.0.1:1");
  const response = await forward(new Request(`${PAGE}/documents`), ["documents"]);
  expect(response.status).toBe(503);
  const text = await response.text();
  expect(text).toContain("API_UNREACHABLE");
  expect(text).not.toContain("127.0.0.1");
});

test("every address that the page uses is passed on", async () => {
  const code = readFileSync(new URL("./api.ts", import.meta.url), "utf8");
  const areas = new Set(
    [...code.matchAll(/\b(?:call|send|follow(?:<\w+>)?)\(\s*["`]\/(\w+)/g)].map(
      (match) => match[1],
    ),
  );
  expect(areas.size).toBeGreaterThanOrEqual(6); // Otherwise the search above is broken.
  for (const area of areas) {
    expect((await forward(new Request(`${PAGE}/${area}`), [area])).status, area).toBe(200);
  }
});
