/** Talks to our API from the browser. */

import { readEvents } from "./events";
import { formatMoment } from "./format";

export type StudyDocument = {
  id: string;
  display_name: string;
  size_bytes: number;
  created_at: string;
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
  mode: AnswerMode | null;
  answer_status: "answered" | "partial" | "conflict" | "not_found" | null;
  source_type: "documents" | "web" | null;
  /** Only for web answers: the answer from the documents that was not enough. */
  web_answer_to: string | null;
  /** Only for web answers: exactly what the search service received. */
  web_query: string | null;
  citations: (DocumentCitation | WebCitation)[];
};

export type Conversation = { id: string; title: string; updated_at: string };

export type Profile = {
  full_name: string;
  email: string;
  role: "user" | "admin";
  allow_web_search: boolean;
};

/** What the server does right now. `reading` has the names of the documents or websites. */
export type Step = {
  stage: "understanding" | "searching" | "writing" | "checking" | "saving";
  reading: string[];
};

export type Exchange = {
  conversation: Conversation;
  question: Message;
  answer: Message;
  /** "ask": ask the student first. "allowed": their setting already allows it. */
  web_search: "no" | "ask" | "allowed";
};

export type Chapter = { title: string; first_page: number; last_page: number };

export type MaterialKind =
  | "overview"
  | "chapters"
  | "notes"
  | "important_questions"
  | "short_answer"
  | "multiple_choice"
  | "flashcards"
  | "comparison";

export type Material = {
  id: string;
  kind: MaterialKind;
  documents: { id: string; display_name: string }[];
  topic: string | null;
  /** Both are null for the whole document. */
  first_page: number | null;
  last_page: number | null;
  /** How many the student asked for. Fewer can pass the checks. */
  question_count: number | null;
  status: StudyDocument["status"];
  steps_done: number;
  steps_total: number;
  error_message: string | null;
  /** Only while the limit of the AI service is used up: when the work goes on by itself. */
  continues_at: string | null;
  created_at: string;
};

/** The exact words of a document, never written by the language model. */
export type Source = { document_id: string; page_number: number; excerpt: string };

export type Point = { type: "point"; term: string | null; text: string; sources: Source[] };
export type OpenQuestion = { type: "question"; question: string; answer: Point[] };
export type ChoiceQuestion = {
  type: "choice";
  question: string;
  options: string[];
  correct: number;
  sources: Source[];
};
export type Aspect = {
  type: "aspect";
  aspect: string;
  documents: { document_id: string; points: Point[] }[];
  relation: "same" | "different" | "conflict" | null;
};

export type MaterialSection = {
  title: string | null;
  first_page: number | null;
  last_page: number | null;
  items: (Point | OpenQuestion | ChoiceQuestion | Aspect)[];
};

export type MaterialDetail = Material & { sections: MaterialSection[] };

export type MaterialRequest = {
  path: "summary" | "quiz" | "flashcards" | "compare";
  body: Record<string, unknown>;
};

export type SearchMethod = "vector" | "keywords" | "hybrid" | "hybrid+";
type Split = "test" | "development";

/** All from 0 to 1, except the time. */
export type SearchScore = {
  recall_1: number;
  recall_3: number;
  recall_5: number;
  recall_8: number;
  precision_3: number;
  precision_8: number;
  reciprocal_rank: number;
};

type Latency = { average_ms: number; p95_ms: number };

export type Comparison = {
  first: SearchMethod;
  second: SearchMethod;
  measure: "recall_8" | "reciprocal_rank";
  better: number;
  worse: number;
  difference: number;
  interval_95: [number, number];
};

export type SearchSummary = {
  split: Split;
  questions: number;
  methods: Record<SearchMethod, SearchScore & { latency: Latency }>;
  comparisons: Comparison[];
};

export type Share = { count: number; of: number; interval_95: [number, number] };
type Grade = "faithfulness" | "answer_relevancy" | "context_precision" | "context_recall";

/** null always means: not measured. */
export type AnswerSummary = {
  split: Split;
  questions: number;
  without_problems: Share;
  right_to_answer_or_refuse: Share;
  wrongly_answered: Share | null;
  wrongly_refused: Share | null;
  latency: Latency;
  average_input_tokens: number;
  average_output_tokens: number;
  answer_cost: number | null;
  judge_cost: number | null;
} & Record<Grade, { mean: number; questions: number } | null>;

export type EvaluationRun = {
  id: string;
  kind: "search" | "answers";
  method: SearchMethod | null;
  with_judge: boolean;
  status: StudyDocument["status"];
  steps_done: number;
  steps_total: number;
  error_code: string | null;
  error_message: string | null;
  settings: Record<string, string | number>;
  git_commit: string;
  created_at: string;
  summary: { search: SearchSummary[]; answers: AnswerSummary[] } | null;
};

