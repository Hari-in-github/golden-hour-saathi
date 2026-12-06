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
    google_cloud_project: str | None = Field(default=None)  # GOOGLE_CLOUD_PROJECT; else taken from the credentials
    google_cloud_location: str = Field(default="us-central1")
    google_application_credentials: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None)

    # Models
    # Verified on this project: gemini-3.8-live replies in Hindi from us-central1.
    live_model: str = "gemini-3.8-live"
    flash_model: str = "gemini-2.5-flash"
    enterprise_data_store_id: str | None = None
    # Off by default: a failed Gemini connection is shown as an error, never replaced by scripted replies.
    allow_simulator: bool = False
    # Pause (ms) after which the speaker's turn is taken as finished.
    end_of_speech_silence_ms: int = 500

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
        if adc.exists() or os.environ.get("K_SERVICE"):
            # Local ADC file, or Cloud Run (its service account provides credentials).
            return "vertex"
        return "mock"

    def apply_google_env(self) -> None:
        """Point google-genai and ADK at Vertex AI for this project (they read these variables)."""
        if self.google_application_credentials:
            os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", str(self.google_application_credentials))
        if self.resolved_ai_mode() == "vertex":
            os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
            if self.google_cloud_project:
                os.environ.setdefault("GOOGLE_CLOUD_PROJECT", self.google_cloud_project)
            os.environ.setdefault("GOOGLE_CLOUD_LOCATION", self.google_cloud_location)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.apply_google_env()
    return settings
