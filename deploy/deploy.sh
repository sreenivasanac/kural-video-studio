#!/usr/bin/env bash
set -euo pipefail

# Deploy Kural Video Studio to Hetzner CX33 (hetzner-agent).
# Builds apps/web/dist locally, syncs backend + built SPA without touching secrets,
# runs Alembic migrations, restarts systemd service, and checks /api/health.

REMOTE_HOST="${KURAL_DEPLOY_HOST:-hetzner-agent}"
REMOTE_DIR="${KURAL_DEPLOY_DIR:-~/apps/kural-video-studio}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "1/4 Building @kural/web locally..."
cd "$REPO_ROOT"
pnpm run build:web

echo "2/4 Syncing backend, deploy templates, and apps/web/dist to ${REMOTE_HOST}:${REMOTE_DIR}..."
rsync -az --delete \
  --exclude '.git' \
  --exclude '.env' \
  --exclude '.env.*' \
  --exclude 'node_modules' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  --exclude '.pytest_cache' \
  --exclude '.ruff_cache' \
  --exclude '.build' \
  --exclude 'media_cache' \
  --exclude '*.db' \
  --exclude '*.db-wal' \
  --exclude '*.db-shm' \
  --exclude 'test-shots' \
  --exclude 'apps/web/src' \
  --exclude 'apps/extension' \
  --exclude 'native' \
  "$REPO_ROOT/" "${REMOTE_HOST}:${REMOTE_DIR}/"

echo "3/4 Installing backend dependencies, migrating DB, and restarting service..."
ssh "$REMOTE_HOST" "bash -lc 'set -euo pipefail
  cd ${REMOTE_DIR}/backend
  ~/.local/bin/uv sync --frozen --no-dev
  ~/.local/bin/uv run --no-sync alembic upgrade head
  sudo systemctl restart kural-video-studio
'"

echo "4/4 Waiting for local health on Hetzner..."
ssh "$REMOTE_HOST" "bash -lc 'set -euo pipefail
  for i in \$(seq 1 30); do
    if curl -fsS --max-time 3 http://127.0.0.1:8080/api/health; then
      exit 0
    fi
    sleep 1
  done
  echo \"Health check did not succeed within 30s\" >&2
  exit 1
'"
echo ""
echo "Deploy complete."
