#!/usr/bin/env bash
# Replaces the database and all uploaded PDFs with a backup:
#   deploy/restore.sh backups/2027-01-31T02-30-00Z
# Everything newer than the backup is lost. If something is wrong with the backup, it stops
# before the current data is touched.
set -euo pipefail

in_db() { docker compose exec -T db sh -ec "$1"; }
app() { docker compose run --rm -T --no-deps migrate sh -ec "$1"; }

main() {
  cd "$(dirname "$0")/.."
  local backup=${1:-}
  if [ ! -f "$backup/SHA256SUMS" ]; then
    echo "Usage: $0 backups/<time> [--yes]" >&2
    exit 1
  fi
  (cd "$backup" && sha256sum --check --quiet SHA256SUMS)

  if [ "${2:-}" != --yes ]; then
    echo "This deletes all data that is on this server now and puts back $backup."
    read -r -p "Type the word restore to go on: " answer
    if [ "$answer" != restore ]; then
      echo "Nothing was changed."
      exit 1
    fi
  fi

  docker compose up --detach --wait db < /dev/null

  echo "1/3 Reading the backup into a new database, next to the current one"
  new_database
  # A role belongs to the whole server and is not in the backup. On a new server, only our
  # migrations create it. So they run once in a database that we throw away.
  migrate_new_database
  new_database
  in_db 'pg_restore --exit-on-error --username "$POSTGRES_USER" --dbname restored' < "$backup/database.dump"
  # The backup can be older than the app. If this update fails, the current data is still there.
  migrate_new_database

  echo "2/3 Reading the PDFs"
  app 'cd /data/storage; rm -rf .restore; mkdir .restore; tar --directory .restore --extract --file -' \
    < "$backup/uploads.tar"

  echo "3/3 Replacing the current data"
  trap 'echo "Not finished, so the app may be offline. Run the same command again." >&2' EXIT
  docker compose stop caddy frontend api worker study-worker < /dev/null
  # Both names change in one step, so there is always a database with the right name.
  in_db 'psql --quiet --single-transaction --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    --command "ALTER DATABASE \"$POSTGRES_DB\" RENAME TO replaced" \
    --command "ALTER DATABASE restored RENAME TO \"$POSTGRES_DB\""' < /dev/null
  app 'cd /data/storage
    find . -mindepth 1 -maxdepth 1 ! -name .restore -exec rm -rf {} +
    find .restore -mindepth 1 -maxdepth 1 -exec mv --target-directory . {} +
    rmdir .restore' < /dev/null
  in_db 'dropdb --username "$POSTGRES_USER" replaced' < /dev/null
  docker compose up --detach < /dev/null
  deploy/wait-until-ready.sh
  trap - EXIT
  echo "Restored $backup"
}

new_database() {
  in_db 'dropdb --if-exists --username "$POSTGRES_USER" replaced
    dropdb --if-exists --username "$POSTGRES_USER" restored
    createdb --username "$POSTGRES_USER" --template template0 restored' < /dev/null
}

migrate_new_database() {
  app 'DATABASE_URL="${DATABASE_URL%/*}/restored" alembic upgrade head' < /dev/null
}

main "$@"
exit
