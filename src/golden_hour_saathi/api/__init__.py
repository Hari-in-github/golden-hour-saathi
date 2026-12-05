"""FastAPI REST and WebSocket server for Golden Hour Saathi."""

from golden_hour_saathi.api.main import app, create_app

__all__ = ["app", "create_app"]
