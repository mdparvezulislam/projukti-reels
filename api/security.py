"""API authentication guard for the Projukti Reels studio API.

Protects every /api/* route (except a tiny health probe and the external
OAuth callback redirect) with a shared studio token compared in constant
time. The token lives in out/secrets/studio_api_token (0600) or the
STUDIO_API_TOKEN environment variable; the Next.js backend proxy reads the
same token so browser code never holds it.

Under pytest the guard is bypassed unless STUDIO_API_TOKEN_TEST=1, keeping
the existing test suite intact while still testing the guard explicitly.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from core.secrets import api_token_matches, get_api_token

# Paths a browser/health-probe may reach without a token.
_EXEMPT_PATHS: set[tuple[str, str]] = {
    ("GET", "/api/health"),
}

_AUTH_ON_PATH_PREFIXES: tuple[str, ...] = ("/api/", "/docs", "/redoc", "/openapi.json")


def auth_enabled() -> bool:
    """Whether the guard is active in this process."""
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("STUDIO_API_TOKEN_TEST", "") != "1":
        return False
    return True


def _is_exempt(method: str, path: str) -> bool:
    if method.upper() == "OPTIONS":
        return True
    if (method.upper(), path) in _EXEMPT_PATHS:
        return True
    if method.upper() == "GET" and path == "/api/auth/youtube/callback":
        return True
    return False


def _extract_token(request: Request) -> str:
    header = request.headers.get("x-studio-token", "")
    if header:
        return header
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def install_auth_middleware(app: FastAPI) -> None:
    """Add the token guard as the outermost middleware (applied before routes)."""

    @app.middleware("http")
    async def studio_auth_middleware(request: Request, call_next):
        path = request.url.path
        if not path.startswith(_AUTH_ON_PATH_PREFIXES):
            return await call_next(request)
        if _is_exempt(request.method, path):
            return await call_next(request)
        if not auth_enabled():
            return await call_next(request)
        if not api_token_matches(_extract_token(request)):
            return JSONResponse(
                status_code=401,
                content={"detail": "Unauthorized. Provide X-Studio-Token or Authorization: Bearer <token>."},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)


def ensure_token_available() -> str:
    """Create the shared token file on startup (idempotent). Returns masked hint."""
    token = get_api_token(create=True)
    return f"{token[:4]}...{token[-4:]}" if len(token) > 8 else ""

