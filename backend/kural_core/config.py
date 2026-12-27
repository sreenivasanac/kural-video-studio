"""Runtime environment settings for Kural Video Studio."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Typed environment configuration matching ``.env.example``."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core & Auth
    kural_secret_key: str = "kural-dev-secret-change-in-production"
    kural_admin_email: str = "admin@kural.local"
    kural_admin_password_hash: str = ""
    kural_db_url: str = "sqlite+aiosqlite:///./kural.db"
    kural_media_dir: str = "./media_cache"
    kural_daemon_signing_key: str = ""
    kural_dev_mode: bool = True
    kural_auto_render_download: bool = True
    kural_auto_queue_worker: bool = True
    kural_auto_voice_worker: bool = True
    kural_ytdlp_cookies_file: str = ""
    kural_apple_bridge_secret: str = ""
    kural_rp_id: str = "localhost"
    kural_rp_name: str = "Kural Video Studio"
    kural_rp_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://localhost:8080,http://127.0.0.1:8080,"
        "https://kural.pragnyalabs.com"
    )
    kural_cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "https://kural.pragnyalabs.com"
    )
    kural_web_dist_dir: str = ""
    kural_umami_website_id: str = ""
    kural_umami_domains: str = "kural.pragnyalabs.com"

    # Ingestion & ASR
    supadata_api_key: str = ""
    sarvam_api_key: str = ""
    kapture_api_key: str = ""

    # LLM (Strictly ToS-Safe: BYOK & Official Sign in with ChatGPT)
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_siwc_client_id: str = ""
    anthropic_api_key: str = ""
    openrouter_api_key: str = ""

    # Voice & Opt-In GPU Lip-Sync
    elevenlabs_api_key: str = ""
    fish_api_key: str = ""
    krisp_api_key: str = ""
    modal_token_id: str = ""
    modal_token_secret: str = ""
    heygen_api_key: str = ""

    @property
    def media_path(self) -> Path:
        path = Path(self.kural_media_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def rp_origins_list(self) -> list[str]:
        return [o.strip() for o in self.kural_rp_origins.split(",") if o.strip()]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.kural_cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return cached process settings."""
    return AppSettings()
