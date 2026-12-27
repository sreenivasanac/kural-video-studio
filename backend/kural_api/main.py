"""FastAPI control plane entrypoint for Kural Video Studio."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select

from kural_api.deps import (
    bootstrap_owner_user,
    build_asr_router,
    build_llm_router,
    build_voice_service_deps,
    require_scope,
    validate_production_settings,
)
from kural_api.queue_worker import BatchQueueWorker
from kural_api.render_worker import RenderWorker
from kural_api.routers import auth, config, cost, daemon, health, pacing, queues, rss, videos
from kural_api.routers.daemon import DaemonHub
from kural_core.config import AppSettings, get_settings
from kural_core.db import create_engine_and_sessionmaker, init_db
from kural_core.models import User
from kural_core.seed import seed_builtin_data
from kural_voice import VoiceService, create_voice_router

_UMAMI_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_UMAMI_DOMAINS_RE = re.compile(r"^[A-Za-z0-9.,_-]+$")
_CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: https: blob:; "
    "media-src 'self' blob: data:; "
    "connect-src 'self' http://127.0.0.1:* http://localhost:* ws://127.0.0.1:* ws://localhost:* wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)
_ROOT_PUBLIC_ASSETS = ("icon.svg", "manifest.webmanifest", "og-card.png", "robots.txt")
_SAMPLE_MIME_TYPES = {
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".mp4": "video/mp4",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
}


def _resolve_web_dist(settings: AppSettings) -> Path | None:
    configured = settings.kural_web_dist_dir.strip()
    if configured.lower() == "disabled":
        return None
    candidate = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parents[2] / "apps" / "web" / "dist"
    )
    if (candidate / "index.html").is_file():
        return candidate.resolve()
    return None


def _build_spa_html(index_path: Path, website_id: str, domains: str) -> str:
    html = index_path.read_text(encoding="utf-8")
    clean_id = website_id.strip()
    if clean_id and _UMAMI_ID_RE.fullmatch(clean_id):
        clean_domains = domains.strip()
        domains_attr = (
            f' data-domains="{clean_domains}"'
            if clean_domains and _UMAMI_DOMAINS_RE.fullmatch(clean_domains)
            else ""
        )
        snippet = (
            f'    <script defer src="/u/p.js" data-website-id="{clean_id}"'
            f"{domains_attr}></script>\n"
        )
        if "</head>" in html:
            html = html.replace("</head>", f"{snippet}  </head>", 1)
    return html


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Create and wire the Kural Video Studio FastAPI application."""
    cfg = settings or get_settings()
    validate_production_settings(cfg)
    engine, session_factory = create_engine_and_sessionmaker(cfg.kural_db_url)
    llm_router = build_llm_router(cfg)
    asr_router = build_asr_router(cfg)
    voice_deps = build_voice_service_deps(session_factory, cfg)
    voice_service = VoiceService(voice_deps)
    daemon_hub = DaemonHub()
    render_worker = RenderWorker(session_factory, cfg)
    queue_worker = BatchQueueWorker(
        session_factory,
        cfg,
        asr_router,
        llm_router,
        render_worker,
        daemon_hub,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        await init_db(engine)
        async with session_factory() as session:
            await seed_builtin_data(session)
            await bootstrap_owner_user(session, cfg)
            if not cfg.kural_dev_mode:
                any_user = await session.scalar(select(User.id).limit(1))
                if any_user is None:
                    raise RuntimeError(
                        "Production mode requires KURAL_ADMIN_PASSWORD_HASH or an existing user in the database."
                    )
        await render_worker.recover_on_startup()
        if cfg.kural_auto_queue_worker:
            await queue_worker.recover_on_startup()
        yield
        await queue_worker.shutdown()
        await render_worker.shutdown()
        voice_svc = getattr(application.state, "voice_service", None)
        if voice_svc is not None:
            await voice_svc.shutdown()
        await engine.dispose()

    application = FastAPI(
        title="Kural Video Studio API",
        version="0.1.0",
        description=(
            "Indic code-mixed ASR, ToS-safe LLM insights, breath-safe natural pacing, "
            "and decoupled preview-gated Voice Studio."
        ),
        docs_url="/docs" if cfg.kural_dev_mode else None,
        redoc_url="/redoc" if cfg.kural_dev_mode else None,
        lifespan=lifespan,
    )

    application.state.settings = cfg
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.llm_router = llm_router
    application.state.asr_router = asr_router
    application.state.voice_deps = voice_deps
    application.state.voice_service = voice_service
    application.state.daemon_hub = daemon_hub
    application.state.render_worker = render_worker
    application.state.queue_worker = queue_worker

    @application.middleware("http")
    async def security_headers_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=()")
        content_type = response.headers.get("content-type", "")
        if "text/html" in content_type.lower():
            response.headers["Cache-Control"] = "no-cache, no-transform"
            if request.url.path in {"/docs", "/redoc"} and cfg.kural_dev_mode:
                response.headers.setdefault(
                    "Content-Security-Policy",
                    (
                        "default-src 'self'; "
                        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
                        "font-src 'self' https://fonts.gstatic.com data:; "
                        "img-src 'self' data: https://fastapi.tiangolo.com https:; "
                        "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
                    ),
                )
            else:
                response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Core routers
    application.include_router(health.router)
    application.include_router(daemon.router)
    application.include_router(auth.router)
    application.include_router(videos.router)
    application.include_router(config.router)
    application.include_router(pacing.router)
    application.include_router(queues.router)
    application.include_router(cost.router)
    application.include_router(rss.router)

    # Decoupled Voice Studio router mounted at /api/voice/* via contracts-only deps
    application.include_router(
        create_voice_router(voice_deps, service=voice_service),
        prefix="/api/voice",
        dependencies=[Depends(require_scope("voice"))],
    )

    # Production SPA serving (mounted after all API & RSS routers, excluded from OpenAPI)
    web_dist = _resolve_web_dist(cfg)
    if web_dist is not None:
        index_html = _build_spa_html(
            web_dist / "index.html",
            cfg.kural_umami_website_id,
            cfg.kural_umami_domains,
        )
        assets_dir = (web_dist / "assets").resolve()

        @application.get("/assets/{asset_path:path}", include_in_schema=False)
        async def serve_spa_asset(asset_path: str) -> Response:
            target = (assets_dir / asset_path).resolve()
            if not target.is_relative_to(assets_dir) or not target.is_file():
                raise HTTPException(status_code=404, detail="Asset not found.")
            return FileResponse(
                target,
                headers={"Cache-Control": "public, max-age=31536000, immutable"},
            )

        for filename in _ROOT_PUBLIC_ASSETS:
            asset_file = (web_dist / filename).resolve()
            if asset_file.is_file():
                def _make_root_asset_handler(file_path: Path) -> Callable[[], Awaitable[Response]]:
                    async def _serve_root_asset() -> Response:
                        return FileResponse(file_path)

                    return _serve_root_asset

                application.add_api_route(
                    f"/{filename}",
                    _make_root_asset_handler(asset_file),
                    methods=["GET"],
                    include_in_schema=False,
                )

        @application.head("/", include_in_schema=False)
        async def head_spa_root() -> Response:
            return Response(status_code=200, headers={"Content-Type": "text/html; charset=utf-8"})

        samples_dir = (web_dist / "samples").resolve()

        @application.get("/samples/{sample_path:path}", include_in_schema=False)
        @application.head("/samples/{sample_path:path}", include_in_schema=False)
        async def serve_sample_media(sample_path: str, request: Request) -> Response:
            if not sample_path or sample_path.startswith("/") or "\\" in sample_path:
                raise HTTPException(status_code=400, detail="Invalid sample path.")
            target = (samples_dir / sample_path).resolve()
            if not target.is_relative_to(samples_dir) or not target.is_file():
                raise HTTPException(status_code=404, detail="Sample asset not found.")
            media_type = _SAMPLE_MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
            return rss.stream_file_with_range(
                target,
                request,
                media_type=media_type,
                download_filename=target.name,
            )

        @application.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa_fallback(full_path: str) -> Response:
            if (
                full_path == "api"
                or full_path.startswith("api/")
                or full_path == "rss"
                or full_path.startswith("rss/")
                or full_path == "samples"
                or full_path.startswith("samples/")
                or full_path.startswith("u/")
            ):
                raise HTTPException(status_code=404, detail="Not found.")
            return HTMLResponse(index_html)

    return application


app = create_app()


def run() -> None:
    """CLI script entrypoint ``kural-api``."""
    uvicorn.run("kural_api.main:app", host="127.0.0.1", port=8080, reload=False)
