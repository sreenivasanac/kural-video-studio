"""FastAPI control plane entrypoint for Kural Video Studio."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from kural_api.deps import (
    bootstrap_owner_user,
    build_asr_router,
    build_llm_router,
    build_voice_service_deps,
    get_current_user,
)
from kural_api.queue_worker import BatchQueueWorker
from kural_api.render_worker import RenderWorker
from kural_api.routers import auth, config, cost, daemon, health, pacing, queues, rss, videos
from kural_api.routers.daemon import DaemonHub
from kural_core.config import AppSettings, get_settings
from kural_core.db import create_engine_and_sessionmaker, init_db
from kural_core.seed import seed_builtin_data
from kural_voice import VoiceService, create_voice_router


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Create and wire the Kural Video Studio FastAPI application."""
    cfg = settings or get_settings()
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

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
            "https://kural.pragnyalabs.com",
        ],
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
        dependencies=[Depends(get_current_user)],
    )

    return application


app = create_app()


def run() -> None:
    """CLI script entrypoint ``kural-api``."""
    uvicorn.run("kural_api.main:app", host="127.0.0.1", port=8080, reload=False)
