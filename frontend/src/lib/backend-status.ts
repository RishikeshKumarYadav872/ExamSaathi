export type BackendStatus =
  | { state: "ready" | "not_ready"; checks: Record<string, "ok" | "error"> }
  | { state: "unreachable" };

const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";

function isReadyResponse(
  value: unknown,
): value is { status: "ready" | "not_ready"; checks: Record<string, "ok" | "error"> } {
  if (typeof value !== "object" || value === null) return false;
  const { status, checks } = value as Record<string, unknown>;
  return (
    (status === "ready" || status === "not_ready") &&
    typeof checks === "object" &&
    checks !== null &&
    Object.values(checks).every((check) => check === "ok" || check === "error")
  );
}

/**
 * Asks the API whether it can work. Runs on the Next.js server, so the browser never
 * needs the internal address of the API.
 */
export async function getBackendStatus(): Promise<BackendStatus> {
  const baseUrl = process.env.BACKEND_URL ?? DEFAULT_BACKEND_URL;
  try {
    const response = await fetch(new URL("/ready", baseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    // 503 is a normal reply here: the API is running, but something it needs is not.
    const body: unknown = await response.json();
    if (!isReadyResponse(body)) return { state: "unreachable" };
    return { state: body.status, checks: body.checks };
  } catch {
    return { state: "unreachable" };
  }
}
