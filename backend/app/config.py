"""Application settings loaded from the environment."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration; secrets are never given source-code defaults."""

    model_config = SettingsConfigDict(
        env_prefix="SUPPORT_DESK_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./support_desk.db"
    jwt_secret: SecretStr
    demo_password: SecretStr | None = None
    auto_seed: bool = False
    cors_origins: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    legacy_other_team: Literal[
        "Network Access",
        "Identity and Access",
        "Endpoint Support",
        "Software Packaging",
        "Security Operations",
        "HR Systems",
        "Finance Apps",
    ] = "Endpoint Support"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""

    return Settings()