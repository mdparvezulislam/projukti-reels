"""Operator alerting for final failed scheduled publishes (webhook + Telegram).

Design goals
------------
* **Never break the worker.** Every public function is a no-op on missing config and
  catches all exceptions; an alert problem can never turn into a publish failure.
* **No alert for transient failures.** Callers must invoke :func:`notify_publish_failure`
  only from the *final* failure branch (retry budget exhausted or permanent error),
  never from the auto-retry branch. See ``docs/ALERTS.md`` for the exact one-line call.
* **Runtime configurable.** ``ALERT_*`` values are resolved on every call in this order:
  SQLite ``settings`` override -> process environment -> project ``.env`` -> Settings
  attributes -> built-in default. Nothing is cached at import time.
* **Safe by default.** Error text and titles are sanitised (known secret values, bearer
  tokens, API keys, tokenised URLs, query secrets) and truncated before being sent or
  written to the audit table. The Telegram bot token is never logged or stored.
* **Auditable.** A lazy ``alert_log`` table (created on first enabled alert through
  ``sqlite_store.write_conn()``) records one row per channel attempt, including
  cooldown suppressions and delivery failures.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit

import httpx

from core.config import ROOT_DIR, settings
from core.db import sqlite_store

logger = logging.getLogger(__name__)

ENV_FILE_PATH = ROOT_DIR / ".env"

_ALERT_KEYS: tuple[str, ...] = (
    "ALERT_ENABLED",
    "ALERT_WEBHOOK_URL",
    "ALERT_TELEGRAM_BOT_TOKEN",
    "ALERT_TELEGRAM_CHAT_ID",
    "ALERT_COOLDOWN_MINUTES",
)

DEFAULT_COOLDOWN_MINUTES = 60.0
HTTP_TIMEOUT_SECONDS = 5.0
HTTP_CONNECT_TIMEOUT_SECONDS = 2.0
MAX_TITLE_CHARS = 200
MAX_MESSAGE_CHARS = 3500
MAX_ERROR_CHARS = 400
MAX_CONTEXT_CHARS = 600
MAX_TELEGRAM_TEXT_CHARS = 3900
ALERT_LOG_TABLE = "alert_log"

ALERT_LOG_DDL = """
CREATE TABLE IF NOT EXISTS alert_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL DEFAULT '',
    dedupe_key TEXT NOT NULL DEFAULT '',
    render_id INTEGER,
    publication_id INTEGER,
    platform TEXT NOT NULL DEFAULT '',
    destination_name TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER,
    channel TEXT NOT NULL DEFAULT '',
    destination TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    http_status INTEGER,
    error TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alert_log_cooldown
    ON alert_log(dedupe_key, channel, status, created_at);
