# Stage 1: Build @kural/web static SPA bundle
FROM node:22-slim AS web-builder
WORKDIR /src

RUN corepack enable && corepack prepare pnpm@12.18.0 --activate

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.base.json ./
COPY apps/web/package.json apps/web/package.json
COPY apps/extension/package.json apps/extension/package.json
COPY packages/shared-types/package.json packages/shared-types/package.json
COPY packages/ui/package.json packages/ui/package.json

RUN pnpm install --frozen-lockfile --config.strictDepBuilds=false

COPY packages/ packages/
COPY apps/web/ apps/web/
RUN pnpm run build:web

# Stage 2: Runtime FastAPI control plane + built SPA
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    KURAL_WEB_DIST_DIR=/app/web_dist \
    KURAL_DB_URL=sqlite+aiosqlite:////data/kural.db \
    KURAL_MEDIA_DIR=/data/media_cache \
    FORWARDED_ALLOW_IPS="127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16"

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg \
      ca-certificates \
      curl \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv yt-dlp

COPY backend/ /app/backend/
COPY --from=web-builder /src/apps/web/dist /app/web_dist

WORKDIR /app/backend
RUN uv sync --frozen --no-dev \
    && useradd --create-home --shell /usr/sbin/nologin kural \
    && mkdir -p /data/media_cache \
    && chown -R kural:kural /app /data

USER kural
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/api/health | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get('status')=='ok' and d.get('database')=='ok' else 1)"

CMD ["sh", "-c", "uv run --no-sync alembic upgrade head && exec uv run --no-sync uvicorn kural_api.main:app --host 0.0.0.0 --port 8080 --workers 1 --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\""]
