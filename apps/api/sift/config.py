from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PKG_DIR = Path(__file__).resolve().parent
API_DIR = PKG_DIR.parent
REPO_ROOT = API_DIR.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", API_DIR / ".env"), extra="ignore")

    database_url: str = f"sqlite:///{(API_DIR / 'sift.db').as_posix()}"
    cors_origins: str = "http://localhost:3000"

    # "mock" serves the seeded fixture dataset for all three platforms; "live" uses real adapters.
    adapter_mode: Literal["mock", "live"] = "mock"
    mock_delay_ms: int = 120

    default_location: str = "Fullerton, CA"
    default_zip: str = "92831"
    default_radius_miles: int = 30

    llm_provider: Literal["anthropic", "local", "none"] = "none"
    anthropic_api_key: str | None = None
    llm_fast_model: str = "claude-haiku-5-5"
    llm_strong_model: str = "claude-sonnet-5-5"
    llm_vision: bool = False
    llm_review: bool = True  # per-listing LLM summary (the costly part; results are cached by content)
    llm_review_max: int = 20  # at most this many listings reviewed per search
    local_llm_base_url: str = "http://localhost:11434/v1"
    local_llm_model: str = "llama3.2"
    llm_timeout_s: float = 30.0

    ebay_client_id: str | None = None
    ebay_client_secret: str | None = None
    ebay_marketplace: str = "EBAY_US"

    fb_profile_dir: Path = Path.home() / ".sift" / "fb-profile"
    browser_headless: bool = True

    cache_ttl_s: int = 900
    market_ttl_s: int = 6 * 3600
    ebay_rate_per_s: float = 2.0
    offerup_rate_per_s: float = 0.5  # <= 1 req / 2s
    facebook_rate_per_s: float = 0.25  # <= 1 req / 4s

    scheduler_enabled: bool = True
    watchlist_llm: bool = False  # scheduled runs use rules only unless this is on (LLM reviews cost money)
    public_web_url: str = "http://localhost:3000"
    ntfy_url: str | None = None  # full topic URL, e.g. https://ntfy.example.com/sift
    discord_webhook_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_to: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
