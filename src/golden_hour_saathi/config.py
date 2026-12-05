from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Golden Hour Saathi"
    env: Literal["local", "cloud"] = "local"

    # Auth & Gemini / Vertex AI settings
    ai_mode: Literal["auto", "vertex", "gemini_api", "mock"] = "auto"
    google_cloud_project: str = Field(default="gen-lang-client-0749070309")
    google_cloud_location: str = Field(default="global")
    google_application_credentials: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None)

    # Models
    live_model: str = "gemini-live-2.5-flash-preview-native-audio"
    flash_model: str = "gemini-2.5-flash"
    enterprise_data_store_id: str | None = None

    # Integrations
    google_maps_api_key: str | None = None
    storage_backend: Literal["sqlite", "firestore"] = "sqlite"
    sqlite_path: Path = Path("data/golden_hour_saathi.db")

    # Pricing estimate (USD / INR per live audio minute for cost-per-case telemetry)
    live_audio_cost_per_min_inr: float = 1.45

    def resolved_ai_mode(self) -> Literal["vertex", "gemini_api", "mock"]:
        if self.ai_mode != "auto":
            return self.ai_mode
        if self.gemini_api_key or os.environ.get("GEMINI_API_KEY"):
            return "gemini_api"
        if self.google_application_credentials or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            return "vertex"
        adc = Path(os.path.expandvars(r"%APPDATA%\gcloud\application_default_credentials.json"))
        if adc.exists():
            return "vertex"
        return "mock"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
