"""Настройки приложения из окружения и локального .env."""

import os
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, SecretStr, field_validator


class Settings(BaseModel):
    """Параметры из окружения и локального файла."""
    travel_provider: Literal["fixture", "duffel", "web"] = "fixture"
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    web_api_key: SecretStr | None = None
    web_base_url: str | None = None
    web_model: str | None = None
    duffel_access_token: SecretStr | None = None

    @field_validator("travel_provider", mode="before")
    @classmethod
    def normalize_provider(cls, value):
        """Принимать Duffel и duffel одинаково."""
        return value.strip().lower() if isinstance(value, str) else value


def load_settings() -> Settings:
    load_dotenv()
    return Settings.model_validate({
        field: value
        for field in Settings.model_fields
        if (value := os.getenv(field.upper()))
    })
