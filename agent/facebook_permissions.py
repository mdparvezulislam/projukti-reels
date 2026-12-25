"""Facebook Page permission diagnostics and safe quarantine.

This module diagnoses Facebook Page access-token health with the read-only Meta
Graph API ``GET /debug_token`` endpoint and persists outcomes in a lazily created
SQLite table owned by this module (``core/db.py`` is not edited).

Security invariants
-------------------
* Access tokens are never logged, never persisted in health rows and never
  returned in scan result dicts. Reasons/messages are scrubbed through
  :func:`sanitize_message` (and :func:`sanitize_result` is a second safety net).
* Only read-only Graph endpoints are called. Destination rows are only updated
  when a caller explicitly passes ``apply=True`` / ``--apply-quarantine``.
* The CLI never enables httpx request logging (httpx at INFO logs request URLs,
  which contain the ``input_token``/``access_token`` query parameters).

Publishing integration
-----------------------
``agent/publisher.py`` is intentionally not edited here. To make future
publishing skip unhealthy Pages, call :func:`filter_healthy_destination_rows` on
the destination rows built in ``publish_render`` and/or
:func:`partition_destination_rows` to surface ``skipped_unhealthy`` results.
See ``docs/FACEBOOK_PERMISSION_FIX.md`` for the exact integration patch.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.runtime import get_runtime_setting
from core.secrets import decrypt_token

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

REQUIRED_SCOPES: tuple[str, ...] = (
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
)
PAGE_CONTENT_SCOPES: frozenset[str] = frozenset({"pages_read_engagement", "pages_manage_posts"})

STATUS_OK = "ok"
STATUS_MISSING_SCOPES = "missing_scopes"
STATUS_INVALID = "invalid"
STATUS_WRONG_PAGE = "wrong_page"
# Not one of the four required classifications: transport/Graph errors are
# reported as "error" and are NOT persisted so a transient failure cannot erase
# a known health verdict. They are never quarantined.
STATUS_ERROR = "error"
STATUS_UNKNOWN = "unknown"

QUARANTINE_STATUSES: frozenset[str] = frozenset(
    {STATUS_MISSING_SCOPES, STATUS_INVALID, STATUS_WRONG_PAGE}
)

HEALTH_TABLE = "facebook_page_health"
DEFAULT_GRAPH_VERSION = "v27.0"
DEFAULT_OAUTH_REDIRECT_ENV = "META_OAUTH_REDIRECT_URI"

HEALTH_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS facebook_page_health (
    destination_id INTEGER PRIMARY KEY REFERENCES destinations(id) ON DELETE CASCADE,
    page_id TEXT NOT NULL DEFAULT '',
    page_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown',
    granted_scopes_json TEXT NOT NULL DEFAULT '[]',
    missing_scopes_json TEXT NOT NULL DEFAULT '[]',
    reason TEXT NOT NULL DEFAULT '',
    guidance TEXT NOT NULL DEFAULT '',
    credential_type TEXT NOT NULL DEFAULT '',
    app_id TEXT NOT NULL DEFAULT '',
    expires_at INTEGER NOT NULL DEFAULT 0,
    data_access_expires_at INTEGER NOT NULL DEFAULT 0,
    credential_source TEXT NOT NULL DEFAULT '',
    checked_at TEXT NOT NULL DEFAULT '',
    quarantined_at TEXT NOT NULL DEFAULT '',
    quarantine_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
)
"""

_UPSERT_HEALTH_SQL = """
INSERT INTO facebook_page_health (
    destination_id, page_id, page_name, status, granted_scopes_json, missing_scopes_json,
    reason, guidance, credential_type, app_id, expires_at, data_access_expires_at,
    credential_source, checked_at, quarantined_at, quarantine_reason, updated_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(destination_id) DO UPDATE SET
    page_id = excluded.page_id,
    page_name = excluded.page_name,
    status = excluded.status,
    granted_scopes_json = excluded.granted_scopes_json,
    missing_scopes_json = excluded.missing_scopes_json,
    reason = excluded.reason,
    guidance = excluded.guidance,
    credential_type = excluded.credential_type,
    app_id = excluded.app_id,
    expires_at = excluded.expires_at,
    data_access_expires_at = excluded.data_access_expires_at,
    credential_source = excluded.credential_source,
    checked_at = excluded.checked_at,
    quarantined_at = excluded.quarantined_at,
    quarantine_reason = excluded.quarantine_reason,
    updated_at = excluded.updated_at
"""

GUIDANCE: dict[str, str] = {
    STATUS_OK: "No action needed: all required Page permissions are granted.",
    STATUS_MISSING_SCOPES: (
        "Owner must re-authorize the Meta app with pages_show_list, pages_read_engagement and "
        "pages_manage_posts for this Page (Facebook Login for Business / Graph API Explorer), "
        "generate a fresh Page token, update this destination, rescan, then re-enable the Page."
    ),
    STATUS_INVALID: (
        "Token is invalid/expired/revoked. Re-authenticate, fetch a fresh Page token via "
        "/me/accounts (or Settings > Connect All My Facebook Pages), update this destination, "
        "rescan, then re-enable the Page."
    ),
    STATUS_WRONG_PAGE: (
        "Token belongs to a different Facebook Page. Use the Page token generated for this "
        "destination's external_id, or correct the destination Page ID, then rescan."
    ),
    STATUS_ERROR: "Could not verify with Graph API. Retry the scan; nothing was changed.",
}

# ---------------------------------------------------------------------------
# Sanitisation helpers (never let tokens reach logs, results or persisted rows)
# ---------------------------------------------------------------------------

