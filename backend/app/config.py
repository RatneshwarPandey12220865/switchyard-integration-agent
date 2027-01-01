import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "development-only-secret-change-me-now"
# Fernet keys are 32 url-safe base64 bytes. This one is public, so production refuses it.
_DEV_KEY = "c3dpdGNoeWFyZC1kZXYtb25seS1rZXktMzItYnl0ZXM="


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),  # the same file Docker Compose reads, or one in backend/
        env_prefix="SWITCHYARD_",
        env_ignore_empty=True,
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite+aiosqlite:///./switchyard.db"
    # Empty: runs execute inside the API process. Set: they go to a worker over Redis Streams.
    redis_url: str = ""

    jwt_secret: str = _DEV_SECRET
    token_key: str = _DEV_KEY
    session_hours: int = 12
    public_url: str = "http://localhost:3100"

    # Where the company systems live. The sandbox serves all four.
    systems_url: str = "http://127.0.0.1:8200"
    # The same systems as seen from a browser, for the consent page.
    browser_systems_url: str = "http://localhost:8200"
    # The sandbox controls (outages, delays) are offered in the interface when this is true.
    sandbox_controls: bool = True
    oauth_client_id: str = "switchyard"
    oauth_client_secret: str = "sandbox-secret"
    webhook_secret: str = "sandbox-webhook-secret"
    # Prepare a notice whenever the ERP reports a delayed order.
    react_to_events: bool = True

    # "auto" takes DeepSeek when its key is set, then Claude when it has a credential, and
    # the offline planner otherwise.
    llm_provider: Literal["auto", "deepseek", "claude", "offline"] = "auto"
    deepseek_api_key: SecretStr = Field(SecretStr(""), validation_alias="DEEPSEEK_API_KEY")
    deepseek_model: str = "deepseek-flash"
    deepseek_effort: Literal["none", "low", "high", "max"] = "high"
    claude_model: str = "claude-opus-5-6"
    claude_effort: Literal["low", "medium", "high"] = "medium"
    max_turns: int = 12

    @property
    def provider(self) -> str:
        if self.llm_provider != "auto":
            return self.llm_provider
        if self.deepseek_api_key:
            return "deepseek"
        if os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"):
            return "claude"
        return "offline"

    def check_production(self) -> None:
        if self.environment == "production" and (
            self.jwt_secret == _DEV_SECRET or self.token_key == _DEV_KEY
        ):
            raise RuntimeError("Set SWITCHYARD_JWT_SECRET and SWITCHYARD_TOKEN_KEY in production")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.check_production()
    return settings
