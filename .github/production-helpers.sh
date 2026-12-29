# Used by the job "production" in workflows/ci.yml: what a student does, over real HTTPS.
# shellcheck shell=bash
set -euo pipefail

site=https://examsaathi.localhost
api=$site/api/v1
json='Content-Type: application/json'
student='{"email":"student@example.com","password":"seven purple kettles"}'

# The certificate that Caddy made for itself. curl then checks it like a real one.
get_certificate() {
  docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt root.crt
  chmod a+r root.crt  # Also for the curl inside a container.
}
ask() { curl --fail-with-body -sS --cacert root.crt "$@"; }
is_online() { ask "$site/status" | grep "All services are ready" > /dev/null; }
log_in() {
  auth="Authorization: Bearer $(ask "$api/auth/login" -H "$json" -d "$student" | jq -er .access_token)"
}
upload() {
  (cd backend && python3 -c "import sys; from tests.pdf_files import make_pdf; sys.stdout.buffer.write(make_pdf(['$1', 'A transaction is atomic and durable.']))") > "$2"
  document=$(ask "$api/documents/upload" -H "$auth" -F "file=@$2" | jq -er .id)
  for _ in $(seq 120); do
    if ask "$api/documents/$document" -H "$auth" | jq -e '.status == "completed"' > /dev/null; then return 0; fi
    sleep 1
  done
  return 1
}
names() { ask "$api/documents?limit=100" -H "$auth" | jq -c '[.items[].display_name] | sort'; }
sql() { docker compose exec -T db sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -Atc \"$1\""; }
