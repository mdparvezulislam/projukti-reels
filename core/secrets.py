"""Secrets-at-rest and studio API token management.

All encryption is machine-local and authenticated (Fernet). The key lives in a
0600 file under out/secrets/ (or the STUDIO_SECRET_KEY env override), so
losing the machine secrets directory loses the ability to decrypt old values -
the operator must rotate and re-enter secrets in that case.

Values are stored with an enc: marker so plaintext legacy rows keep working
and decryption is a passthrough for non-encrypted values. Encryption is applied
at the storage boundary (core.db settings rows and Facebook destination
tokens) so application code keeps working with plaintext in memory.
"""

from __future__ import annotations

import base64
import hmac
import os
import secrets as _secrets
import stat
from pathlib import Path
from typing import Any

from core.config import settings

_ENC_PREFIX = "enc:"

_key_cache: str | None = None
_token_cache: str | None = None
_secrets_dir: Path | None = None


def secrets_dir() -> Path:
    """The 0700 directory holding the machine key and token files."""
    global _secrets_dir
    if _secrets_dir is None:
        _secrets_dir = settings.root_dir / "out" / "secrets"
    _secrets_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(_secrets_dir, stat.S_IRWXU)
    except OSError:
        pass
    return _secrets_dir


def _fernet() -> Any:
    from cryptography.fernet import Fernet

    return Fernet(key_bytes())


def key_bytes() -> bytes:
    """Machine-local Fernet key: env override wins, otherwise 0600 file."""
    global _key_cache
    if _key_cache is not None:
        return _key_cache.encode("ascii")
    env_key = os.environ.get("STUDIO_SECRET_KEY", "").strip()
    if env_key and _looks_like_fernet_key(env_key):
        _key_cache = env_key
        return env_key.encode("ascii")
    key_path = secrets_dir() / "studio_secret.key"
    if key_path.exists():
        candidate = key_path.read_bytes().strip()
        if candidate and _looks_like_fernet_key(candidate.decode("ascii", "replace")):
            key = candidate
        else:
            key = _new_key()
            key_path.write_bytes(key)
            _chmod(key_path)
    else:
        key = _new_key()
        key_path.write_bytes(key)
        _chmod(key_path)
    _key_cache = key.decode("ascii")
    return key
    return key


def _generate_key() -> bytes:
    from cryptography.fernet import Fernet

    return Fernet.generate_key()


def _new_key() -> bytes:
    from cryptography.fernet import Fernet

    return Fernet.generate_key()


def _chmod(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def _looks_like_fernet_key(value: str) -> bool:
    """Fernet keys are 32 url-safe base64 bytes (padded)."""
    text = value.strip()
    if len(text) != 44:
        return False
    try:
        decoded = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except Exception:
        return False
    return len(decoded) == 32


def is_encrypted(value: Any) -> bool:
    """Whether a stored value carries the encryption marker."""
    return isinstance(value, str) and value.startswith(_ENC_PREFIX)


def encrypt_value(plaintext: Any) -> str:
    """Encrypt a string for storage (passthrough already-encrypted values)."""
    text = str(plaintext) if plaintext is not None else ""
    if not text or is_encrypted(text):
        return text
    token = _fernet().encrypt(text.encode("utf-8")).decode("ascii")
    return _ENC_PREFIX + token


def decrypt_value(stored: Any, default: str = "") -> str:
    """Decrypt a stored value; plaintext legacy values pass through untouched.

    A missing/rotated key never crashes callers - the stored value is returned
    as-is so the system keeps working while the operator re-enters secrets.
    """
    if stored is None:
        return default
    text = str(stored)
    if not is_encrypted(text):
        return text
    try:
        return _fernet().decrypt(text[len(_ENC_PREFIX):].encode("ascii")).decode("utf-8")
    except Exception:
        return default or text


def encrypt_setting_if_secret(key: str, value: Any) -> str:
    from core.runtime import SECRET_KEYS

    if key in SECRET_KEYS:
        return encrypt_value(value)
    return str(value) if value is not None else ""


def decrypt_setting_if_secret(key: str, stored: Any, default: str = "") -> str:
    from core.runtime import SECRET_KEYS

    if key in SECRET_KEYS:
        return decrypt_value(stored, default)
    return default if stored is None else str(stored)


def encrypt_token(value: Any) -> str:
    """Encrypt a Facebook/YouTube destination token for storage."""
    return encrypt_value(value)


def decrypt_token(stored: Any) -> str:
    """Decrypt a destination token read from storage."""
    return decrypt_value(stored, "")


def api_token_path() -> Path:
    return secrets_dir() / "studio_api_token"


def get_api_token(create: bool = True) -> str:
    """Studio API token: STUDIO_API_TOKEN env wins, otherwise shared 0600 file.

    The dashboard proxy and the backend both read this file so they agree even
    when the user only sets one env var.
    """
    global _token_cache
    if _token_cache is not None:
        return _token_cache
    env_token = os.environ.get("STUDIO_API_TOKEN", "").strip()
    if env_token:
        _token_cache = env_token
        return env_token
    token_path = api_token_path()
    if token_path.exists():
        token = token_path.read_text().strip()
        if token:
            _token_cache = token
            return token
    if not create:
        return ""
    token = _secrets.token_urlsafe(32)
    token_path.write_text(token + "\n")
    try:
        os.chmod(token_path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    _token_cache = token
    return token


def api_token_matches(provided: str | None) -> bool:
    """Constant-time comparison against the configured studio token."""
    expected = get_api_token(create=True)
    given = (provided or "").strip()
    if not given or not expected:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def rotate_api_token() -> str:
    """Regenerate the shared API token (old one stops working immediately)."""
    global _token_cache
    token = _secrets.token_urlsafe(32)
    api_token_path().write_text(token + "\n")
    try:
        os.chmod(api_token_path(), stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    _token_cache = token
    return token


def migrate_legacy_secrets(store: Any = None) -> dict[str, Any]:
    """Encrypt existing plaintext secret settings rows in place (idempotent).

    Called from API lifespan. Plaintext rows become encrypted; encrypted rows
    are skipped; no data is lost if the key is missing (decryption passthrough).
    """
    from core.db import sqlite_store
    from core.runtime import SECRET_KEYS

    active_store = store or sqlite_store
    migrated = 0
    for key in sorted(SECRET_KEYS):
        row = active_store.query_one("SELECT value, is_secret FROM settings WHERE key = ?", (key,))
        if not row or not row.get("value") or is_encrypted(row["value"]):
            continue
        encrypted = encrypt_value(row["value"])
        active_store.execute("UPDATE settings SET value = ? WHERE key = ?", (encrypted, key))
        migrated += 1
    token_migrated = 0
    for row in active_store.query_all("SELECT id, access_token FROM destinations"):
        raw = str(row.get("access_token") or "")
        if is_encrypted(raw):
            continue
        active_store.execute("UPDATE destinations SET access_token = ? WHERE id = ?", (encrypt_token(raw), int(row["id"])))
        token_migrated += 1
    return {"settings_migrated": migrated, "destination_tokens_migrated": token_migrated}
