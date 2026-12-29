import { beforeEach, expect, test, vi } from "vitest";

import type * as Api from "./api";

const fetchMock = vi.fn<typeof fetch>();
let api: typeof Api;

beforeEach(async () => {
  vi.resetModules(); // The token is kept inside the module, so every test starts logged out.
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  api = await import("./api");
});

const token = (value: string) => Response.json({ access_token: value });
const refused = () => Response.json({ error: { code: "X", message: "No." } }, { status: 401 });
const sent = () =>
  fetchMock.mock.calls.map(([url, init]) => [
    String(url).replace("/api/v1", ""),
    new Headers(init?.headers).get("authorization"),
  ]);

test("after 15 minutes, a new token is fetched and the request is repeated", async () => {
  fetchMock
    .mockResolvedValueOnce(token("old"))
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(token("new"))
    .mockResolvedValueOnce(Response.json({ items: [] }));
  await api.login("a@example.com", "password");
  expect(await api.listDocuments()).toEqual([]);
  expect(sent()).toEqual([
    ["/auth/login", null],
    ["/documents?limit=100", "Bearer old"],
    ["/auth/refresh", null],
    ["/documents?limit=100", "Bearer new"],
  ]);
});

test("many requests share one refresh, because the cookie works only once", async () => {
  fetchMock.mockImplementation(async (url, init) => {
    if (String(url).endsWith("/auth/refresh")) return token("new");
    const isNew = new Headers(init?.headers).get("authorization") === "Bearer new";
    return isNew ? Response.json({ items: [] }) : refused();
  });
  await Promise.all([api.listDocuments(), api.listDocuments(), api.listDocuments()]);
  expect(sent().filter(([url]) => url === "/auth/refresh")).toHaveLength(1);
});

test("two tabs refresh one after the other, because they share the cookie", async () => {
  vi.resetModules();
  const otherTab: typeof Api = await import("./api");
  let running = 0;
  let mostAtOnce = 0;
  fetchMock.mockImplementation(async () => {
    mostAtOnce = Math.max(mostAtOnce, ++running);
    await new Promise((resolve) => setTimeout(resolve, 10));
    running -= 1;
    return token("new");
  });
  expect(await Promise.all([api.restoreSession(), otherTab.restoreSession()])).toEqual([true, true]);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(mostAtOnce).toBe(1);
});

test("invalid input is explained without technical field names", async () => {
  const error = { code: "VALIDATION_ERROR", message: "Invalid input: body.email" };
  fetchMock.mockResolvedValue(Response.json({ error }, { status: 422 }));
  await expect(api.login("a@b", "password")).rejects.toMatchObject({
    message: "Please check what you typed.",
  });
});

test("when the login is over, the page is told and nothing is repeated forever", async () => {
  const ended = vi.fn();
  api.setSessionEndHandler(ended);
  fetchMock.mockImplementation(async () => refused());
  await expect(api.listDocuments()).rejects.toMatchObject({ status: 401 });
  expect(ended).toHaveBeenCalledTimes(1);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("another student's login in another tab does not take over this page", async () => {
  const jwt = (sub: string) => token(`x.${btoa(JSON.stringify({ sub }))}.x`);
  const ended = vi.fn();
  api.setSessionEndHandler(ended);
  fetchMock
    .mockResolvedValueOnce(jwt("first"))
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(jwt("second"));
  await api.login("a@example.com", "password");
  await expect(api.listDocuments()).rejects.toMatchObject({ status: 401 });
  expect(ended).toHaveBeenCalledTimes(1);
  expect(fetchMock).toHaveBeenCalledTimes(3); // Nothing was asked for as the second student.
});

test("a broken refresh is an error, not a logout", async () => {
  const ended = vi.fn();
  api.setSessionEndHandler(ended);
  fetchMock
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(new Response("oops", { status: 503 }));
  await expect(api.listDocuments()).rejects.toMatchObject({ status: 503, code: "UNKNOWN" });
  expect(ended).not.toHaveBeenCalled();
});

test("a wrong password does not try to refresh", async () => {
  fetchMock.mockResolvedValue(refused());
  await expect(api.login("a@example.com", "wrong")).rejects.toMatchObject({ message: "No." });
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

test("no connection is a clear error", async () => {
  fetchMock.mockRejectedValue(new TypeError("fetch failed"));
  await expect(api.listDocuments()).rejects.toMatchObject({ code: "NETWORK" });
});

test("a file that is too large is not sent at all", async () => {
  const file = new File([new Uint8Array(25 * 1024 * 1024 + 1)], "big.pdf");
  await expect(api.uploadDocument(file)).rejects.toMatchObject({ code: "FILE_TOO_LARGE" });
  expect(fetchMock).not.toHaveBeenCalled();
});

test("a failed logout is not hidden", async () => {
  fetchMock.mockResolvedValue(new Response(null, { status: 503 }));
  await expect(api.logout()).rejects.toBeInstanceOf(api.ApiError);
});

test("a downloaded file is always treated as a PDF", async () => {
  fetchMock.mockResolvedValue(
    new Response("<script>1</script>", { headers: { "Content-Type": "text/html" } }),
  );
  expect((await api.loadPdf("1")).type).toBe("application/pdf");
});

test("only follow-up questions name their chat", async () => {
  fetchMock.mockImplementation(async () => Response.json({}));
  await api.ask("What?", null, "document_only");
  await api.ask("And why?", "chat-1", "document_web");
  expect(fetchMock.mock.calls.map(([, init]) => JSON.parse(String(init?.body)))).toEqual([
    { question: "What?", mode: "document_only" },
    { question: "And why?", mode: "document_web", conversation_id: "chat-1" },
  ]);
});

test("a web search says whether the student clicked", async () => {
  fetchMock.mockImplementation(async () => Response.json({}));
  await api.searchWeb("answer-1", false);
  await api.searchWeb("answer-1", true);
  const calls = fetchMock.mock.calls.map(([url, init]) => [url, JSON.parse(String(init?.body))]);
  expect(calls).toEqual([
    ["/api/v1/chat/answer-1/web-search", { permission: false }],
    ["/api/v1/chat/answer-1/web-search", { permission: true }],
  ]);
});

test("the setting is changed without touching the rest of the profile", async () => {
  fetchMock.mockImplementation(async () => Response.json({ allow_web_search: true }));
  expect(await api.loadAllowWebSearch()).toBe(true);
  await api.saveAllowWebSearch(false);
  const [url, init] = fetchMock.mock.calls[1];
  expect([url, init?.method, init?.body]).toEqual([
    "/api/v1/users/me",
    "PATCH",
    '{"allow_web_search":false}',
  ]);
});
