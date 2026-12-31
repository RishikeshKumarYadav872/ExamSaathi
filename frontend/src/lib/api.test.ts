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
  expect(await Promise.all([api.restoreSession(), otherTab.restoreSession()])).toEqual([
    true,
    true,
  ]);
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

const options = (changes: Partial<Parameters<typeof api.ask>[1]> = {}) => ({
  conversationId: null,
  documentIds: null,
  mode: "document_only" as const,
  onStep: () => {},
  signal: new AbortController().signal,
  ...changes,
});
const bodies = () => fetchMock.mock.calls.map(([, init]) => JSON.parse(String(init?.body)));
const stream = (text: string) =>
  new Response(text, { headers: { "Content-Type": "text/event-stream; charset=utf-8" } });
const STEP = 'event: status\ndata: {"stage": "writing", "reading": ["os.pdf"]}\n\n';

test("a question names its chat and documents only if there are any", async () => {
  fetchMock.mockImplementation(async () => Response.json({}));
  await api.ask("What?", options());
  await api.ask(
    "Why?",
    options({ conversationId: "c1", documentIds: ["d1"], mode: "document_web" }),
  );
  expect(bodies()).toEqual([
    { question: "What?", mode: "document_only" },
    { question: "Why?", mode: "document_web", conversation_id: "c1", document_ids: ["d1"] },
  ]);
});

test("no chosen document is not the same as all documents", async () => {
  fetchMock.mockImplementation(async () => Response.json({}));
  await api.ask("What?", options({ documentIds: [] }));
  expect(bodies()).toEqual([{ question: "What?", mode: "document_only", document_ids: [] }]);
});

test("steps are reported, and the last event is the result", async () => {
  const onStep = vi.fn();
  fetchMock.mockResolvedValue(stream(`${STEP}event: done\ndata: {"web_search":"no"}\n\n`));
  expect(await api.ask("What?", options({ onStep }))).toEqual({ web_search: "no" });
  expect(onStep.mock.calls).toEqual([[{ stage: "writing", reading: ["os.pdf"] }]]);
  const [, init] = fetchMock.mock.calls[0];
  expect(new Headers(init?.headers).get("accept")).toBe("text/event-stream");
});

test("an error in the middle of the progress keeps its message", async () => {
  const error = '{"error":{"code":"ANSWER_UNAVAILABLE","message":"Please try again."}}';
  fetchMock.mockResolvedValue(stream(`${STEP}event: error\ndata: ${error}\n\n`));
  await expect(api.ask("What?", options())).rejects.toMatchObject({
    code: "ANSWER_UNAVAILABLE",
    message: "Please try again.",
  });
});

test("at the daily limit, the student sees when to ask again", async () => {
  const retry_at = new Date(2027, 0, 1, 13, 30).toISOString();
  const error = { code: "ANSWER_UNAVAILABLE", message: "Later.", details: { retry_at } };
  fetchMock.mockResolvedValue(
    stream(`${STEP}event: error\ndata: ${JSON.stringify({ error })}\n\n`),
  );
  await expect(api.ask("What?", options())).rejects.toMatchObject({
    message: "The free AI calls for now are used up. Please ask again after 1 Jan, 13:30.",
  });
});

test("progress without an end is a lost connection, never an empty answer", async () => {
  fetchMock.mockResolvedValue(stream(STEP));
  await expect(api.ask("What?", options())).rejects.toMatchObject({ code: "NETWORK" });
});

test.each(["before the reply", "during the progress"])("Stop %s", async (when) => {
  const controller = new AbortController();
  fetchMock.mockImplementation(async (_, init) => {
    expect(init?.signal).toBe(controller.signal); // Or the server would go on.
    const abort = () => new DOMException("Aborted", "AbortError");
    if (when === "before the reply") {
      controller.abort();
      throw abort();
    }
    const body = new ReadableStream({
      start(source) {
        source.enqueue(new TextEncoder().encode(STEP));
        controller.signal.addEventListener("abort", () => source.error(abort()));
      },
    });
    return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
  });
  const onStep = () => controller.abort();
  await expect(
    api.ask("What?", options({ signal: controller.signal, onStep })),
  ).rejects.toMatchObject({ code: "STOPPED" });
});

test("a web search says whether the student clicked", async () => {
  fetchMock.mockImplementation(async () => Response.json({}));
  const { signal } = new AbortController();
  await api.searchWeb("answer-1", false, () => {}, signal);
  await api.searchWeb("answer-1", true, () => {}, signal);
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
    "/api/v1/chat/answer-1/web-search",
    "/api/v1/chat/answer-1/web-search",
  ]);
  expect(bodies()).toEqual([{ permission: false }, { permission: true }]);
});

test.each([
  [
    "the name of a document",
    () => api.renameDocument("1", "os.pdf"),
    "/documents/1",
    { display_name: "os.pdf" },
  ],
  [
    "the title of a chat",
    () => api.renameConversation("1", "Exam"),
    "/conversations/1",
    { title: "Exam" },
  ],
  [
    "one setting",
    () => api.saveProfile({ allow_web_search: false }),
    "/users/me",
    { allow_web_search: false },
  ],
])("%s is changed without touching anything else", async (_, change, path, body) => {
  fetchMock.mockImplementation(async () => Response.json({}));
  await change();
  const [url, init] = fetchMock.mock.calls[0];
  expect([url, init?.method, bodies()[0]]).toEqual([`/api/v1${path}`, "PATCH", body]);
});

test("deleting the account sends the password in the body and forgets the login", async () => {
  fetchMock
    .mockResolvedValueOnce(token("old"))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  await api.login("a@example.com", "password");
  await api.deleteAccount("password");
  expect(sent()[1]).toEqual(["/auth/delete-account", "Bearer old"]);
  expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toEqual({ password: "password" });
  expect(api.hasSession()).toBe(false);
});

test("after a password change, this page continues with its new login", async () => {
  fetchMock
    .mockResolvedValueOnce(token("old"))
    .mockResolvedValueOnce(token("new"))
    .mockResolvedValueOnce(Response.json({ items: [] }));
  await api.login("a@example.com", "password");
  await api.changePassword("password", "seven purple kettles");
  await api.listDocuments();
  expect(sent().slice(1)).toEqual([
    ["/auth/password", "Bearer old"],
    ["/documents?limit=100", "Bearer new"],
  ]);
  expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toEqual({
    current_password: "password",
    new_password: "seven purple kettles",
  });
});
