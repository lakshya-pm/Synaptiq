"""Application settings, read from environment variables (and `.env` in development)."""
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT / "chronoreach-backend" / ".env"),
        extra="ignore",
        env_ignore_empty=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite+aiosqlite:///./synaptiq.db"
    # Signs nothing by itself: it encrypts mailbox passwords, so losing it means reconnecting mailboxes.
    secret_key: str = "development-only-secret-key-change-me"
    # Where people open the app. Tracking, unsubscribe and webhook links are built from it.
    public_url: str = "http://localhost:3000"

    allow_signups: bool = True
    session_days: int = 14
    # Global off switch: no email leaves the server while this is false.
    outbound_enabled: bool = True
    # Allow mail servers on private addresses. Only for local development.
    allow_private_mail_hosts: bool = False
    run_worker: bool = True
    worker_interval_seconds: float = 1.5
    inbox_poll_seconds: int = 60

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    ai_daily_limit: int = 1500  # AI requests one account can use per day
    max_leads: int = 500  # per file

    # "Try the demo": a throwaway account with simulated sending. It can never email anyone.
    demo_enabled: bool = True
    demo_max_leads: int = 25
    demo_ai_daily_limit: int = 1500  # across all demo visitors together
    # In a simulation, one day of waiting passes in this many seconds
    simulated_day_seconds: float = 5
    tavily_api_key: str = ""

    # The mailbox Synaptiq itself uses for password resets. Customers connect their own for outreach.
    system_smtp_host: str = ""
    system_smtp_port: int = 587
    system_smtp_user: str = ""
    system_smtp_pass: str = ""
    system_from_email: str = ""

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, url: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                # Hosts hand out addresses for libpq, and asyncpg names these options differently
                url = re.sub(r"([?&])channel_binding=[^&]*&?", r"\1", url).replace("sslmode=", "ssl=").rstrip("?&")
                return "postgresql+asyncpg://" + url[len(prefix):]
        return url

    @field_validator("public_url")
    @classmethod
    def _no_trailing_slash(cls, url: str) -> str:
        url = url.rstrip("/")
        return url if "://" in url else f"https://{url}"

    @model_validator(mode="after")
    def _production_is_safe(self) -> "Settings":
        if self.environment == "production":
            if len(self.secret_key) < 32 or self.secret_key.startswith("development-only"):
                raise ValueError("SECRET_KEY must be a random string of at least 32 characters in production")
            if not self.public_url.startswith("https://"):
                raise ValueError("PUBLIC_URL must be the https:// address of the app in production")
            if self.allow_private_mail_hosts:
                raise ValueError("ALLOW_PRIVATE_MAIL_HOSTS cannot be used in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key or self.groq_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