CREATE INDEX IF NOT EXISTS idx_alert_log_created_at ON alert_log(created_at);
"""

_ALERT_LOG_COLUMNS: tuple[str, ...] = (
    "event_type",
    "dedupe_key",
    "render_id",
    "publication_id",
    "platform",
    "destination_name",
    "attempts",
    "max_attempts",
    "channel",
    "destination",
    "status",
    "http_status",
    "error",
    "title",
    "message",
    "created_at",
)

_ALERT_LOCK = threading.RLock()

# ---------------------------------------------------------------------------
# Sanitisation
# ---------------------------------------------------------------------------

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s+")
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
_TELEGRAM_BOT_RE = re.compile(r"(?i)\b(?:bot)?\d{5,}:[A-Za-z0-9_-]{8,}\b")
_KV_RE = re.compile(
    r"(?i)\b(access[_-]?token|refresh[_-]?token|id[_-]?token|token|api[_-]?key|apikey|"
    r"client[_-]?secret|client[_-]?id|secret|password|passwd|pwd|authorization|auth|"
    r"signature|sig|session[_-]?id|sessionid|chat[_-]?id|key)\b"
    r"(\s*[:=]\s*)([\"']?)([^\s\"',;&}]+)"
)
_TOKEN_VALUE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bEAA[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b"),
    re.compile(r"\b[A-Za-z0-9_+/=-]{40,}\b"),
)

_SECRET_SETTING_ATTRS: tuple[str, ...] = (
    "gemini_api_key",
    "pexels_api_key",
    "pixabay_api_key",
    "meta_page_access_token",
    "youtube_refresh_token",
    "fish_api_key",
    "cartesia_api_key",
    "elevenlabs_api_key",
    "sarvam_api_key",
)
_SECRET_ENV_HINTS: tuple[str, ...] = (
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "API_KEY",
    "APIKEY",
    "ACCESS_KEY",
    "PRIVATE_KEY",
)


def _single_line(value: Any, max_chars: int = 200) -> str:
    """Collapse control characters/whitespace and truncate a scalar for one-line display."""
    try:
        text = _CONTROL_CHARS_RE.sub(" ", str(value if value is not None else ""))
        text = _WHITESPACE_RE.sub(" ", text).strip()
    except Exception:
        return ""
    if max_chars > 0 and len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def _looks_like_secret(segment: str) -> bool:
    """Heuristic for opaque URL path segments (Slack hooks, bot tokens, signed paths)."""
    if not segment:
        return False
    if ":" in segment:
        return True
    if len(segment) >= 24:
        return True
    return (
        len(segment) >= 14
        and any(ch.isdigit() for ch in segment)
        and any(ch.isalpha() for ch in segment)
    )


def _sanitize_url(url: str) -> str:
    """Keep a URL recognisable for debugging while stripping credentials and tokens."""
    try:
        parts = urlsplit(url)
    except Exception:
        return "[REDACTED_URL]"
    host = parts.netloc
    if "@" in host:
        host = "[REDACTED]@" + host.rsplit("@", 1)[1]
    path_segments: list[str] = []
    for segment in parts.path.split("/"):
        lowered = segment.lower()
        if lowered.startswith("bot") and ":" in segment:
            path_segments.append("bot[REDACTED]")
        elif _looks_like_secret(segment):
            path_segments.append("[REDACTED]")
        else:
            path_segments.append(segment)
    path = "/".join(path_segments)
    query = ""
    if parts.query:
        try:
            pairs = parse_qsl(parts.query, keep_blank_values=True)
        except Exception:
            pairs = []
        query = "&".join(f"{name}=***" for name, _ in pairs) if pairs else "***"
    result = f"{parts.scheme}://{host}{path}"
    if query:
        result += f"?{query}"
    return result


def sanitize_text(
    value: Any,
    *,
    max_chars: int = MAX_ERROR_CHARS,
    secrets: list[str] | None = None,
) -> str:
    """Return a single-line, secret-safe, truncated version of arbitrary text.

    Never raises; used for alert titles, error excerpts, context fields and audit rows.
    """
    try:
        text = _CONTROL_CHARS_RE.sub(" ", str(value if value is not None else ""))
        text = _WHITESPACE_RE.sub(" ", text).strip()
        for secret in sorted(
            (item for item in (secrets or []) if item and len(item) >= 6),
            key=len,
            reverse=True,
        ):
            text = text.replace(secret, "[REDACTED]")
        text = _URL_RE.sub(lambda match: _sanitize_url(match.group(0)), text)
        text = _BEARER_RE.sub(lambda match: f"{match.group(1)} [REDACTED]", text)
        text = _TELEGRAM_BOT_RE.sub("[REDACTED]", text)
        for pattern in _TOKEN_VALUE_RES:
            text = pattern.sub("[REDACTED]", text)
        text = _KV_RE.sub(
            lambda match: f"{match.group(1)}{match.group(2)}{match.group(3)}[REDACTED]",
            text,
        )
        text = _WHITESPACE_RE.sub(" ", text).strip()
        if max_chars > 0 and len(text) > max_chars:
            text = text[: max_chars - 1].rstrip() + "…"
        return text
    except Exception:
        return "[unprintable error text]"


def _sanitize_message(
    value: Any,
    *,
    max_chars: int = MAX_MESSAGE_CHARS,
    secrets: list[str] | None = None,
) -> str:
    """Sanitise a multi-line alert body line by line so the layout is preserved."""
    try:
        raw = str(value if value is not None else "").replace("\r\n", "\n").replace("\r", "\n")
        lines = [sanitize_text(line, max_chars=max_chars, secrets=secrets) for line in raw.split("\n")]
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        if max_chars > 0 and len(text) > max_chars:
            text = text[: max_chars - 1].rstrip() + "…"
        return text
    except Exception:
        return "[unprintable alert message]"


def _collect_secrets(raw: dict[str, str]) -> list[str]:
    """Collect likely-secret values so they can be scrubbed by exact match as well."""
    values: set[str] = set()

    def _add(candidate: Any) -> None:
        try:
            text = str(candidate if candidate is not None else "").strip()
        except Exception:
            return
        if len(text) >= 6:
            values.add(text)

    _add(raw.get("ALERT_WEBHOOK_URL", ""))
    _add(raw.get("ALERT_TELEGRAM_BOT_TOKEN", ""))
    for attr in _SECRET_SETTING_ATTRS:
        try:
            _add(getattr(settings, attr, ""))
        except Exception:
            continue
    try:
        for key, env_value in os.environ.items():
            upper = key.upper()
            if any(hint in upper for hint in _SECRET_ENV_HINTS):
                _add(env_value)
    except Exception:
        pass
    try:
        path = Path(sqlite_store.db_path)
        if path.is_file() and path.stat().st_size > 0:
            for row in sqlite_store.query_all(
                "SELECT value FROM settings WHERE is_secret = 1 AND value <> ''"
            ):
                _add(row.get("value"))
    except Exception:
        pass
    return sorted(values, key=len, reverse=True)


# ---------------------------------------------------------------------------
# Configuration resolution (env / .env / SQLite runtime override / Settings)
# ---------------------------------------------------------------------------


def _sqlite_overrides() -> dict[str, str]:
    """Read optional live overrides from the SQLite settings table without creating a DB."""
    try:
        path = Path(sqlite_store.db_path)
        if not path.is_file() or path.stat().st_size == 0:
            return {}
        placeholders = ",".join("?" for _ in _ALERT_KEYS)
        rows = sqlite_store.query_all(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
            _ALERT_KEYS,
        )
        return {
            str(row["key"]): str(row.get("value") or "")
            for row in rows
            if row.get("key") in _ALERT_KEYS
        }
    except Exception:
        return {}


def _dotenv_overrides() -> dict[str, str]:
    """Read ALERT_* values from the project ``.env`` without mutating os.environ."""
    try:
        path = Path(ENV_FILE_PATH)
        if not path.is_file():
            return {}
        from dotenv import dotenv_values

        try:
            values = dotenv_values(path, interpolate=False)
        except TypeError:
            values = dotenv_values(path)
        return {
            key: str(value)
            for key, value in values.items()
            if key in _ALERT_KEYS and value is not None
        }
    except Exception:
        return {}


def _settings_attr(key: str) -> str:
    try:
        value = getattr(settings, key.lower(), None)
    except Exception:
        return ""
    return "" if value is None else str(value)


def _load_raw_settings() -> dict[str, str]:
    """Resolve every ALERT_* key live (first non-empty wins)."""
    sqlite_values = _sqlite_overrides()
    env_values = {key: os.environ[key] for key in _ALERT_KEYS if key in os.environ}
    need_dotenv = any(
        not sqlite_values.get(key, "").strip() and not env_values.get(key, "").strip()
        for key in _ALERT_KEYS
    )
    dotenv_values_map = _dotenv_overrides() if need_dotenv else {}
    raw: dict[str, str] = {}
    for key in _ALERT_KEYS:
        chosen = ""
        for candidate in (
            sqlite_values.get(key),
            env_values.get(key),
            dotenv_values_map.get(key),
            _settings_attr(key),
        ):
            text = str(candidate or "").strip()
            if text:
                chosen = text
                break
        raw[key] = chosen
    return raw


def _parse_cooldown(raw_value: str, warnings: list[str]) -> float:
    text = str(raw_value or "").strip()
    if not text:
        return DEFAULT_COOLDOWN_MINUTES
    try:
        minutes = float(text)
    except (TypeError, ValueError):
        warnings.append(
            f"Invalid ALERT_COOLDOWN_MINUTES (must be a number); using default {DEFAULT_COOLDOWN_MINUTES:g} min"
        )
        return DEFAULT_COOLDOWN_MINUTES
    if not math.isfinite(minutes) or minutes < 0:
        warnings.append(
            f"Invalid ALERT_COOLDOWN_MINUTES (must be >= 0); using default {DEFAULT_COOLDOWN_MINUTES:g} min"
        )
        return DEFAULT_COOLDOWN_MINUTES
    return minutes


def _mask_chat_id(chat_id: str) -> str:
    text = str(chat_id or "").strip()
    if len(text) <= 4:
        return "***"
    return "***" + text[-4:]


def _webhook_display(url: str) -> str:
    """Show only scheme/host for an audit row; webhook paths are often bearer secrets."""
    try:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}/…"
    except Exception:
        return "webhook"


def _build_config(raw: dict[str, str], warnings: list[str]) -> dict[str, Any]:
    """Build the effective channel list, cooldown, and enabled state."""
    webhook_url = raw.get("ALERT_WEBHOOK_URL", "").strip()
    token = raw.get("ALERT_TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = raw.get("ALERT_TELEGRAM_CHAT_ID", "").strip()
    kill_switch = raw.get("ALERT_ENABLED", "").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
        "disabled",
    }
    channels: list[dict[str, str]] = []
    if webhook_url:
        if webhook_url.lower().startswith(("http://", "https://")):
            channels.append(
                {
                    "channel": "webhook",
                    "url": webhook_url,
                    "destination": _webhook_display(webhook_url),
                }
            )
        else:
            warnings.append("ALERT_WEBHOOK_URL is not a valid http(s) URL; webhook skipped")
    if token and chat_id:
        channels.append(
            {
                "channel": "telegram",
                "token": token,
                "chat_id": chat_id,
                "destination": f"telegram chat {_mask_chat_id(chat_id)}",
            }
        )
    elif token or chat_id:
        warnings.append(
            "Telegram alerts need both ALERT_TELEGRAM_BOT_TOKEN and ALERT_TELEGRAM_CHAT_ID; skipped"
        )
    cooldown = _parse_cooldown(raw.get("ALERT_COOLDOWN_MINUTES", ""), warnings)
    enabled = bool(channels) and not kill_switch
    reason = ""
    if kill_switch:
        reason = "alerting disabled by ALERT_ENABLED"
    elif not channels:
        reason = "no alert destinations configured"
    return {
        "channels": channels,
        "cooldown_minutes": cooldown,
        "enabled": enabled,
        "kill_switch": kill_switch,
        "reason": reason,
    }


def is_alerting_configured() -> bool:
    """True when at least one valid destination is configured and ALERT_ENABLED is not off."""
    try:
        warnings: list[str] = []
        raw = _load_raw_settings()
        return bool(_build_config(raw, warnings)["enabled"])
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Lazy audit / cooldown storage (own schema via write_conn)
# ---------------------------------------------------------------------------


def _apply_alert_log_ddl(conn: Any) -> None:
    for statement in ALERT_LOG_DDL.split(";"):
        sql = statement.strip()
        if sql:
            conn.execute(sql)


def _ensure_alert_table() -> bool:
    """Create alert_log + its indexes lazily; return False when storage is unavailable."""
    try:
        try:
            Path(sqlite_store.db_path).parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        with sqlite_store.write_conn() as conn:
            _apply_alert_log_ddl(conn)
        return True
    except Exception as exc:
        logger.warning("Alert audit table unavailable (%s); continuing without cooldown", type(exc).__name__)
        return False


def _has_recent_sent(dedupe_key: str, channel: str, cutoff_iso: str) -> bool:
    try:
        row = sqlite_store.query_one(
            "SELECT 1 AS hit FROM alert_log WHERE dedupe_key = ? AND channel = ? "
            "AND status = 'sent' AND created_at > ? LIMIT 1",
            (dedupe_key, channel, cutoff_iso),
        )
        return row is not None
    except Exception as exc:
        logger.warning("Alert cooldown lookup failed (%s); sending anyway", type(exc).__name__)
        return False


def _record_alert(
    *,
    event_type: str,
    dedupe_key: str,
    render_id: int | None,
    publication_id: int | None,
    platform: str,
    destination_name: str,
    attempts: int,
    max_attempts: int | None,
    channel: str,
    destination: str,
    status: str,
    http_status: int | None,
    error: str,
    title: str,
    message: str,
    created_at: str,
) -> bool:
    """Insert one audit row; never raises. Returns False when the write failed."""
    values = (
        event_type,
        dedupe_key,
        render_id,
        publication_id,
        platform,
        destination_name,
        attempts,
        max_attempts,
        channel,
        destination,
        status,
        http_status,
        error,
        title,
        message,
        created_at,
    )
    placeholders = ",".join("?" for _ in _ALERT_LOG_COLUMNS)
    try:
        with sqlite_store.write_conn() as conn:
            _apply_alert_log_ddl(conn)
            conn.execute(
                f"INSERT INTO alert_log ({",".join(_ALERT_LOG_COLUMNS)}) VALUES ({placeholders})",
                values,
            )
        return True
    except Exception as exc:
        logger.warning("Could not write alert_log row (%s)", type(exc).__name__)
        return False


def recent_alerts(limit: int = 20) -> list[dict[str, Any]]:
    """Most recent alert_log rows (newest first); [] if the lazy table does not exist yet."""
    try:
        safe_limit = max(1, min(int(limit), 200))
        path = Path(sqlite_store.db_path)
        if not path.is_file() or path.stat().st_size == 0:
            return []
        return sqlite_store.query_all(
            "SELECT * FROM alert_log ORDER BY id DESC LIMIT ?", (safe_limit,)
        )
    except Exception:
        return []


# ---------------------------------------------------------------------------
# HTTP transports (httpx, short timeouts, never leak bot token)
# ---------------------------------------------------------------------------


def _http_post(url: str, payload: dict[str, Any]) -> httpx.Response:
    timeout = httpx.Timeout(HTTP_TIMEOUT_SECONDS, connect=HTTP_CONNECT_TIMEOUT_SECONDS)
    return httpx.post(url, json=payload, timeout=timeout, follow_redirects=False)


def _response_excerpt(response: Any, secrets: list[str]) -> str:
    try:
        text = response.text
    except Exception:
        return ""
    return sanitize_text(text, max_chars=240, secrets=secrets)


def _send_webhook(channel: dict[str, Any], payload: dict[str, Any], secrets: list[str]) -> tuple[bool, int | None, str]:
    """POST the generic JSON payload. Returns (ok, http_status, safe_error)."""
    try:
        response = _http_post(str(channel["url"]), payload)
    except Exception as exc:
        return False, None, sanitize_text(f"{type(exc).__name__}: {exc}", secrets=secrets)
    try:
        status = int(getattr(response, "status_code", 0) or 0)
    except Exception:
        status = 0
    if 200 <= status < 300:
        return True, status, ""
    excerpt = _response_excerpt(response, secrets)
    detail = f"HTTP {status}" + (f": {excerpt}" if excerpt else "")
    return False, status, sanitize_text(detail, secrets=secrets)


def _send_telegram(
    channel: dict[str, Any], text: str, secrets: list[str]
) -> tuple[bool, int | None, str]:
    """POST sendMessage. The token only ever appears in the request URL, never in logs."""
    token = str(channel["token"])
    url = f"https://api.telegram.org/bot{quote(token, safe=':')}/sendMessage"
    body = {
        "chat_id": channel["chat_id"],
        "text": text[:MAX_TELEGRAM_TEXT_CHARS],
        "disable_web_page_preview": True,
    }
    try:
        response = _http_post(url, body)
    except Exception as exc:
        return False, None, sanitize_text(f"{type(exc).__name__}: {exc}", secrets=secrets)
    try:
        status = int(getattr(response, "status_code", 0) or 0)
    except Exception:
        status = 0
    data: Any = None
    try:
        data = response.json()
    except Exception:
        data = None
    if 200 <= status < 300:
        if isinstance(data, dict) and data.get("ok") is False:
            description = sanitize_text(
                data.get("description") or "Telegram rejected the message",
                max_chars=240,
                secrets=secrets,
            )
            return False, status, f"Telegram error: {description}"
        return True, status, ""
    excerpt = _response_excerpt(response, secrets)
    if isinstance(data, dict):
        description = sanitize_text(
            data.get("description") or "", max_chars=240, secrets=secrets
        )
        if description:
            excerpt = description
    detail = f"HTTP {status}" + (f": {excerpt}" if excerpt else "")
    return False, status, sanitize_text(detail, secrets=secrets)


# ---------------------------------------------------------------------------
# Message helpers
# ---------------------------------------------------------------------------

_BANGLA_NEXT_STEP = (
    "পরবর্তী ধাপ: ড্যাশবোর্ড → Publications-এ গিয়ে উপরের error-এর কারণ ঠিক করুন "
    "(Page token/permission, network, quota বা media), তারপর একবার retry করুন। "
    "একই error বারবার এলে blind retry না করে root cause ঠিক করুন।"
)


def _next_step(error_text: str, platform: str) -> str:
    """Short, actionable operator guidance derived from the final error text."""
    text = (error_text or "").lower()
    if any(
        hint in text
        for hint in (
            "permission",
            "403",
            "access token",
            "access_token",
            "oauth",
            "401",
            "unauthorized",
            "invalid token",
            "session has expired",
            "pages_read",
            "pages_manage",
            "token expired",
        )
    ):
        return (
            "Open Dashboard → Destinations/Settings, reconnect this Page and verify its access token "
            "and posting permissions (pages_manage_posts + pages_read_engagement). Then retry ONCE "
            "from Dashboard → Publications. If the same 403/token error repeats, fix the Meta App "
            f"permission/token before retrying — do not retry blindly. {_BANGLA_NEXT_STEP}"
        )
    if any(hint in text for hint in ("quota", "daily limit", "rate limit", "too many requests", "429")):
        return (
            "Daily destination quota or platform rate limit reached. Wait for the quota/reset window "
            "(or raise the destination daily limit in Dashboard → Destinations), then retry ONCE "
            f"from Dashboard → Publications. {_BANGLA_NEXT_STEP}"
        )
    if any(
        hint in text
        for hint in (
            "timeout",
            "timed out",
            "connection",
            "network",
            "dns",
            "unreachable",
            "502",
            "503",
            "504",
        )
    ):
        return (
            "The platform or network was unavailable on the final attempt (timeout/connection/5xx). "
            "Check internet connectivity and the platform status, then retry ONCE from "
            f"Dashboard → Publications. {_BANGLA_NEXT_STEP}"
        )
    if any(hint in text for hint in ("file", "mp4", "not found", "missing", "no such", "cleaned up")):
        return (
            "The media file appears missing or cleaned up. Re-render the script (or restore the MP4), "
            f"then publish again from Dashboard → Publications. {_BANGLA_NEXT_STEP}"
        )
    return (
        "Open Dashboard → Publications, read the error above, fix the cause (Page token/permission, "
        "network, quota or media), then retry ONCE. If the same error repeats, stop and fix the root "
        f"cause — do not retry blindly. {_BANGLA_NEXT_STEP}"
    )


def _format_local_time(moment: datetime) -> str:
    try:
        from zoneinfo import ZoneInfo

        tz_name = str(getattr(settings, "timezone", "") or "Asia/Dhaka")
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = UTC
    try:
        return moment.astimezone(tz).strftime("%Y-%m-%d %H:%M %z")
    except Exception:
        return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _coerce_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def _optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return int(value) if isinstance(value, bool) else None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except (TypeError, ValueError):
        try:
            return int(float(text))
        except (TypeError, ValueError):
            return None


def _normalize_key_part(value: Any, max_chars: int = 80) -> str:
    text = _single_line(value, max_chars).lower()
    text = _WHITESPACE_RE.sub("_", text)
    return text or "unknown"


def _publish_dedupe_key(
    *,
    render_id: int | None,
    publication_id: int | None,
    platform: str,
    destination_name: str,
    destination_id: int | None,
) -> str:
    """Stable key for one failing target: event + render + platform + destination.

    Deliberately excludes publication_id so repeated final failures of the same
    render/destination (e.g. manual retries) still fall under one cooldown window.
    """
    platform_part = _normalize_key_part(platform or "unknown", 32)
    if destination_id is not None:
        target_part = f"dest-{destination_id}"
    else:
        target_part = _normalize_key_part(destination_name or platform or "unknown", 80)
    if render_id is not None:
        anchor = f"render-{render_id}"
    elif publication_id is not None:
        anchor = f"pub-{publication_id}"
    else:
        anchor = "unknown"
    return f"publish_failed:{anchor}:{platform_part}:{target_part}"[:200]


def _sanitize_context(context: dict[str, Any] | None, secrets: list[str]) -> dict[str, Any]:
    """Normalise extra webhook fields to JSON-safe, sanitised scalars."""
    result: dict[str, Any] = {}
    if not isinstance(context, dict):
        return result
    for raw_key, raw_value in context.items():
        key = _single_line(raw_key, 40)
        if not key:
            continue
        if raw_value is None or isinstance(raw_value, bool):
            result[key] = raw_value
        elif isinstance(raw_value, int):
            result[key] = raw_value
        elif isinstance(raw_value, float):
            result[key] = raw_value if math.isfinite(raw_value) else str(raw_value)
        else:
            result[key] = sanitize_text(raw_value, max_chars=MAX_CONTEXT_CHARS, secrets=secrets)
    return result


# ---------------------------------------------------------------------------
# Core delivery pipeline
# ---------------------------------------------------------------------------


def _disabled_result(event_type: str, dedupe_key: str, reason: str, warnings: list[str]) -> dict[str, Any]:
    return {
        "event": event_type,
        "dedupe_key": dedupe_key,
        "enabled": False,
        "ok": True,
        "sent": 0,
        "suppressed": 0,
        "failed": 0,
        "results": [],
        "warnings": warnings,
        "reason": reason or "no alert destinations configured",
    }


def _dispatch(
    title: str,
    message: str,
    *,
    event_type: str,
    dedupe_key: str,
    context: dict[str, Any] | None = None,
    cooldown_minutes: float | None = None,
    now: datetime | None = None,
    raw: dict[str, str] | None = None,
    secrets: list[str] | None = None,
    render_id: int | None = None,
    publication_id: int | None = None,
    platform: str = "",
    destination_name: str = "",
    attempts: int = 0,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    """Deliver one alert to every configured channel, honouring per-channel cooldown."""
    warnings: list[str] = []
    if raw is None:
        raw = _load_raw_settings()
    if secrets is None:
        secrets = _collect_secrets(raw)
    config = _build_config(raw, warnings)
    if not config["enabled"]:
        return _disabled_result(event_type, dedupe_key, config["reason"], warnings)

    cooldown = config["cooldown_minutes"]
    if cooldown_minutes is not None:
        try:
            candidate = float(cooldown_minutes)
            if math.isfinite(candidate) and candidate >= 0:
                cooldown = candidate
            else:
                warnings.append("Invalid cooldown override ignored")
        except (TypeError, ValueError):
            warnings.append("Invalid cooldown override ignored")

    now_dt = _coerce_now(now)
    now_iso = now_dt.astimezone(UTC).isoformat()
    cutoff_iso = (
        (now_dt - timedelta(minutes=cooldown)).astimezone(UTC).isoformat() if cooldown > 0 else ""
    )

    title_safe = sanitize_text(title, max_chars=MAX_TITLE_CHARS, secrets=secrets)
    message_safe = _sanitize_message(message, max_chars=MAX_MESSAGE_CHARS, secrets=secrets)
    context_safe = _sanitize_context(context, secrets)
    payload: dict[str, Any] = dict(context_safe)
    payload.update(
        {
            "source": "projukti_reels",
            "event": event_type,
            "title": title_safe,
            "text": message_safe,
            "message": message_safe,
            "dedupe_key": dedupe_key,
            "timestamp": now_iso,
        }
    )
    if title_safe and not message_safe.startswith(title_safe):
        telegram_text = f"{title_safe}\n\n{message_safe}"
    else:
        telegram_text = message_safe or title_safe
    telegram_text = telegram_text[:MAX_TELEGRAM_TEXT_CHARS]

    result: dict[str, Any] = {
        "event": event_type,
        "dedupe_key": dedupe_key,
        "enabled": True,
        "ok": True,
        "sent": 0,
        "suppressed": 0,
        "failed": 0,
        "results": [],
        "warnings": warnings,
    }

    with _ALERT_LOCK:
        table_ready = _ensure_alert_table()
        if not table_ready:
            warnings.append("alert_log unavailable; cooldown suppression and audit skipped")
        audit_write_failed = False

        def _audit(
            channel: str,
            destination: str,
            status: str,
            http_status: int | None = None,
            error: str = "",
        ) -> None:
            nonlocal audit_write_failed
            if not table_ready:
                return
            ok = _record_alert(
                event_type=event_type,
                dedupe_key=dedupe_key,
                render_id=render_id,
                publication_id=publication_id,
                platform=platform,
                destination_name=destination_name,
                attempts=attempts,
                max_attempts=max_attempts,
                channel=channel,
                destination=destination,
                status=status,
                http_status=http_status,
                error=error,
                title=title_safe,
                message=message_safe,
                created_at=now_iso,
            )
            if not ok and not audit_write_failed:
                audit_write_failed = True
                warnings.append("some alert_log audit rows could not be written")

        for channel_cfg in config["channels"]:
            channel = channel_cfg["channel"]
            destination = channel_cfg["destination"]
            if (
                cooldown > 0
                and table_ready
                and _has_recent_sent(dedupe_key, channel, cutoff_iso)
            ):
                result["suppressed"] += 1
                result["results"].append(
                    {
                        "channel": channel,
                        "destination": destination,
                        "status": "suppressed_cooldown",
                    }
                )
                _audit(channel, destination, "suppressed_cooldown")
                continue
            try:
                if channel == "webhook":
                    ok, http_status, error_detail = _send_webhook(channel_cfg, payload, secrets)
                else:
                    ok, http_status, error_detail = _send_telegram(channel_cfg, telegram_text, secrets)
            except Exception as exc:
                ok, http_status = False, None
                error_detail = sanitize_text(
                    f"{type(exc).__name__}: {exc}", max_chars=MAX_ERROR_CHARS, secrets=secrets
                )
            status = "sent" if ok else "failed"
            error_detail = sanitize_text(error_detail, max_chars=MAX_ERROR_CHARS, secrets=secrets) if error_detail else ""
            if ok:
                result["sent"] += 1
            else:
                result["failed"] += 1
            entry: dict[str, Any] = {
                "channel": channel,
                "destination": destination,
                "status": status,
                "http_status": http_status,
            }
            if error_detail:
                entry["error"] = error_detail
            result["results"].append(entry)
            _audit(channel, destination, status, http_status, error_detail)

    result["ok"] = result["failed"] == 0
    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def send_alert(
    title: str,
    message: str,
    *,
    event_type: str = "generic",
    dedupe_key: str | None = None,
    cooldown_minutes: float | None = None,
    now: datetime | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Send a generic operator alert to every configured destination (never raises).

    ``dedupe_key`` defaults to ``event_type + short digest of the title`` so repeated
    identical alerts are suppressed by the cooldown. Pass an explicit key (for example
    ``queue_growth:oldest_job``) to group related alerts.
    """
    try:
        raw = _load_raw_settings()
        secrets = _collect_secrets(raw)
        title_safe = sanitize_text(title, max_chars=MAX_TITLE_CHARS, secrets=secrets)
        message_safe = sanitize_text(message, max_chars=MAX_MESSAGE_CHARS, secrets=secrets)
        if not title_safe and not message_safe:
            return {
                "event": event_type,
                "dedupe_key": "",
                "enabled": False,
                "ok": True,
                "sent": 0,
                "suppressed": 0,
                "failed": 0,
                "results": [],
                "warnings": ["empty alert ignored"],
                "reason": "empty alert",
            }
        if dedupe_key:
            key = sanitize_text(dedupe_key, max_chars=200, secrets=secrets)
        else:
            digest = hashlib.sha1(title_safe.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]
            key = f"{event_type}:{digest}"
        return _dispatch(
            title_safe,
            message_safe,
            event_type=event_type,
            dedupe_key=key,
            context=context,
            cooldown_minutes=cooldown_minutes,
            now=now,
            raw=raw,
            secrets=secrets,
        )
    except Exception as exc:
        logger.warning("send_alert failed safely (%s)", type(exc).__name__)
        return {
            "event": event_type,
            "dedupe_key": "",
            "enabled": False,
            "ok": False,
            "sent": 0,
            "suppressed": 0,
            "failed": 0,
            "results": [],
            "warnings": ["alerting error"],
            "error": type(exc).__name__,
        }