_FORBIDDEN_KEY_PARTS = ("token", "secret", "authorization", "password")
_JSON_SECRET_RE = re.compile(
    r'(?i)("?(?:access_token|input_token|client_secret|app_secret|fb_exchange_token|refresh_token)"?'
    r'\s*[:=]\s*")([^"]+)(")'
)
_QUERY_SECRET_RE = re.compile(
    r"(?i)\b(access_token|input_token|client_secret|app_secret|fb_exchange_token|refresh_token|token)"
    r"=([^&\s\"'},]+)"
)
_BEARER_RE = re.compile(r"(?i)\b(Bearer|OAuth)\s+[A-Za-z0-9._~+/=-]{8,}")
_META_TOKEN_RE = re.compile(r"\bEAA[A-Za-z0-9_-]{8,}\b")
_LONG_SECRET_RE = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{36,}(?![A-Za-z0-9_-])")


def sanitize_message(message: Any, secrets: Iterable[str] = ()) -> str:
    """Scrub credentials and token-shaped values from a free-form message."""
    text = "" if message is None else str(message)
    for secret in secrets:
        if secret and len(str(secret)) >= 6:
            text = text.replace(str(secret), "[REDACTED]")
    text = _JSON_SECRET_RE.sub(r"\1[REDACTED]\3", text)
    text = _QUERY_SECRET_RE.sub(r"\1=[REDACTED]", text)
    text = _BEARER_RE.sub(r"\1 [REDACTED]", text)
    text = _META_TOKEN_RE.sub("[REDACTED]", text)
    text = _LONG_SECRET_RE.sub("[REDACTED]", text)
    return text.strip()


def sanitize_result(value: Any) -> Any:
    """Recursively drop secret-looking keys and scrub string values.

    Used as defence in depth for CLI/API payloads. Health rows never store raw
    tokens in the first place; this catches accidental future additions.
    """
    if isinstance(value, Mapping):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            lowered = key_str.lower()
            if any(part in lowered for part in _FORBIDDEN_KEY_PARTS):
                continue
            cleaned[key_str] = sanitize_result(item)
        return cleaned
    if isinstance(value, (list, tuple, set)):
        return [sanitize_result(item) for item in value]
    if isinstance(value, str):
        return sanitize_message(value)
    return value


# ---------------------------------------------------------------------------
# Settings / env resolution
# ---------------------------------------------------------------------------


def _read_dotenv_value(key: str) -> str:
    """Read one key from .env without importing/caching the whole Settings model."""
    try:
        from dotenv import dotenv_values

        env_path = Path(settings.root_dir) / ".env"
        if not env_path.is_file():
            return ""
        raw = dotenv_values(env_path).get(key)
        return str(raw).strip() if raw else ""
    except Exception:
        return ""


def get_env_config(key: str) -> str:
    """Resolve a credential-related env value (process env wins over .env)."""
    val = os.environ.get(key, "").strip()
    if val:
        return val
    return _read_dotenv_value(key)


def resolve_graph_version(version: str | None = None) -> str:
    default = getattr(settings, "meta_graph_version", DEFAULT_GRAPH_VERSION) or DEFAULT_GRAPH_VERSION
    return str(version or get_runtime_setting("META_GRAPH_VERSION", default) or DEFAULT_GRAPH_VERSION).strip()


def _resolve_app_credentials(app_id: str | None = None, app_secret: str | None = None) -> tuple[str, str]:
    resolved_id = str(app_id or get_env_config("META_APP_ID")).strip()
    resolved_secret = str(app_secret or get_env_config("META_APP_SECRET")).strip()
    return resolved_id, resolved_secret


def build_oauth_reconnect_url(
    *,
    redirect_uri: str = "",
    state: str = "",
    app_id: str = "",
    version: str | None = None,
    scopes: Sequence[str] = REQUIRED_SCOPES,
    config_id: str = "",
    include_rerequest: bool = True,
) -> str:
    """Build a Facebook OAuth re-consent URL using META_APP_ID (or explicit app_id).

    This only *starts* the consent dialog; it cannot grant permissions by itself.
    For Facebook Login for Business pass ``config_id`` (the login configuration
    that bundles pages_show_list, pages_read_engagement, pages_manage_posts);
    ``scope`` is omitted when a config_id is supplied. The redirect URI must be
    registered in the Meta app before this URL can be used.
    """
    resolved_app_id = str(app_id or get_env_config("META_APP_ID")).strip()
    if not resolved_app_id:
        raise ValueError(
            "META_APP_ID is not configured. Add META_APP_ID=<Meta App ID> to .env (the App ID is "
            "not a secret; never commit the App Secret or any access token), or pass app_id explicitly."
        )
    resolved_redirect = str(redirect_uri or get_env_config(DEFAULT_OAUTH_REDIRECT_ENV)).strip()
    if not resolved_redirect:
        raise ValueError(
            "redirect_uri is required to build the OAuth URL (or set META_OAUTH_REDIRECT_URI). "
            "The callback URL must be allow-listed in the Meta app's Facebook Login settings."
        )
    params: dict[str, str] = {
        "client_id": resolved_app_id,
        "redirect_uri": resolved_redirect,
        "response_type": "code",
    }
    if state:
        params["state"] = state
    if include_rerequest:
        params["auth_type"] = "rerequest"
    if config_id:
        params["config_id"] = str(config_id)
    else:
        params["scope"] = ",".join(str(scope) for scope in scopes)
    query = urlencode(params)
    return f"https://www.facebook.com/{resolve_graph_version(version)}/dialog/oauth?{query}"


