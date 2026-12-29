#!/usr/bin/env bash
# Makes the settings of a new server, with random secrets. Run it once:
#   deploy/create-env.sh study.example.com
set -euo pipefail
cd "$(dirname "$0")/.."

address=${1:-}
if [[ ! $address =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]]; then
  echo "Usage: $0 study.example.com   (small letters, without https://)" >&2
  exit 1
fi
if [ -e .env ]; then
  # A new database password would lock us out of the existing database.
  echo ".env exists already. It was not changed." >&2
  exit 1
fi

umask 077  # Only this user may read the file.
sed -e "s|^SITE_ADDRESS=$|&$address|" \
  -e "s|^JWT_SECRET=$|&$(openssl rand -hex 32)|" \
  -e "s|^POSTGRES_PASSWORD=$|&$(openssl rand -hex 32)|" \
  .env.production.example > .env
echo "Created .env. Now add your GEMINI_API_KEY to it: nano .env"
