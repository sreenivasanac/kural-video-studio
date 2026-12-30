"""Settings, read from the environment and the repo-root .env file."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_NAME = "Lucid"

# Provider name -> environment variable. A key saved in Settings wins over the environment.
PROVIDER_ENV = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "sarvam": "SARVAM_API_KEY",
    "fish": "FISH_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
    "cartesia": "CARTESIA_API_KEY",
    "youtube": "YOUTUBE_API_KEY",
}


class ConfigError(RuntimeError):
    """Startup configuration is missing or unsafe."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LUCID_", extra="ignore")

    deployment_mode: Literal["local", "hosted"] = "local"
    bind_port: int = 8085
    db_path: Path = REPO_ROOT / "backend/data/lucid.db"
    media_dir: Path = REPO_ROOT / "backend/data/media"
    web_dist_dir: Path = REPO_ROOT / "apps/web/dist"

    session_secret: str = ""
    vault_key: str = ""
    vault_key_version: str = "v1"
    vault_keys_json: str = ""  # {"v1": "<base64>", ...}: old versions kept for decryption
    admin_email: str = ""
    admin_password_hash: str = ""
    webauthn_rp_id: str = "localhost"
    public_origin: str = "http://localhost:8085"
    extra_origins: str = ""

    confirm_cost_threshold_micro_usd: int = 250_000  # $0.25
    max_job_cost_micro_usd: int = 5_000_000  # $5.00
    monthly_cost_cap_micro_usd: int = 15_000_000  # $15.00
    default_model: str = "gemini:gemini-3.5-flash-lite"

    upload_chunk_max_mb: int = 20
    upload_max_mb: int = 2048
    upload_max_hours: float = 4
    upload_ttl_hours: int = 24
    disk_free_floor_gb: float = 2
    media_cache_max_gb: float = 4
    render_source_max_mb: int = 2048  # largest video fetched for a render
    max_concurrent_ffmpeg_renders: int = 1

    comments_ttl_days: int = 30
    sse_heartbeat_sec: float = 25
    job_lease_sec: int = 60
    login_rate_limit: int = 10
    login_rate_window_sec: int = 900
    session_days: int = 14

    ytdlp_binary: str = "yt-dlp"
    ytdlp_plugin_dir: str = ""
    ytdlp_proxy_url: str = ""
    ollama_url: str = "http://localhost:11434"
    lmstudio_url: str = "http://localhost:1234"
    ollama_allowlist: str = ""

    # Provider keys carry no LUCID_ prefix.
    provider_keys: dict[str, str] = Field(default_factory=dict, exclude=True, repr=False)

    @property
    def hosted(self) -> bool:
        return self.deployment_mode == "hosted"

    @property
    def origins(self) -> list[str]:
        extra = [o.strip().rstrip("/") for o in self.extra_origins.split(",")]
        return [self.public_origin.rstrip("/"), *[o for o in extra if o]]

    @property
    def allowed_ollama_urls(self) -> list[str]:
        return [u.strip().rstrip("/") for u in self.ollama_allowlist.split(",") if u.strip()]

    def validate_startup(self) -> None:
        """Refuse to start a hosted deployment that is missing secrets or an owner account."""
        if self.session_secret and self.session_secret == self.vault_key:
            raise ConfigError("LUCID_SESSION_SECRET and LUCID_VAULT_KEY must be different keys.")
        if not self.hosted:
            return
        required = {
            "LUCID_SESSION_SECRET": len(self.session_secret) >= 32,
            "LUCID_VAULT_KEY": bool(self.vault_key),
            "LUCID_ADMIN_EMAIL": bool(self.admin_email),
            "LUCID_ADMIN_PASSWORD_HASH": self.admin_password_hash.startswith("$argon2id$"),
            "LUCID_WEBAUTHN_RP_ID": self.webauthn_rp_id not in ("", "localhost"),
            "LUCID_PUBLIC_ORIGIN": self.public_origin.startswith("https://"),
        }
        missing = [name for name, ok in required.items() if not ok]
        if missing:
            raise ConfigError("Hosted mode needs a valid value for: " + ", ".join(missing))


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            name, sep, value = line.partition("=")
            if sep and not name.lstrip().startswith("#"):
                values[name.strip()] = value.strip().strip("'\"")
    return values


@lru_cache
def get_settings() -> Settings:
    env_file = Path(os.environ.get("LUCID_ENV_FILE", REPO_ROOT / ".env"))
    file_values = _read_env_file(env_file)
    keys = {p: os.environ.get(v) or file_values.get(v, "") for p, v in PROVIDER_ENV.items()}
    return Settings(_env_file=env_file, provider_keys=keys)  # type: ignore[call-arg]