def _lookup_publication_context(
    publication_id: int | None, render_id: int | None
) -> dict[str, Any]:
    """Fetch render/page/title details for the one-line worker integration call."""
    context: dict[str, Any] = {}
    try:
        path = Path(sqlite_store.db_path)
        if not path.is_file() or path.stat().st_size == 0:
            return context
        if publication_id is not None:
            row = sqlite_store.query_one(
                "SELECT p.render_id AS render_id, p.platform AS platform, "
                "p.destination_id AS destination_id, p.attempt_count AS attempt_count, "
                "d.name AS destination_name, s.title AS script_title "
                "FROM publications p "
                "LEFT JOIN renders r ON r.id = p.render_id "
                "LEFT JOIN scripts s ON s.id = r.script_id "
                "LEFT JOIN destinations d ON d.id = p.destination_id "
                "WHERE p.id = ?",
                (publication_id,),
            )
            if row:
                context.update({k: v for k, v in row.items() if v is not None})
        if not context.get("script_title") and render_id is not None:
            row = sqlite_store.query_one(
                "SELECT r.id AS render_id, s.title AS script_title "
                "FROM renders r LEFT JOIN scripts s ON s.id = r.script_id WHERE r.id = ?",
                (render_id,),
            )
            if row:
                context.setdefault("render_id", row.get("render_id"))
                if row.get("script_title"):
                    context["script_title"] = row["script_title"]
    except Exception:
        return context
    return context


