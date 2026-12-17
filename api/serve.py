"""Run the FastAPI studio API with host/port resolved from Settings (.env + SQLite overrides)."""

from __future__ import annotations

import uvicorn

from core.ai_router import get_runtime_setting
from core.config import settings


def main() -> None:
    host = get_runtime_setting("API_HOST", settings.api_host) or "127.0.0.1"
    port = int(get_runtime_setting("API_PORT", str(settings.api_port)) or 8000)
    uvicorn.run("api.main:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
