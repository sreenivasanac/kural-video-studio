#!/bin/sh
# Run Lucid (API, worker and built web app) on a throwaway database for the browser tests.
#   serve.sh          no provider keys, so nothing can cost money
#   serve.sh live     uses the keys in the repository's .env and an empty library
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
mode=${1:-offline}
data="$here/.data/$mode"
rm -rf "$data"
mkdir -p "$data"

port=${LUCID_BIND_PORT:-8186}
export LUCID_BIND_PORT="$port" LUCID_PUBLIC_ORIGIN="http://localhost:$port" LUCID_WEBAUTHN_RP_ID=localhost
export LUCID_DB_PATH="$data/lucid.db" LUCID_MEDIA_DIR="$data/media" LUCID_WEB_DIST_DIR="$root/apps/web/dist"
export LUCID_ADMIN_EMAIL=owner@example.test LUCID_DEPLOYMENT_MODE=local
# Small pieces, so a test can interrupt an upload half-way.
export LUCID_UPLOAD_CHUNK_MAX_MB=${LUCID_UPLOAD_CHUNK_MAX_MB:-1} LUCID_LOGIN_RATE_LIMIT=1000
if [ "$mode" = live ]; then
  export LUCID_ENV_FILE="$root/.env"
else
  export LUCID_ENV_FILE=/nonexistent
  LUCID_SESSION_SECRET=$(openssl rand -hex 32)
  LUCID_VAULT_KEY=$(openssl rand -base64 32)
  export LUCID_SESSION_SECRET LUCID_VAULT_KEY
fi

cd "$root/backend"
LUCID_ADMIN_PASSWORD_HASH=$(uv run python -c 'from lucid_api.security import hash_password; print(hash_password("browser-test-password"))')
export LUCID_ADMIN_PASSWORD_HASH
[ "$mode" = live ] || uv run python "$here/seed.py"
uv run lucid-worker &
worker=$!
trap 'kill $worker 2>/dev/null' EXIT INT TERM
uv run lucid-api &
api=$!
trap 'kill $worker $api 2>/dev/null' EXIT INT TERM
wait $api