def notify_publish_failure(
    render_id: int | str | None = None,
    publication_id: int | str | None = None,
    platform: str = "",
    destination_name: str = "",
    error: str = "",
    attempts: int | str = 0,
    *,
    max_attempts: int | str | None = None,
    script_title: str = "",
    destination_id: int | str | None = None,
    cooldown_minutes: float | None = None,
    now: datetime | None = None,
    dedupe_key: str | None = None,
) -> dict[str, Any]:
    """Alert operators that a scheduled publication has failed for good (never raises).

    Call this ONLY after retries are exhausted or the error is permanent — never from
    the transient-retry branch. Every argument is optional: when ``publication_id`` is
    supplied, missing render/platform/destination/title details are resolved from the
    still-existing ``publications`` row, which makes the worker call a one-liner.
    """
    try:
        raw = _load_raw_settings()
        secrets = _collect_secrets(raw)
        rid = _optional_int(render_id)
        pid = _optional_int(publication_id)
        did = _optional_int(destination_id)
        attempt_count = _optional_int(attempts) or 0
        max_att = _optional_int(max_attempts)
        ctx = _lookup_publication_context(pid, rid)
        if rid is None:
            rid = _optional_int(ctx.get("render_id"))
        if not platform:
            platform = str(ctx.get("platform") or "")
        if did is None:
            did = _optional_int(ctx.get("destination_id"))
        if not destination_name:
            destination_name = str(ctx.get("destination_name") or "")
        if not script_title:
            script_title = str(ctx.get("script_title") or "")
        if attempt_count <= 0:
            attempt_count = _optional_int(ctx.get("attempt_count")) or 0

        error_safe = (
            sanitize_text(error, max_chars=MAX_ERROR_CHARS, secrets=secrets)
            or "Unknown publishing failure"
        )
        platform_safe = sanitize_text(platform, max_chars=40, secrets=secrets) or "unknown"
        dest_safe = (
            sanitize_text(destination_name, max_chars=100, secrets=secrets) or platform_safe
        )
        script_safe = sanitize_text(script_title, max_chars=120, secrets=secrets)
        next_step_safe = sanitize_text(
            _next_step(error_safe, platform_safe), max_chars=MAX_CONTEXT_CHARS, secrets=secrets
        )
        now_dt = _coerce_now(now)
        time_safe = _format_local_time(now_dt)

        title_safe = "🚨 Projukti Reels — Publish failed (final attempt)"
        if rid is not None:
            title_safe += f" — render #{rid}"
        render_line = f"Render: #{rid}" if rid is not None else "Render: unknown"
        if script_safe:
            render_line += f" — {script_safe}"
        attempt_text = f"{attempt_count if attempt_count > 0 else '?'}"
        if max_att:
            attempt_text += f"/{max_att}"
        lines = [
            title_safe,
            "",
            render_line,
            f"Page: {dest_safe}",
            f"Platform: {platform_safe}",
        ]
        if pid is not None:
            lines.append(f"Publication: #{pid}")
        lines.append(f"Attempt: {attempt_text} — final attempt; automatic retries stopped")
        lines.append(f"Time: {time_safe}")
        lines.append(f"Error: {error_safe}")
        lines.append("")
        lines.append(f"Next step: {next_step_safe}")
        message = "\n".join(lines)

        if dedupe_key:
            key = sanitize_text(dedupe_key, max_chars=200, secrets=secrets)
        else:
            key = _publish_dedupe_key(
                render_id=rid,
                publication_id=pid,
                platform=platform_safe,
                destination_name=dest_safe,
                destination_id=did,
            )
        context = {
            "render_id": rid,
            "publication_id": pid,
            "platform": platform_safe,
            "destination_name": dest_safe,
            "script_title": script_safe,
            "attempts": attempt_count,
            "max_attempts": max_att,
            "final_attempt": True,
            "error": error_safe,
            "next_step": next_step_safe,
        }
        return _dispatch(
            title_safe,
            message,
            event_type="publish_failed",
            dedupe_key=key,
            context=context,
            cooldown_minutes=cooldown_minutes,
            now=now_dt,
            raw=raw,
            secrets=secrets,
            render_id=rid,
            publication_id=pid,
            platform=platform_safe,
            destination_name=dest_safe,
            attempts=attempt_count,
            max_attempts=max_att,
        )
    except Exception as exc:
        logger.warning("notify_publish_failure failed safely (%s)", type(exc).__name__)
        return {
            "event": "publish_failed",
            "dedupe_key": "",
            "enabled": False,
            "ok": False,
            "sent": 0,
            "suppressed": 0,
            "failed": 0,
            "results": [],
            "warnings": ["alerting error"],
            "error": type(exc).__name__,
        }
