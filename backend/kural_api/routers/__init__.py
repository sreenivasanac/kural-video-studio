"""Modular FastAPI routers for ``kural_api``."""

from kural_api.routers import auth, config, cost, daemon, health, pacing, queues, rss, videos

__all__ = ["auth", "config", "cost", "daemon", "health", "pacing", "queues", "rss", "videos"]
