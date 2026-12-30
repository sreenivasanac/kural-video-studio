"""The Lucid API. It also serves the built web app, so one process and one origin do everything."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from lucid_api.routers import auth, jobs, media, pacing, presets, rss, settings, showcase, videos
from lucid_api.schemas import ErrorOut
from lucid_api.security import bootstrap_owner
from lucid_core import jobs as job_queue
from lucid_core import pipeline, ytdlp
from lucid_core.config import APP_NAME, get_settings
from lucid_core.db import migrate
from lucid_core.errors import LucidError
from lucid_core.rss import HideTokens
from lucid_pacing.ffmpeg import RenderError, filter_flag

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://www.youtube.com https://s.ytimg.com",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",
        "img-src 'self' data: blob: https://i.ytimg.com https://yt3.ggpht.com https://pbs.twimg.com",
        "media-src 'self' blob: data:",
        "connect-src 'self'",
        "frame-src https://www.youtube.com https://www.youtube-nocookie.com https://platform.twitter.com",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
        "worker-src 'self'",
        "manifest-src 'self'",
    ]
)
# no-transform stops a proxy from rewriting the page and breaking the script policy.
HTML_CACHE = "no-cache, no-transform"
SECURITY_HEADERS = {
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": CSP,
}


class Health(BaseModel):
    ok: bool
    worker_alive: bool
    deployment_mode: str
    ytdlp_plugin_dir: str
    ffmpeg_filter_flag: str


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_settings().validate_startup()
    # Here and not in run(), so it also holds when uvicorn is started directly.
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideTokens) for f in access.filters):
        access.addFilter(HideTokens())
    migrate()
    bootstrap_owner()
    pipeline.reopen_uploads()
    yield


def _filter_flag() -> str:
    try:
        return filter_flag()
    except (RenderError, OSError):
        return "missing"


async def _lucid_error(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, LucidError)
    headers = (
        {"Retry-After": str(error.extra["retry_after"])} if "retry_after" in error.extra else None
    )
    detail: dict[str, Any] = {"code": error.code, "message": error.message, **error.extra}
    return JSONResponse({"detail": detail}, error.status, headers)


def create_app() -> FastAPI:
    app = FastAPI(
        title=APP_NAME,
        version="2.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        responses={"4XX": {"model": ErrorOut}},
    )
    app.add_exception_handler(LucidError, _lucid_error)

    @app.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    for module in (auth, showcase, videos, pacing, media, jobs, settings, presets, rss):
        app.include_router(module.router)

    @app.get("/api/health", tags=["health"])
    def health() -> Health:
        return Health(
            ok=True,
            worker_alive=job_queue.worker_alive(),
            deployment_mode=get_settings().deployment_mode,
            ytdlp_plugin_dir=ytdlp.plugin_status(),
            ffmpeg_filter_flag=_filter_flag(),
        )

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str) -> FileResponse:
        """A built file if there is one, otherwise the app shell (the browser does the routing)."""
        if path.startswith(("api/", "rss/")):
            raise HTTPException(404)
        root = get_settings().web_dist_dir.resolve()
        file = (root / path).resolve()
        if path and file.is_relative_to(root) and file.is_file():
            cache = "no-cache"
            if path.startswith("assets/"):
                cache = "public, max-age=31536000, immutable"
            elif file.suffix == ".html":
                cache = HTML_CACHE
            return FileResponse(file, headers={"Cache-Control": cache})
        if not (root / "index.html").is_file():
            raise HTTPException(404, "The web app isn't built yet. Run `pnpm build`.")
        return FileResponse(root / "index.html", headers={"Cache-Control": HTML_CACHE})

    return app


def run() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(
        create_app(),
        host="127.0.0.1",
        port=get_settings().bind_port,
        # nginx on this machine passes the visitor's address, which the login limit relies on.
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        server_header=False,
        timeout_graceful_shutdown=3,
    )


if __name__ == "__main__":
    run()
