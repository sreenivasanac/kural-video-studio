"""Shared pytest fixtures for Kural Video Studio backend tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from kural_api.deps import DEV_DEFAULT_PASSWORD, bootstrap_owner_user
from kural_api.main import create_app
from kural_core.config import AppSettings
from kural_core.db import create_engine_and_sessionmaker, init_db
from kural_core.seed import seed_builtin_data


@pytest.fixture
def test_settings(tmp_path: Path) -> AppSettings:
    db_file = tmp_path / "test_kural.db"
    media_dir = tmp_path / "media_cache"
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        kural_secret_key="test-secret-key-for-kural-pytest",
        kural_admin_email="admin@kural.local",
        kural_admin_password_hash="",
        kural_db_url=f"sqlite+aiosqlite:///{db_file}",
        kural_media_dir=str(media_dir),
        kural_dev_mode=True,
        kural_auto_render_download=False,
        kural_auto_queue_worker=False,
        kural_auto_voice_worker=False,
    )


@pytest_asyncio.fixture
async def db_engine_and_session(
    test_settings: AppSettings,
) -> AsyncIterator[tuple[AsyncEngine, async_sessionmaker[AsyncSession]]]:
    engine, session_factory = create_engine_and_sessionmaker(test_settings.kural_db_url)
    await init_db(engine)
    async with session_factory() as session:
        await seed_builtin_data(session)
        await bootstrap_owner_user(session, test_settings)
    yield engine, session_factory
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(
    db_engine_and_session: tuple[AsyncEngine, async_sessionmaker[AsyncSession]],
) -> AsyncIterator[AsyncSession]:
    _engine, session_factory = db_engine_and_session
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def api_client(test_settings: AppSettings) -> AsyncIterator[AsyncClient]:
    app = create_app(test_settings)
    # Manually run lifespan initialization so AsyncClient hits an initialized DB.
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


@pytest_asyncio.fixture
async def authed_client(api_client: AsyncClient) -> AsyncClient:
    resp = await api_client.post(
        "/api/auth/login",
        json={"email": "admin@kural.local", "password": DEV_DEFAULT_PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    return api_client
