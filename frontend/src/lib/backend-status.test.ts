import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { getBackendStatus } from "./backend-status";

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("BACKEND_URL", "http://api:8000");
});

afterEach(() => {
  fetchMock.mockReset();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

test("reports ready and calls the configured address", async () => {
  fetchMock.mockResolvedValue(Response.json({ status: "ready", checks: { database: "ok" } }));
  expect(await getBackendStatus()).toEqual({ state: "ready", checks: { database: "ok" } });
  expect(String(fetchMock.mock.calls[0][0])).toBe("http://api:8000/ready");
});

test("a 503 still tells us which service is down", async () => {
  fetchMock.mockResolvedValue(
    Response.json({ status: "not_ready", checks: { redis: "error" } }, { status: 503 }),
  );
  expect(await getBackendStatus()).toEqual({ state: "not_ready", checks: { redis: "error" } });
});

test("a network failure means unreachable", async () => {
  fetchMock.mockRejectedValue(new TypeError("fetch failed"));
  expect(await getBackendStatus()).toEqual({ state: "unreachable" });
});

test.each([
  ["HTML", () => new Response("<html></html>")],
  ["another service", () => Response.json({ hello: "world" })],
  ["an unknown check value", () => Response.json({ status: "ready", checks: { database: "?" } })],
])("an unexpected reply (%s) is never shown as ready", async (_name, reply) => {
  fetchMock.mockResolvedValue(reply());
  expect(await getBackendStatus()).toEqual({ state: "unreachable" });
});
