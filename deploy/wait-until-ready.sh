#!/usr/bin/env bash
# Waits until visitors can use the app. Ends with an error if that takes more than 90 seconds.
set -euo pipefail
cd "$(dirname "$0")/.."

page="fetch('http://127.0.0.1:3000/status').then((r) => r.text())
  .then((text) => process.exit(text.includes('All services are ready') ? 0 : 1))"
for _ in $(seq 45); do
  # First the way in, then everything behind it: page server, API, database and Redis.
  if docker compose exec -T caddy nc -z 127.0.0.1 443 < /dev/null \
    && docker compose exec -T frontend node -e "$page" < /dev/null; then
    exit 0
  fi
  sleep 2
done
echo "The app is not ready. Look at: docker compose ps --all; docker compose logs --tail 100" >&2
exit 1