export type QuestionResult = {
  id: string;
  type: string;
  split: Split;
  question: string;
  expected: string;
  search: Record<SearchMethod, SearchScore> | null;
  answer: {
    status: NonNullable<Message["answer_status"]>;
    text: string;
    citations: string[];
    problems: string[];
    milliseconds: number;
    judge: Record<Grade, number | null> | null;
  } | null;
};

export type EvaluationDetail = EvaluationRun & { results: QuestionResult[] };
export type EvaluationRequest = {
  kind: EvaluationRun["kind"];
  method?: SearchMethod;
  judge?: boolean;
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
    if (init.signal?.aborted) throw stopped();
    throw new ApiError(0, "NETWORK", "No connection. Check your internet and try again.");
  }
}

function stopped(): ApiError {
  return new ApiError(0, "STOPPED", "Stopped.");
}

async function toError(response: Response): Promise<ApiError> {
  return readError(response.status, await response.json().catch(() => null));
}

function readError(status: number, body: unknown): ApiError {
  type Details = { retry_at?: unknown };
  const error = (
    body as { error?: { code?: unknown; message?: unknown; details?: Details } } | null
  )?.error;
  if (error?.code === "VALIDATION_ERROR") {
    // The API names the fields in a technical way, such as "body.email".
    return new ApiError(status, error.code, "Please check what you typed.");
  }
  const retryAt = error?.details?.retry_at;
  if (error?.code === "ANSWER_UNAVAILABLE" && typeof retryAt === "string") {
    const when = formatMoment(retryAt);
    return new ApiError(
      status,
      error.code,
      `The free AI calls for now are used up. Please ask again after ${when}.`,
    );
  }
  return new ApiError(
    status,
    typeof error?.code === "string" ? error.code : "UNKNOWN",
    typeof error?.message === "string" ? error.message : "Something went wrong. Please try again.",
  );
}

