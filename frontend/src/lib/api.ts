/** Talks to our API from the browser. */

export type StudyDocument = {
  id: string;
  display_name: string;
  page_count: number;
  pages_with_text: number | null;
  status: "pending" | "processing" | "completed" | "failed";
  error_code: string | null;
  error_message: string | null;
};

export type AnswerMode = "document_only" | "document_web";

export type DocumentCitation = {
  source_type: "documents";
  position: number;
  /** Both are null after the document was deleted. */
  document_id: string | null;
  excerpt: string | null;
  document_name: string;
  page_number: number;
};

export type WebCitation = {
  source_type: "web";
  position: number;
  url: string;
  title: string;
  excerpt: string;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  understood_as: string | null;
  answer_status: "answered" | "partial" | "conflict" | "not_found" | null;
  source_type: "documents" | "web" | null;
  /** Only for web answers: exactly what the search service received. */
  web_query: string | null;
  citations: (DocumentCitation | WebCitation)[];
};

export type Exchange = {
  conversation: { id: string };
  question: Message;
  answer: Message;
  /** "ask": ask the student first. "allowed": their setting already allows it. */
  web_search: "no" | "ask" | "allowed";
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

const BASE = "/api/v1";

// Only in memory: a script attack can read localStorage. After a reload, the login cookie,
// which no script can read, gives us a new one.
let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSessionEnd = () => {};

/** Tells the page when the login is over, so it can show the login form. */
export function setSessionEndHandler(handler: () => void): void {
  onSessionEnd = handler;
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError(0, "NETWORK", "No connection. Check your internet and try again.");
  }
}

async function toError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  const error = (body as { error?: { code?: unknown; message?: unknown } } | null)?.error;
  if (error?.code === "VALIDATION_ERROR") {
    // The API names the fields in a technical way, such as "body.email".
    return new ApiError(response.status, error.code, "Please check what you typed.");
  }
  return new ApiError(
    response.status,
    typeof error?.code === "string" ? error.code : "UNKNOWN",
    typeof error?.message === "string"
      ? error.message
      : "Something went wrong. Please try again.",
  );
}

/** Whose token this is. Only to compare: the API checks the signature, we cannot. */
function ownerOf(token: string): string | null {
  try {
    const payload = token.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
    return (JSON.parse(atob(payload)) as { sub?: string }).sub ?? null;
  } catch {
    return null;
  }
}

async function requestNewToken(): Promise<boolean> {
  const response = await send("/auth/refresh", { method: "POST" });
  if (response.status === 401) {
    accessToken = null;
    return false;
  }
  if (!response.ok) throw await toError(response);
  const token = ((await response.json()) as { access_token: string }).access_token;
  // All tabs share the login cookie. If someone else logged in in another tab, this page
  // still shows the first student's work, so it must not continue as the second one.
  if (accessToken !== null && ownerOf(accessToken) !== ownerOf(token)) {
    accessToken = null;
    return false;
  }
  accessToken = token;
  return true;
}

/**
 * Uses the login cookie to get a new access token. False means: log in again.
 *
 * Each cookie works only once. So calls on this page share one request, and the lock makes
 * other tabs wait for their turn.
 */
export function restoreSession(): Promise<boolean> {
  refreshing ??= (
    navigator.locks
      ? navigator.locks.request("examsaathi-refresh", requestNewToken)
      : requestNewToken()
  ).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const attempt = () =>
    send(path, { ...init, headers: { ...init.headers, Authorization: `Bearer ${accessToken}` } });
  let response = await attempt();
  if (response.status === 401) {
    // Access tokens live for 15 minutes. Get a new one and try once more.
    if (await restoreSession()) response = await attempt();
    if (response.status === 401) {
      accessToken = null;
      onSessionEnd();
    }
  }
  if (!response.ok) throw await toError(response);
  return response;
}

function asJson(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export async function login(email: string, password: string): Promise<void> {
  const response = await send("/auth/login", asJson({ email, password }));
  if (!response.ok) throw await toError(response);
  accessToken = ((await response.json()) as { access_token: string }).access_token;
}

export async function register(fullName: string, email: string, password: string): Promise<void> {
  const response = await send(
    "/auth/register",
    asJson({ full_name: fullName, email, password }),
  );
  if (!response.ok) throw await toError(response);
  await login(email, password);
}

export async function logout(): Promise<void> {
  const response = await send("/auth/logout", { method: "POST" });
  // Otherwise the student leaves a shared computer and is still logged in.
  if (!response.ok) throw await toError(response);
  accessToken = null;
}

export async function listDocuments(): Promise<StudyDocument[]> {
  const response = await call("/documents?limit=100"); // A student can have 50.
  return ((await response.json()) as { items: StudyDocument[] }).items;
}

const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;

export async function uploadDocument(file: File): Promise<void> {
  // The API checks this too. Checking here saves the student a long upload for nothing.
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new ApiError(413, "FILE_TOO_LARGE", "The largest allowed file is 25 MB.");
  }
  const body = new FormData();
  body.set("file", file);
  await call("/documents/upload", { method: "POST", body });
}

export async function retryDocument(id: string): Promise<void> {
  await call(`/documents/${id}/retry`, { method: "POST" });
}

export async function deleteDocument(id: string): Promise<void> {
  await call(`/documents/${id}`, { method: "DELETE" });
}

export async function loadPdf(id: string): Promise<Blob> {
  const response = await call(`/documents/${id}/file`);
  // We set the type ourselves. A browser must never run a file as a web page of our site.
  return new Blob([await response.arrayBuffer()], { type: "application/pdf" });
}

/** Never searches the web, in no mode. That needs a second step: searchWeb(). */
export async function ask(
  question: string,
  conversationId: string | null,
  mode: AnswerMode,
): Promise<Exchange> {
  const body = {
    question,
    mode,
    ...(conversationId ? { conversation_id: conversationId } : {}),
  };
  return (await (await call("/chat", asJson(body))).json()) as Exchange;
}

/**
 * Searches the web for the question of this answer. `permission` is true only after the student
 * clicked. Without it, the API checks the student's setting.
 */
export async function searchWeb(answerId: string, permission: boolean): Promise<Message> {
  const response = await call(`/chat/${answerId}/web-search`, asJson({ permission }));
  return (await response.json()) as Message;
}

export async function loadAllowWebSearch(): Promise<boolean> {
  const response = await call("/users/me");
  return ((await response.json()) as { allow_web_search: boolean }).allow_web_search;
}

export async function saveAllowWebSearch(allow: boolean): Promise<void> {
  await call("/users/me", { ...asJson({ allow_web_search: allow }), method: "PATCH" });
}

/** Text that is safe and useful to show. */
export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}
