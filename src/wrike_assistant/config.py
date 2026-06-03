"""Application settings, loaded from environment / .env file."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration.

    Values are read from environment variables (or a local ``.env`` file).
    See ``.env.example`` for the full list.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    wrike_token: str = ""
    wrike_base_url: str = "https://www.wrike.com/api/v4"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"

    expected_daily_hours: float = 8.0
    wrike_webhook_secret: str = ""

    # Path to the local SQLite change-feed.
    change_feed_path: str = "wrike_assistant.sqlite"

    # Comma-separated "Project Name=folderId" pairs used by the daily digest.
    digest_projects: str = ""


def get_settings() -> Settings:
    """Return a freshly-loaded :class:`Settings` instance."""
    return Settings()
