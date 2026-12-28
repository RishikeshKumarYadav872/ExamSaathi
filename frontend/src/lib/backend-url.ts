/** Read for every request, so one Docker image works with any address. */
export function getBackendUrl(): string {
  return process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
}
