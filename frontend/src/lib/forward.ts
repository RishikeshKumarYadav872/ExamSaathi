import { isIP } from "node:net";

import { getBackendUrl } from "./backend-url";

/**
 * Passes a request from the browser on to the API.
 *
 * The browser then sees only one address. So the login cookie can stay `SameSite=Strict`, and
 * the API does not have to accept requests from other websites (CORS).
 */

const AREAS = new Set([
  "auth",
  "users",
  "documents",
  "chat",
  "conversations",
  "learning",
  "evaluation",
]);
// Only what the API needs. Everything else, such as other cookies, stays here.
const REQUEST_HEADERS = ["accept", "authorization", "content-type", "origin", "range"];
const RESPONSE_HEADERS = [
  "accept-ranges",
  "cache-control",
  "content-disposition",
  "content-range",
  "content-type",
  "retry-after",
  "www-authenticate",
  "x-content-type-options",
  "x-request-id",
];
const COOKIE_NAME = "refresh_token";

function errorResponse(status: number, code: string, message: string): Response {
  return Response.json({ error: { code, message } }, { status });
}

function readCookie(header: string | null): string | undefined {
  return header
    ?.split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${COOKIE_NAME}=`));
}

/**
 * The visitor's address, so that the API can count failed logins for each visitor on their own.
 *
 * Anyone can write any address into this header. So it counts only when we run behind our own
 * proxy (docker-compose.prod.yml), and only the last address, which that proxy wrote itself.
 */
function readVisitorAddress(request: Request): string | undefined {
  if (process.env.BEHIND_PROXY !== "true") return undefined;
  const address = request.headers.get("x-forwarded-for")?.split(",").at(-1)?.trim();
  return address && isIP(address) ? address : undefined;
}

export async function forward(request: Request, path: string[]): Promise<Response> {
  // "." and ".." would leave /api/v1, for example to reach /docs.
  const isSafe = path.every((part) => part !== "" && part !== "." && part !== "..");
  if (!isSafe || !AREAS.has(path[0])) {
    return errorResponse(404, "NOT_FOUND", "This address does not exist.");
  }

  const target = new URL(`/api/v1/${path.map(encodeURIComponent).join("/")}`, getBackendUrl());
  target.search = new URL(request.url).search;

  const headers = new Headers();
  for (const name of REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  const cookie = path[0] === "auth" ? readCookie(request.headers.get("cookie")) : undefined;
  if (cookie) headers.set("cookie", cookie);
  const visitor = readVisitorAddress(request);
  if (visitor) headers.set("x-forwarded-for", visitor);

  const init: RequestInit & { duplex: "half" } = {
    method: request.method,
    headers,
    body: request.body,
    duplex: "half", // Send an upload on while it arrives, instead of keeping it in memory.
    cache: "no-store",
    // Without this, fetch() reports a 401 reply to a streamed body as a network error. We
    // set the login headers ourselves above, so nothing is left out.
    credentials: "omit",
    redirect: "manual",
    signal: request.signal, // If the student closes the page, stop here too.
  };
  let reply: Response;
  try {
    reply = await fetch(target, init);
  } catch {
    return errorResponse(503, "API_UNREACHABLE", "The service is not available right now.");
  }

  const replyHeaders = new Headers();
  for (const name of RESPONSE_HEADERS) {
    const value = reply.headers.get(name);
    if (value !== null) replyHeaders.set(name, value);
  }
  for (const value of reply.headers.getSetCookie()) replyHeaders.append("set-cookie", value);
  return new Response(reply.body, { status: reply.status, headers: replyHeaders });
}