/** False after a reload. Then restoreSession() can help. */
export function hasSession(): boolean {
  return accessToken !== null;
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

/** Reports every step, and returns the result of the last event. */
async function follow<T>(
  path: string,
  body: unknown,
  onStep: (step: Step) => void,
  signal: AbortSignal,
): Promise<T> {
  const json = asJson(body);
  const headers = { ...json.headers, Accept: "text/event-stream" };
  const response = await call(path, { ...json, headers, signal });
  // Without anything to wait for, such as an answer that exists already, it is normal JSON.
  if (!response.headers.get("content-type")?.startsWith("text/event-stream")) {
    return (await response.json()) as T;
  }
  try {
    for await (const { name, data } of readEvents(response.body!)) {
      const value: unknown = JSON.parse(data);
      if (name === "status") onStep(value as Step);
      if (name === "done") return value as T;
      if (name === "error") throw readError(response.status, value);
    }
  } catch (reason) {
    if (signal.aborted) throw stopped();
    if (reason instanceof ApiError) throw reason;
  }
  throw new ApiError(
    0,
    "NETWORK",
    "The connection was lost before the answer was complete. Please try again.",
  );
}

export async function login(email: string, password: string): Promise<void> {
  const response = await send("/auth/login", asJson({ email, password }));
  if (!response.ok) throw await toError(response);
  accessToken = ((await response.json()) as { access_token: string }).access_token;
}

export async function register(fullName: string, email: string, password: string): Promise<void> {
  const response = await send("/auth/register", asJson({ full_name: fullName, email, password }));
  if (!response.ok) throw await toError(response);
  await login(email, password);
}

/** Ends all other logins of this account. This page gets a new one. */
export async function changePassword(current: string, wanted: string): Promise<void> {
  const body = asJson({ current_password: current, new_password: wanted });
  const response = await call("/auth/password", body);
  accessToken = ((await response.json()) as { access_token: string }).access_token;
}

export async function logout(): Promise<void> {
  const response = await send("/auth/logout", { method: "POST" });
  // Otherwise the student leaves a shared computer and is still logged in.
  if (!response.ok) throw await toError(response);
  accessToken = null;
}

/** Deletes everything for good, also the login. Afterwards, load the whole page again. */
export async function deleteAccount(password: string): Promise<void> {
  await call("/auth/delete-account", asJson({ password }));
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

export async function renameDocument(id: string, name: string): Promise<void> {
  await call(`/documents/${id}`, { ...asJson({ display_name: name }), method: "PATCH" });
}

export async function deleteDocument(id: string): Promise<void> {
  await call(`/documents/${id}`, { method: "DELETE" });
}

export async function loadPdf(id: string): Promise<Blob> {
  const response = await call(`/documents/${id}/file`);
  // We set the type ourselves. A browser must never run a file as a web page of our site.
  return new Blob([await response.arrayBuffer()], { type: "application/pdf" });
}

type AskOptions = {
  conversationId: string | null;
  /** null: all documents. */
  documentIds: string[] | null;
  mode: AnswerMode;
  onStep: (step: Step) => void;
  /** Ends the work on the server too. Then nothing is saved. */
  signal: AbortSignal;
};

/** Never searches the web, in no mode. That needs a second step: searchWeb(). */
export async function ask(question: string, options: AskOptions): Promise<Exchange> {
  const { conversationId, documentIds, mode, onStep, signal } = options;
  const body = {
    question,
    mode,
    ...(conversationId ? { conversation_id: conversationId } : {}),
    ...(documentIds ? { document_ids: documentIds } : {}),
  };
  return follow<Exchange>("/chat", body, onStep, signal);
}

/**
 * Searches the web for the question of this answer. `permission` is true only after the student
 * clicked. Without it, the API checks the student's setting.
 */
export async function searchWeb(
  answerId: string,
  permission: boolean,
  onStep: (step: Step) => void,
  signal: AbortSignal,
): Promise<Message> {
  return follow<Message>(`/chat/${answerId}/web-search`, { permission }, onStep, signal);
}

/** Chapters we found in the PDF. Many documents have none. */
export async function listChapters(documentId: string): Promise<Chapter[]> {
  const response = await call(`/documents/${documentId}/chapters`);
  return ((await response.json()) as { items: Chapter[] }).items;
}

/** The server makes it in the background. Ask loadMaterial() until it is completed. */
export async function createMaterial({ path, body }: MaterialRequest): Promise<Material> {
  return (await (await call(`/learning/${path}`, asJson(body))).json()) as Material;
}

export async function listMaterials(limit: number): Promise<{ items: Material[]; total: number }> {
  const response = await call(`/learning?limit=${limit}`);
  return (await response.json()) as { items: Material[]; total: number };
}

export async function loadMaterial(id: string): Promise<MaterialDetail> {
  const response = await call(`/learning/${encodeURIComponent(id)}`);
  return (await response.json()) as MaterialDetail;
}

export async function retryMaterial(id: string): Promise<void> {
  await call(`/learning/${id}/retry`, { method: "POST" });
}

export async function deleteMaterial(id: string): Promise<void> {
  await call(`/learning/${id}`, { method: "DELETE" });
}

/** The API allows these four only to admins. */
export async function listEvaluations(): Promise<{
  items: EvaluationRun[];
  can_measure_answers: boolean;
}> {
  const response = await call("/evaluation/results");
  return (await response.json()) as { items: EvaluationRun[]; can_measure_answers: boolean };
}

export async function loadEvaluation(id: string): Promise<EvaluationDetail> {
  const response = await call(`/evaluation/results/${encodeURIComponent(id)}`);
  return (await response.json()) as EvaluationDetail;
}

export async function startEvaluation(request: EvaluationRequest): Promise<void> {
  await call("/evaluation/run", asJson(request));
}

export async function continueEvaluation(id: string): Promise<void> {
  await call(`/evaluation/results/${id}/continue`, { method: "POST" });
}

export async function listConversations(
  limit: number,
  offset = 0,
): Promise<{ items: Conversation[]; total: number }> {
  const response = await call(`/conversations?limit=${limit}&offset=${offset}`);
  return (await response.json()) as { items: Conversation[]; total: number };
}

export async function loadConversation(
  id: string,
): Promise<Conversation & { messages: Message[] }> {
  const response = await call(`/conversations/${encodeURIComponent(id)}`);
  return (await response.json()) as Conversation & { messages: Message[] };
}

export async function renameConversation(id: string, title: string): Promise<void> {
  await call(`/conversations/${id}`, { ...asJson({ title }), method: "PATCH" });
}

export async function deleteConversation(id: string): Promise<void> {
  await call(`/conversations/${id}`, { method: "DELETE" });
}

export async function loadProfile(): Promise<Profile> {
  return (await (await call("/users/me")).json()) as Profile;
}

export async function saveProfile(
  change: Partial<Pick<Profile, "full_name" | "allow_web_search">>,
): Promise<Profile> {
  const response = await call("/users/me", { ...asJson(change), method: "PATCH" });
  return (await response.json()) as Profile;
}

/** Text that is safe and useful to show. */
export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}