# ---------------------------------------------------------------------------
# Graph /debug_token client (read-only)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DebugTokenResponse:
    """Parsed /debug_token response. Never contains the raw access token."""

    http_status: int
    data: dict[str, Any]
    error_code: int | None = None
    error_message: str = ""


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _dedupe(values: Iterable[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _parse_debug_response(response: Any, secrets: Iterable[str] = ()) -> DebugTokenResponse:
    status = _as_int(getattr(response, "status_code", 0))
    try:
        body = response.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        snippet = sanitize_message(str(getattr(response, "text", ""))[:240], secrets)
        return DebugTokenResponse(
            http_status=status,
            data={},
            error_message="Unexpected non-JSON response from Graph /debug_token"
            + (f": {snippet}" if snippet else "."),
        )
    error = body.get("error")
    if isinstance(error, dict):
        return DebugTokenResponse(
            http_status=status,
            data={},
            error_code=_as_optional_int(error.get("code")),
            error_message=sanitize_message(error.get("message") or "Graph API error", secrets),
        )
    data = body.get("data")
    if isinstance(data, dict):
        inner = data.get("error")
        if isinstance(inner, dict):
            return DebugTokenResponse(
                http_status=status,
                data=data,
                error_code=_as_optional_int(inner.get("code")),
                error_message=sanitize_message(inner.get("message") or "Token is not valid", secrets),
            )
        return DebugTokenResponse(http_status=status, data=data)
    return DebugTokenResponse(
        http_status=status,
        data={},
        error_message="Graph /debug_token returned no data field.",
    )


def _is_auth_error(response: DebugTokenResponse) -> bool:
    if response.error_code in {102, 104, 190, 463, 467}:
        return True
    message = response.error_message.lower()
    return ("access token" in message or "oauth" in message) and any(
        word in message for word in ("invalid", "expired", "revoked", "parse", "session", "error validating")
    )


class FacebookDebugTokenClient:
    """Minimal read-only httpx client for Graph ``/debug_token``.

    The client never logs its request URL or raw payload because both contain
    access tokens. Do not enable the ``httpx`` logger at INFO/DEBUG while scanning.
    """

    def __init__(
        self,
        *,
        access_token: str = "",
        version: str | None = None,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._access_token = str(access_token or "").strip()
        self.version = resolve_graph_version(version)
        self.timeout = float(timeout)
        self._transport = transport

    def debug_token(self, input_token: str, access_token: str | None = None) -> DebugTokenResponse:
        """GET /debug_token. ``access_token`` defaults to the client's debugger token."""
        debugger = str(access_token if access_token is not None else self._access_token).strip()
        debugger = debugger or input_token
        url = f"https://graph.facebook.com/{self.version}/debug_token"
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                response = client.get(
                    url,
                    params={"input_token": input_token, "access_token": debugger},
                )
        except httpx.HTTPError as exc:
            detail = sanitize_message(f"{type(exc).__name__}: {exc}", (input_token, debugger))
            return DebugTokenResponse(
                http_status=0, data={}, error_message=f"Graph request failed: {detail}"
            )
        return _parse_debug_response(response, (input_token, debugger))


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def _evaluation(
    status: str,
    *,
    reason: str,
    missing_scopes: Iterable[str] = (),
    granted_scopes: Iterable[str] = (),
    credential_type: str = "",
    credential_page_id: str = "",
    app_id: str = "",
    expires_at: int = 0,
    data_access_expires_at: int = 0,
    required_scopes: Sequence[str] = REQUIRED_SCOPES,
) -> dict[str, Any]:
    return {
        "status": status,
        "ok": status == STATUS_OK,
        "healthy": status == STATUS_OK,
        "missing_scopes": list(missing_scopes),
        "granted_scopes": list(granted_scopes),
        "required_scopes": list(required_scopes),
        "reason": sanitize_message(reason),
        "guidance": GUIDANCE.get(status, GUIDANCE[STATUS_ERROR]),
        "credential_type": credential_type,
        "credential_page_id": credential_page_id,
        "app_id": app_id,
        "expires_at": _as_int(expires_at),
        "data_access_expires_at": _as_int(data_access_expires_at),
    }


def classify_token_debug(
    data: Mapping[str, Any] | None,
    *,
    expected_page_id: str = "",
    required_scopes: Sequence[str] = REQUIRED_SCOPES,
) -> dict[str, Any]:
    """Classify a parsed /debug_token ``data`` object into ok/missing_scopes/invalid/wrong_page."""
    required = _dedupe(required_scopes)
    payload: Mapping[str, Any] = data or {}
    granted = _dedupe(str(scope) for scope in (payload.get("scopes") or []))
    granular = [g for g in (payload.get("granular_scopes") or []) if isinstance(g, Mapping)]
    for item in granular:
        scope = str(item.get("scope") or "").strip()
        if scope and scope not in granted:
            granted.append(scope)
    credential_type = str(payload.get("type") or "").strip().upper()
    profile_id = str(payload.get("profile_id") or "").strip()
    expected = str(expected_page_id or "").strip()
    target_ids: list[str] = []
    for item in granular:
        targets = item.get("target_ids") or item.get("targets") or []
        if isinstance(targets, str):
            targets = [targets]
        for target in targets:
            target_str = str(target).strip()
            if target_str and target_str not in target_ids:
                target_ids.append(target_str)
    common = {
        "granted_scopes": granted,
        "credential_type": credential_type,
        "credential_page_id": profile_id or (target_ids[0] if len(target_ids) == 1 else ""),
        "app_id": str(payload.get("app_id") or ""),
        "expires_at": _as_int(payload.get("expires_at")),
        "data_access_expires_at": _as_int(payload.get("data_access_expires_at")),
        "required_scopes": required,
    }
    inline_error = payload.get("error")
    if payload.get("is_valid") is False or (inline_error and not isinstance(inline_error, Mapping)):
        detail = ""
        if isinstance(inline_error, Mapping):
            detail = str(inline_error.get("message") or "").strip()
        reason = "Token is invalid, expired, or revoked."
        if detail:
            reason += f" Graph API: {detail}"
        reason += " Regenerate a Page access token via /me/accounts and update this destination."
        return _evaluation(STATUS_INVALID, reason=reason, **common)

    # Page identity: a PAGE token reports the Page in profile_id; granular_scopes
    # target_ids (when present) list Pages a permission applies to.
    identity_ids: list[str] = []
    if credential_type == "PAGE" and profile_id:
        identity_ids.append(profile_id)
    identity_ids = _dedupe([*identity_ids, *target_ids])
    if expected and identity_ids and expected not in identity_ids:
        actual = profile_id if profile_id and profile_id != expected else (", ".join(target_ids[:3]) or "unknown")
        reason = (
            f"Token is valid for a different Facebook Page ({actual}); destination expects Page "
            f"{expected}. Use the Page token generated for this Page or correct the destination Page ID."
        )
        return _evaluation(STATUS_WRONG_PAGE, reason=reason, **common)

    missing: list[str] = [scope for scope in required if scope not in set(granted)]
    # Granular permissions can be limited to specific Pages even when listed in scopes.
    for item in granular:
        scope = str(item.get("scope") or "").strip()
        if scope not in required or scope in missing:
            continue
        targets = item.get("target_ids") or item.get("targets") or []
        if isinstance(targets, str):
            targets = [targets]
        target_set = {str(target).strip() for target in targets if str(target).strip()}
        if target_set and expected and expected not in target_set:
            missing.append(scope)
    missing = [scope for scope in required if scope in set(missing)]
    if missing:
        reason = (
            "Token is valid but missing required Page permissions: "
            f"{', '.join(missing)}. Re-authorize with Facebook Login for Business or Graph API "
            "Explorer (pages_show_list, pages_read_engagement, pages_manage_posts), then regenerate "
            "the Page access token. Re-consent cannot be granted by this tool."
        )
        return _evaluation(STATUS_MISSING_SCOPES, reason=reason, missing_scopes=missing, **common)

    return _evaluation(
        STATUS_OK,
        reason="All required Page permissions are granted for this Page.",
        **common,
    )


def evaluate_debug_response(
    response: DebugTokenResponse,
    *,
    expected_page_id: str = "",
    required_scopes: Sequence[str] = REQUIRED_SCOPES,
) -> dict[str, Any]:
    """Turn a DebugTokenResponse into a classification dict."""
    if response.data:
        return classify_token_debug(
            response.data, expected_page_id=expected_page_id, required_scopes=required_scopes
        )
    if _is_auth_error(response):
        detail = response.error_message or "Graph API rejected the access token"
        reason = (
            f"Token is invalid, expired, or revoked: {detail}. Regenerate a Page access token via "
            "/me/accounts and update this destination."
        )
        return _evaluation(
            STATUS_INVALID,
            reason=reason,
            required_scopes=list(required_scopes),
        )
    detail = response.error_message or f"HTTP {response.http_status}"
    return _evaluation(
        STATUS_ERROR,
        reason=f"Could not verify token via Graph API ({detail}). Nothing was changed; retry the scan.",
        required_scopes=list(required_scopes),
    )


# ---------------------------------------------------------------------------
# Health table persistence (lazy, through sqlite_store.write_conn)
# ---------------------------------------------------------------------------


def _ensure_health_table(conn: Any) -> None:
    conn.execute(HEALTH_TABLE_SQL)


def ensure_health_table() -> None:
    """Create the health table lazily. Safe to call repeatedly."""
    with sqlite_store.write_conn() as conn:
        _ensure_health_table(conn)


def _health_row_from_scan(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "destination_id": _as_int(result.get("destination_id")),
        "page_id": str(result.get("page_id") or ""),
        "page_name": str(result.get("destination_name") or ""),
        "status": str(result.get("status") or STATUS_UNKNOWN),
        "granted_scopes": list(result.get("granted_scopes") or []),
        "missing_scopes": list(result.get("missing_scopes") or []),
        "reason": str(result.get("reason") or ""),
        "guidance": str(result.get("guidance") or ""),
        "credential_type": str(result.get("credential_type") or ""),
        "app_id": str(result.get("app_id") or ""),
        "expires_at": _as_int(result.get("expires_at")),
        "data_access_expires_at": _as_int(result.get("data_access_expires_at")),
        "credential_source": str(result.get("credential_source") or ""),
        "checked_at": str(result.get("checked_at") or ""),
    }


def _persist_scan_results(results: Sequence[Mapping[str, Any]]) -> None:
    """Upsert health verdicts. Error/unknown results are deliberately not persisted."""
    persistable = [
        _health_row_from_scan(item)
        for item in results
        if str(item.get("status") or "") in {STATUS_OK, *QUARANTINE_STATUSES}
    ]
    now = utcnow_iso()
    with sqlite_store.write_conn() as conn:
        _ensure_health_table(conn)
        for row in persistable:
            existing = conn.execute(
                "SELECT quarantined_at, quarantine_reason FROM facebook_page_health WHERE destination_id = ?",
                (row["destination_id"],),
            ).fetchone()
            quarantined_at = str(existing["quarantined_at"]) if existing else ""
            quarantine_reason = str(existing["quarantine_reason"]) if existing else ""
            conn.execute(
                _UPSERT_HEALTH_SQL,
                (
                    row["destination_id"],
                    row["page_id"],
                    row["page_name"],
                    row["status"],
                    json.dumps(row["granted_scopes"], ensure_ascii=False),
                    json.dumps(row["missing_scopes"], ensure_ascii=False),
                    row["reason"],
                    row["guidance"],
                    row["credential_type"],
                    row["app_id"],
                    row["expires_at"],
                    row["data_access_expires_at"],
                    row["credential_source"],
                    row["checked_at"],
                    quarantined_at,
                    quarantine_reason,
                    now,
                ),
            )


def _json_list(raw: Any) -> list[str]:
    if isinstance(raw, (list, tuple)):
        return [str(item) for item in raw]
    try:
        parsed = json.loads(str(raw or "[]"))
    except (TypeError, ValueError):
        return []
    if isinstance(parsed, list):
        return [str(item) for item in parsed]
    return []


def _health_dict_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    status = str(row.get("status") or STATUS_UNKNOWN)
    return {
        "destination_id": _as_int(row.get("destination_id")),
        "destination_name": str(row.get("destination_name") or row.get("page_name") or ""),
        "page_id": str(row.get("page_id") or row.get("external_id") or ""),
        "enabled": bool(row.get("enabled", 0)),
        "status": status,
        "ok": status == STATUS_OK,
        "healthy": status == STATUS_OK,
        "missing_scopes": _json_list(row.get("missing_scopes_json")),
        "granted_scopes": _json_list(row.get("granted_scopes_json")),
        "reason": str(row.get("reason") or ""),
        "guidance": str(row.get("guidance") or GUIDANCE.get(status, "")),
        "credential_type": str(row.get("credential_type") or ""),
        "app_id": str(row.get("app_id") or ""),
        "expires_at": _as_int(row.get("expires_at")),
        "data_access_expires_at": _as_int(row.get("data_access_expires_at")),
        "credential_source": str(row.get("credential_source") or ""),
        "checked_at": str(row.get("checked_at") or ""),
        "quarantined": bool(str(row.get("quarantined_at") or "")),
        "quarantined_at": str(row.get("quarantined_at") or ""),
        "quarantine_reason": str(row.get("quarantine_reason") or ""),
        "updated_at": str(row.get("updated_at") or ""),
    }


def list_destination_health() -> list[dict[str, Any]]:
    """Return persisted health for every scanned Facebook Page destination."""
    ensure_health_table()
    rows = sqlite_store.query_all(
        """
        SELECT h.*, d.name AS destination_name, d.external_id AS external_id, d.enabled AS enabled
        FROM facebook_page_health h
        LEFT JOIN destinations d ON d.id = h.destination_id
        ORDER BY h.destination_id ASC
        """
    )
    return [_health_dict_from_row(row) for row in rows]


def get_destination_health(destination_id: int) -> dict[str, Any] | None:
    for row in list_destination_health():
        if int(row["destination_id"]) == int(destination_id):
            return row
    return None


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------


def _base_debug_tokens(
    *,
    debug_access_token: str | None = None,
    app_id: str | None = None,
    app_secret: str | None = None,
    runtime_token: str = "",
) -> tuple[list[str], str]:
    """Return debugger-token candidates (most preferred first) and the app secret to redact."""
    explicit = str(debug_access_token or "").strip()
    env_debug = get_env_config("META_DEBUG_TOKEN_ACCESS_TOKEN").strip()
    resolved_app_id, resolved_app_secret = _resolve_app_credentials(app_id, app_secret)
    app_access_token = (
        f"{resolved_app_id}|{resolved_app_secret}"
        if resolved_app_id and resolved_app_secret
        else ""
    )
    if explicit:
        return [explicit], resolved_app_secret
    candidates = _dedupe([env_debug, app_access_token, runtime_token])
    return candidates, resolved_app_secret


def _call_debug_token(
    client: FacebookDebugTokenClient,
    input_token: str,
    debugger_tokens: Sequence[str],
) -> DebugTokenResponse:
    """Call /debug_token, retrying with the next debugger token on auth failures."""
    last: DebugTokenResponse | None = None
    for index, debugger in enumerate(debugger_tokens):
        response = client.debug_token(input_token, access_token=debugger)
        last = response
        if _is_auth_error(response) and index < len(debugger_tokens) - 1:
            continue
        return response
    return last or DebugTokenResponse(
        http_status=0, data={}, error_message="No debugger token available."
    )


def scan_facebook_pages(
    *,
    destination_ids: Iterable[int] | None = None,
    debug_access_token: str | None = None,
    app_id: str | None = None,
    app_secret: str | None = None,
    persist: bool = True,
    include_disabled: bool = True,
    timeout: float = 15.0,
    transport: httpx.BaseTransport | None = None,
    client: FacebookDebugTokenClient | None = None,
    version: str | None = None,
    required_scopes: Sequence[str] = REQUIRED_SCOPES,
    secrets: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Diagnose every (or selected) facebook_page destination via Graph /debug_token.

    Uses the same effective credentials as ``agent.publisher._publish_facebook_live``:
    a destination with an empty ``external_id``/``access_token`` falls back to the
    runtime ``META_PAGE_ID`` / ``META_PAGE_ACCESS_TOKEN`` settings. Tokens are only
    sent to the read-only Graph diagnose endpoint; they are never logged or returned.

    Definitive verdicts (ok/missing_scopes/invalid/wrong_page) are persisted to
    ``facebook_page_health``. Transient ``error`` verdicts are returned but not
    persisted, so they cannot erase a known verdict.
    """
    wanted_ids = _dedupe(str(int(item)) for item in destination_ids) if destination_ids is not None else []
    if destination_ids is not None and not wanted_ids:
        return []
    if wanted_ids:
        placeholders = ",".join("?" for _ in wanted_ids)
        rows = sqlite_store.query_all(
            f"SELECT * FROM destinations WHERE dest_type = 'facebook_page' AND id IN ({placeholders}) ORDER BY id ASC",
            tuple(int(item) for item in wanted_ids),
        )
    else:
        rows = sqlite_store.query_all(
            "SELECT * FROM destinations WHERE dest_type = 'facebook_page' ORDER BY id ASC"
        )
    if not include_disabled:
        rows = [row for row in rows if int(row.get("enabled") or 0) == 1]
    if not rows:
        return []

    runtime_page_id = str(get_runtime_setting("META_PAGE_ID", getattr(settings, "meta_page_id", "")) or "").strip()
    runtime_token = str(
        get_runtime_setting("META_PAGE_ACCESS_TOKEN", getattr(settings, "meta_page_access_token", "")) or ""
    ).strip()
    base_debuggers, resolved_app_secret = _base_debug_tokens(
        debug_access_token=debug_access_token,
        app_id=app_id,
        app_secret=app_secret,
        runtime_token=runtime_token,
    )
    secret_pool = _dedupe([*secrets, runtime_token, resolved_app_secret])
    active_client = client or FacebookDebugTokenClient(
        version=version, timeout=timeout, transport=transport
    )
    existing_health = {int(item["destination_id"]): item for item in list_destination_health()}
    checked_at = utcnow_iso()
    results: list[dict[str, Any]] = []

    for row in rows:
        destination_id = int(row["id"])
        name = str(row.get("name") or f"Page #{destination_id}")
        row_token = str(decrypt_token(row.get("access_token") or "")).strip()
        row_page_id = str(row.get("external_id") or "").strip()
        effective_token = row_token or runtime_token
        effective_page_id = row_page_id or runtime_page_id
        credential_source = "destination" if row_token else ("settings" if effective_token else "missing")
        previous = existing_health.get(destination_id) or {}
        base: dict[str, Any] = {
            "destination_id": destination_id,
            "destination_name": name,
            "page_id": effective_page_id,
            "enabled": bool(row.get("enabled") and int(row.get("enabled") or 0) == 1),
            "credential_source": credential_source,
            "checked_at": checked_at,
        }
        if not effective_token or not effective_page_id:
            missing_bits = []
            if not effective_page_id:
                missing_bits.append("Page ID (external_id / META_PAGE_ID)")
            if not effective_token:
                missing_bits.append("Page access token")
            evaluation = _evaluation(
                STATUS_INVALID,
                reason=f"Destination has no usable Facebook credentials: missing {', '.join(missing_bits)}. Connect the Page again or set the destination token.",
                required_scopes=list(required_scopes),
            )
        else:
            local_secrets = _dedupe([*secret_pool, effective_token])
            debugger_tokens = _dedupe([*base_debuggers, effective_token])
            try:
                response = _call_debug_token(active_client, effective_token, debugger_tokens)
                evaluation = evaluate_debug_response(
                    response,
                    expected_page_id=effective_page_id,
                    required_scopes=required_scopes,
                )
            except Exception as exc:
                evaluation = _evaluation(
                    STATUS_ERROR,
                    reason=sanitize_message(
                        f"Unexpected error while checking token: {type(exc).__name__}: {exc}. Nothing was changed; retry the scan.",
                        local_secrets,
                    ),
                    required_scopes=list(required_scopes),
                )
            evaluation["reason"] = sanitize_message(evaluation.get("reason", ""), local_secrets)
        result: dict[str, Any] = {
            **base,
            **evaluation,
            "quarantined": bool(previous.get("quarantined_at")),
            "quarantined_at": str(previous.get("quarantined_at") or ""),
            "quarantine_reason": str(previous.get("quarantine_reason") or ""),
        }
        results.append(sanitize_result(result))

    if persist:
        _persist_scan_results(results)
    summary = summarize_results(results)
    logger.info(
        "Facebook Page permission scan: total=%s ok=%s missing_scopes=%s invalid=%s wrong_page=%s error=%s",
        summary["total"],
        summary[STATUS_OK],
        summary[STATUS_MISSING_SCOPES],
        summary[STATUS_INVALID],
        summary[STATUS_WRONG_PAGE],
        summary[STATUS_ERROR],
    )
    return results


def summarize_results(results: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    summary: dict[str, int] = {
        "total": len(results),
        STATUS_OK: 0,
        STATUS_MISSING_SCOPES: 0,
        STATUS_INVALID: 0,
        STATUS_WRONG_PAGE: 0,
        STATUS_ERROR: 0,
    }
    for item in results:
        status = str(item.get("status") or STATUS_UNKNOWN)
        summary[status] = summary.get(status, 0) + 1
    return summary


# ---------------------------------------------------------------------------
# Quarantine / re-enable (destination rows change only on explicit apply=True)
# ---------------------------------------------------------------------------


def _quarantine_reason_for(status: str, missing_scopes: Sequence[str], reason: str = "") -> str:
    if status == STATUS_MISSING_SCOPES:
        detail = ", ".join(missing_scopes) if missing_scopes else "required Page permissions"
        text = f"Facebook Page permission check: missing scopes: {detail}"
    elif status == STATUS_INVALID:
        text = "Facebook Page permission check: access token invalid or expired"
    elif status == STATUS_WRONG_PAGE:
        text = "Facebook Page permission check: token belongs to a different Page"
    else:
        text = f"Facebook Page permission check: {status}"
    extra = sanitize_message(reason)
    if extra:
        text = f"{text}. {extra[:240]}"
    return text


def _candidate_health(
    results: Sequence[Mapping[str, Any]] | None,
    destination_ids: Iterable[int] | None,
) -> dict[int, dict[str, Any]]:
    wanted: set[int] | None = None
    if destination_ids is not None:
        wanted = {int(item) for item in destination_ids}
    by_id: dict[int, dict[str, Any]] = {}
    if results is not None:
        for item in results:
            status = str(item.get("status") or "")
            if status not in QUARANTINE_STATUSES:
                continue
            destination_id = _as_int(item.get("destination_id"))
            if wanted is not None and destination_id not in wanted:
                continue
            by_id[destination_id] = {
                "destination_id": destination_id,
                "page_id": str(item.get("page_id") or ""),
                "page_name": str(item.get("destination_name") or ""),
                "status": status,
                "granted_scopes": list(item.get("granted_scopes") or []),
                "missing_scopes": list(item.get("missing_scopes") or []),
                "reason": str(item.get("reason") or ""),
                "guidance": str(item.get("guidance") or ""),
                "credential_type": str(item.get("credential_type") or ""),
                "app_id": str(item.get("app_id") or ""),
                "expires_at": _as_int(item.get("expires_at")),
                "data_access_expires_at": _as_int(item.get("data_access_expires_at")),
                "credential_source": str(item.get("credential_source") or ""),
                "checked_at": str(item.get("checked_at") or ""),
            }
    else:
        for row in list_destination_health():
            if row["status"] not in QUARANTINE_STATUSES:
                continue
            destination_id = int(row["destination_id"])
            if wanted is not None and destination_id not in wanted:
                continue
            by_id[destination_id] = _health_row_from_scan(row)
    return by_id


def quarantine_unhealthy_destinations(
    *,
    apply: bool = False,
    results: Sequence[Mapping[str, Any]] | None = None,
    destination_ids: Iterable[int] | None = None,
) -> dict[str, Any]:
    """Disable enabled Facebook Page destinations whose health requires re-consent.

    ``apply`` defaults to False and only the literal ``apply=True`` mutates
    destination rows. In dry-run mode nothing in ``destinations`` changes.
    Only statuses in :data:`QUARANTINE_STATUSES` (missing_scopes/invalid/wrong_page)
    are candidates; transient ``error`` verdicts never quarantine a Page.
    """
    candidates_health = _candidate_health(results, destination_ids)
    now = utcnow_iso()
    applied = apply is True
    rows: list[dict[str, Any]] = []
    if candidates_health:
        ids = sorted(candidates_health)
        placeholders = ",".join("?" for _ in ids)
        rows = sqlite_store.query_all(
            f"SELECT id, name, dest_type, enabled FROM destinations WHERE dest_type = 'facebook_page' AND id IN ({placeholders}) ORDER BY id ASC",
            tuple(ids),
        )
    candidates: list[dict[str, Any]] = []
    for row in rows:
        destination_id = int(row["id"])
        health = candidates_health[destination_id]
        candidate = {
            "destination_id": destination_id,
            "name": str(row.get("name") or health.get("page_name") or ""),
            "page_id": str(health.get("page_id") or ""),
            "enabled": int(row.get("enabled") or 0) == 1,
            "status": health["status"],
            "missing_scopes": list(health.get("missing_scopes") or []),
            "quarantine_reason": _quarantine_reason_for(
                health["status"], list(health.get("missing_scopes") or []), health.get("reason", "")
            ),
        }
        candidates.append(candidate)

    would_disable = [c["destination_id"] for c in candidates if c["enabled"]]
    already_disabled = [c["destination_id"] for c in candidates if not c["enabled"]]
    disabled: list[int] = []
    if applied and candidates:
        to_disable = {c["destination_id"] for c in candidates if c["enabled"]}
        with sqlite_store.write_conn() as conn:
            _ensure_health_table(conn)
            for candidate in candidates:
                destination_id = int(candidate["destination_id"])
                if destination_id in to_disable:
                    cur = conn.execute(
                        "UPDATE destinations SET enabled = 0 WHERE id = ? AND dest_type = 'facebook_page' AND enabled = 1",
                        (destination_id,),
                    )
                    if cur.rowcount:
                        disabled.append(destination_id)
                existing = conn.execute(
                    "SELECT quarantined_at FROM facebook_page_health WHERE destination_id = ?",
                    (destination_id,),
                ).fetchone()
                quarantined_at = (
                    str(existing["quarantined_at"])
                    if existing and existing["quarantined_at"]
                    else now
                )
                health = candidates_health[destination_id]
                conn.execute(
                    _UPSERT_HEALTH_SQL,
                    (
                        destination_id,
                        str(health.get("page_id") or ""),
                        str(candidate["name"]),
                        str(health["status"]),
                        json.dumps(list(health.get("granted_scopes") or []), ensure_ascii=False),
                        json.dumps(list(health.get("missing_scopes") or []), ensure_ascii=False),
                        str(health.get("reason") or ""),
                        str(health.get("guidance") or GUIDANCE.get(health["status"], "")),
                        str(health.get("credential_type") or ""),
                        str(health.get("app_id") or ""),
                        _as_int(health.get("expires_at")),
                        _as_int(health.get("data_access_expires_at")),
                        str(health.get("credential_source") or ""),
                        str(health.get("checked_at") or ""),
                        quarantined_at,
                        str(candidate["quarantine_reason"]),
                        now,
                    ),
                )

    report = {
        "applied": applied,
        "dry_run": not applied,
        "generated_at": now,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "would_disable": would_disable,
        "disabled": disabled if applied else [],
        "already_disabled": already_disabled,
    }
    logger.info(
        "Facebook Page quarantine: applied=%s candidates=%s would_disable=%s disabled=%s",
        applied,
        len(candidates),
        would_disable,
        report["disabled"],
    )
    return sanitize_result(report)


def reenable_healthy_pages(
    *,
    apply: bool = False,
    destination_ids: Iterable[int] | None = None,
) -> dict[str, Any]:
    """Re-enable Pages that this module quarantined and whose latest scan is ok.

    Only destinations with a persisted ``quarantined_at`` marker, ``enabled = 0``
    and a latest health status of ``ok`` are candidates, so manually disabled
    Pages are never re-enabled. Requires ``apply=True`` to change rows.
    """
    wanted: set[int] | None = None
    if destination_ids is not None:
        wanted = {int(item) for item in destination_ids}
    health_by_id = {int(item["destination_id"]): item for item in list_destination_health()}
    rows = sqlite_store.query_all(
        "SELECT id, name, enabled FROM destinations WHERE dest_type = 'facebook_page' ORDER BY id ASC"
    )
    candidates: list[dict[str, Any]] = []
    already_enabled: list[int] = []
    for row in rows:
        destination_id = int(row["id"])
        if wanted is not None and destination_id not in wanted:
            continue
        health = health_by_id.get(destination_id)
        if not health or health["status"] != STATUS_OK or not health.get("quarantined_at"):
            continue
        enabled = int(row.get("enabled") or 0) == 1
        candidates.append(
            {
                "destination_id": destination_id,
                "name": str(row.get("name") or ""),
                "status": health["status"],
                "enabled": enabled,
            }
        )
        if enabled:
            already_enabled.append(destination_id)
    applied = apply is True
    enabled_ids: list[int] = []
    if applied and candidates:
        now = utcnow_iso()
        with sqlite_store.write_conn() as conn:
            _ensure_health_table(conn)
            for candidate in candidates:
                destination_id = int(candidate["destination_id"])
                if not candidate["enabled"]:
                    cur = conn.execute(
                        "UPDATE destinations SET enabled = 1 WHERE id = ? AND dest_type = 'facebook_page' AND enabled = 0",
                        (destination_id,),
                    )
                    if cur.rowcount:
                        enabled_ids.append(destination_id)
                        candidate["enabled"] = True
                conn.execute(
                    "UPDATE facebook_page_health SET quarantined_at = '', quarantine_reason = '', updated_at = ? WHERE destination_id = ?",
                    (now, destination_id),
                )
    report = {
        "applied": applied,
        "dry_run": not applied,
        "generated_at": utcnow_iso(),
        "candidate_count": len(candidates),
        "candidates": candidates,
        "would_enable": [c["destination_id"] for c in candidates if not c["enabled"]],
        "enabled": enabled_ids,
        "already_enabled": already_enabled,
    }
    logger.info(
        "Facebook Page re-enable: applied=%s candidates=%s enabled=%s",
        applied,
        len(candidates),
        enabled_ids,
    )
    return sanitize_result(report)


# ---------------------------------------------------------------------------
# Publishing gate helpers (for agent/publisher.py integration; no edits here)
# ---------------------------------------------------------------------------


def unhealthy_destination_ids(destination_ids: Iterable[int] | None = None) -> set[int]:
    """Return Facebook Page ids whose persisted verdict requires re-consent."""
    ensure_health_table()
    rows = sqlite_store.query_all(
        "SELECT destination_id, status FROM facebook_page_health WHERE status IN (?, ?, ?)",
        tuple(sorted(QUARANTINE_STATUSES)),
    )
    unhealthy = {int(row["destination_id"]) for row in rows}
    if destination_ids is not None:
        wanted = {int(item) for item in destination_ids}
        unhealthy &= wanted
    return unhealthy


def is_destination_healthy(destination_id: int) -> bool:
    """True unless the persisted verdict for this Page is actionable-unhealthy."""
    return int(destination_id) not in unhealthy_destination_ids([int(destination_id)])


def is_destination_publishable(row: Mapping[str, Any] | None) -> bool:
    """Health-gate one destination row (non-Facebook rows always pass)."""
    if not row or row.get("dest_type") != "facebook_page":
        return True
    try:
        destination_id = int(row.get("id"))
    except (TypeError, ValueError):
        return True
    return is_destination_healthy(destination_id)


def partition_destination_rows(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split destination rows into publishable rows and ``skipped_unhealthy`` results.

    Unscanned Pages fail open (they remain publishable) so a fresh install or a
    new Page is never blocked before the first scan. Pages whose persisted status
    is missing_scopes/invalid/wrong_page are skipped until re-consented and rescanned.
    """
    row_list = [dict(row) for row in rows]
    fb_ids = [
        int(row["id"]) for row in row_list if row.get("dest_type") == "facebook_page" and row.get("id") is not None
    ]
    unhealthy = unhealthy_destination_ids(fb_ids) if fb_ids else set()
    healthy: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    health_by_id = {int(item["destination_id"]): item for item in list_destination_health()} if unhealthy else {}
    for row in row_list:
        destination_id = int(row["id"]) if row.get("id") is not None else -1
        if row.get("dest_type") == "facebook_page" and destination_id in unhealthy:
            health = health_by_id.get(destination_id, {})
            skipped.append(
                {
                    "destination_id": destination_id,
                    "destination_name": str(row.get("name") or health.get("destination_name") or ""),
                    "platform": "facebook",
                    "status": "skipped_unhealthy",
                    "health_status": health.get("status") or STATUS_UNKNOWN,
                    "reason": (
                        f"Facebook Page skipped: {health.get('status') or 'unhealthy'}"
                        + (f" (missing: {', '.join(health.get('missing_scopes') or [])})" if health.get("missing_scopes") else "")
                        + ". Re-authorize the Page, rescan, then re-enable it."
                    ),
                }
            )
        else:
            healthy.append(row)
    return healthy, skipped


def filter_healthy_destination_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Drop Facebook Page rows whose persisted health is unhealthy; keep all others."""
    healthy, _skipped = partition_destination_rows(rows)
    return healthy


__all__ = [
    "DEFAULT_GRAPH_VERSION",
    "GUIDANCE",
    "HEALTH_TABLE",
    "PAGE_CONTENT_SCOPES",
    "QUARANTINE_STATUSES",
    "REQUIRED_SCOPES",
    "STATUS_ERROR",
    "STATUS_INVALID",
    "STATUS_MISSING_SCOPES",
    "STATUS_OK",
    "STATUS_UNKNOWN",
    "STATUS_WRONG_PAGE",
    "DebugTokenResponse",
    "FacebookDebugTokenClient",
    "build_oauth_reconnect_url",
    "classify_token_debug",
    "ensure_health_table",
    "evaluate_debug_response",
    "filter_healthy_destination_rows",
    "get_destination_health",
    "get_env_config",
    "is_destination_healthy",
    "is_destination_publishable",
    "list_destination_health",
    "partition_destination_rows",
    "quarantine_unhealthy_destinations",
    "reenable_healthy_pages",
    "resolve_graph_version",
    "sanitize_message",
    "sanitize_result",
    "scan_facebook_pages",
    "summarize_results",
    "unhealthy_destination_ids",
]
