#!/usr/bin/env bash
# Saves the database and the uploaded PDFs in backups/<time>. The app keeps running.
# A backup contains everything that students uploaded and wrote, so keep it private.
# Not inside: .env, and Redis, which holds only things that the app makes again.
set -euo pipefail
cd "$(dirname "$0")/.."

keep=${KEEP_BACKUPS:-14}
umask 077
mkdir -p backups
name=$(date -u +%Y-%m-%dT%H-%M-%SZ)
# A backup gets its real name only when it is complete. An unfinished one is never kept.
partial=backups/unfinished-$name
trap 'rm -rf "$partial"' EXIT
mkdir "$partial"

# The database first. If a student uploads something in between, we only have a file too much.
# The other way round, a document would be without its file.
docker compose exec -T db sh -c 'pg_dump --format custom --username "$POSTGRES_USER" "$POSTGRES_DB"' \
  < /dev/null > "$partial/database.dump"
# tar ends with 1 if a file changed or was deleted meanwhile. That is normal here.
docker compose run --rm -T --no-deps migrate \
  tar --directory /data/storage --exclude '*.part' --exclude ./.restore --create --file - . \
  < /dev/null > "$partial/uploads.tar" || [ $? -eq 1 ]
git rev-parse HEAD > "$partial/version.txt"

# Can both files be read again?
docker compose exec -T db pg_restore --list < "$partial/database.dump" > /dev/null
tar --list --file "$partial/uploads.tar" > /dev/null
(cd "$partial" && sha256sum database.dump uploads.tar version.txt > SHA256SUMS)

mv "$partial" "backups/$name"
echo "Backup: backups/$name ($(du -sh "backups/$name" | cut -f1))"

# Delete the oldest ones. The names sort by time.
find backups -mindepth 1 -maxdepth 1 -type d -name '20*Z' | sort | head -n "-$keep" | xargs -r rm -rf --
