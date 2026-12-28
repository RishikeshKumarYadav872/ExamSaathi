import { connection } from "next/server";

import { Badge } from "@/components/ui/badge";
import { getBackendStatus } from "@/lib/backend-status";

const MESSAGES = {
  ready: "All services are ready.",
  not_ready: "The API is running, but a service it needs is not available.",
  unreachable: "The API is not reachable. Is the backend running?",
} as const;

export async function SystemStatus() {
  // Wait for a real visitor. Otherwise the status at build time would be shown forever.
  await connection();
  const status = await getBackendStatus();
  const checks = status.state === "unreachable" ? {} : status.checks;

  return (
    <div className="space-y-3">
      <p>{MESSAGES[status.state]}</p>
      <ul className="space-y-2">
        {Object.entries(checks).map(([name, result]) => (
          <li key={name} className="flex items-center justify-between">
            <span className="capitalize">{name}</span>
            <Badge variant={result === "ok" ? "secondary" : "destructive"}>
              {result === "ok" ? "OK" : "Not available"}
            </Badge>
          </li>
        ))}
      </ul>
    </div>
  );
}
