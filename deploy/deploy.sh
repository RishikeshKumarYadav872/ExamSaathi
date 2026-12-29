#!/usr/bin/env bash
# Puts a version of the app online:
#   deploy/deploy.sh                 the newest version of main
#   deploy/deploy.sh 1a2b3c4         this version, also to go back to an older one
#   deploy/deploy.sh 1a2b3c4 backups/<time>   the same, with the data of this backup
# It makes a backup first. If something goes wrong before the change, the app just runs on.
set -euo pipefail

main() {
  cd "$(dirname "$0")/.."
  local version=${1:-origin/main} backup=${2:-}
  if [ ! -f .env ]; then
    echo "There are no settings yet. Run deploy/create-env.sh first." >&2
    exit 1
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "Files of the app were changed on this server. See them with: git status" >&2
    exit 1
  fi

  git fetch --quiet origin
  before=$(git rev-parse HEAD)
  trap 'git checkout --quiet --detach "$before"; echo "STOPPED. The new version is not online." >&2' EXIT
  git checkout --quiet --detach "$version"
  GIT_COMMIT=$(git rev-parse --short=7 HEAD)
  export GIT_COMMIT  # Docker Compose uses it for the names of the images.
  docker compose build < /dev/null

  if [ -n "$backup" ]; then
    deploy/restore.sh "$backup" "${3:-}"
  elif [ -n "$(docker compose ps --quiet db)" ]; then
    deploy/backup.sh
    if ! docker compose run --rm -T --no-deps migrate alembic current < /dev/null > /dev/null; then
      echo "A newer version has changed the database, so this version cannot use it." >&2
      echo "Go back with a backup from before that change: $0 $version backups/<time>" >&2
      exit 1
    fi
  fi

  trap 'echo "Something is wrong. Look at: docker compose ps --all; docker compose logs --tail 100" >&2' EXIT
  sed -i "s|^GIT_COMMIT=.*|GIT_COMMIT=$GIT_COMMIT|" .env
  docker compose up --detach --remove-orphans < /dev/null
  docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile < /dev/null
  wait_until_ready
  trap - EXIT
  echo "Version $GIT_COMMIT is online: https://$(sed -n 's/^SITE_ADDRESS=//p' .env)"
  remove_old_images
}

wait_until_ready() {
  local check="fetch('http://127.0.0.1:3000/status').then((r) => r.text())
    .then((page) => process.exit(page.includes('All services are ready') ? 0 : 1))"
  for _ in $(seq 30); do
    if docker compose exec -T frontend node -e "$check" < /dev/null; then return 0; fi
    sleep 2
  done
  return 1
}

# The newest three versions stay. One backend image has more than 3 GB.
remove_old_images() {
  local name
  for name in examsaathi-backend examsaathi-frontend; do
    # Docker refuses to delete an image that is in use, and that is fine.
    docker image ls --format '{{.Repository}}:{{.Tag}}' "$name" | tail -n +4 \
      | xargs -r docker image rm > /dev/null 2>&1 || true
  done
  docker builder prune --force --filter until=240h > /dev/null
}

# In a function, because git replaces this file while it runs.
main "$@"
exit
