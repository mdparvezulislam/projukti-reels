"""Security hardening tests: token guard, CORS, encrypted secrets at rest."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from cryptography.fernet import Fernet


@pytest.fixture(autouse=True)
def _secrets_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STUDIO_SECRET_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setenv("STUDIO_API_TOKEN", "test-token-1234567890")
    from core import secrets
    secrets._key_cache = None
    secrets._token_cache = None
    yield
    secrets._key_cache = None
    secrets._token_cache = None


def test_secret_roundtrip_and_plain_passthrough() -> None:
    from core.secrets import decrypt_value, encrypt_value, is_encrypted

    enc = encrypt_value("AIza-super-secret-1234567890")
    assert is_encrypted(enc) is True
    assert decrypt_value(enc) == "AIza-super-secret-1234567890"
    assert decrypt_value("plain-value") == "plain-value"
    assert decrypt_value(None) == ""
    assert decrypt_value("") == ""
    assert encrypt_value("") == ""
    assert encrypt_value(enc) == enc  # never double-encrypt


def test_setting_storage_encrypts_secret_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.db import SQLiteStore

    store = SQLiteStore(tmp_path / "enc.db")
    store.set_setting("GEMINI_API_KEY", "AIza-secret-1234567890", is_secret=True)
    row = store.query_one("SELECT value, is_secret FROM settings WHERE key = ?", ("GEMINI_API_KEY",))
    assert row["value"].startswith("enc:")
    assert row["is_secret"] == 1
    assert store.get_setting("GEMINI_API_KEY") == "AIza-secret-1234567890"
    masked = store.get_all_settings(mask_secrets=True)["GEMINI_API_KEY"]["value"]
    assert "1234567890" not in masked
    assert "..." in masked


def test_legacy_plaintext_secrets_migrate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.db import SQLiteStore
    from core.secrets import migrate_legacy_secrets

    store = SQLiteStore(tmp_path / "migrate.db")
    store.execute("INSERT INTO settings (key, value, is_secret, updated_at) VALUES ('GEMINI_API_KEY', 'legacy-plain-1234567890', 1, ?)", ("2026-01-01T00:00:00",))
    dest = store.execute("INSERT INTO destinations (dest_type, name, external_id, access_token, created_at) VALUES ('facebook_page', 'p', 'id', 'EAAplaintoken123456789', ?)", ("2026-01-01T00:00:00",))
    result = migrate_legacy_secrets(store=store)
    assert result == {"settings_migrated": 1, "destination_tokens_migrated": 1}
    row = store.query_one("SELECT value FROM settings WHERE key = ?", ("GEMINI_API_KEY",))
    assert row["value"].startswith("enc:")
    from core.secrets import decrypt_token
    assert decrypt_token(store.query_one("SELECT access_token FROM destinations WHERE id = ?", (dest,))["access_token"]) == "EAAplaintoken123456789"
    # idempotent
    again = migrate_legacy_secrets(store=store)
    assert again == {"settings_migrated": 0, "destination_tokens_migrated": 0}


def test_token_compare_constant_time() -> None:
    from core.secrets import api_token_matches

    assert api_token_matches("test-token-1234567890") is True
    assert api_token_matches("wrong-token") is False
    assert api_token_matches("") is False
    assert api_token_matches(None) is False


def test_auth_middleware_rejects_missing_invalid_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from fastapi.testclient import TestClient

    from api.main import app
    from core.db import SQLiteStore, sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "auth.db")
    sqlite_store.init_schema()
    os.environ["STUDIO_API_TOKEN_TEST"] = "1"  # exercise real guard
    try:
        with TestClient(app) as client:
            missing = client.get("/api/topics?limit=1")
            assert missing.status_code == 401
            wrong = client.get("/api/topics?limit=1", headers={"Authorization": "Bearer nope"})
            assert wrong.status_code == 401
            ok = client.get("/api/topics?limit=1", headers={"X-Studio-Token": "test-token-1234567890"})
            assert ok.status_code == 200
            health = client.get("/api/health")  # exempt liveness probe
            assert health.status_code == 200
    finally:
        os.environ.pop("STUDIO_API_TOKEN_TEST", None)


def test_cors_is_explicit_without_lan_wildcard(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from api.main import _cors_origins, app
    from core.db import SQLiteStore, sqlite_store
    import tempfile

    monkeypatch.setattr(sqlite_store, "db_path", Path(tempfile.mkdtemp()) / "cors.db")
    sqlite_store.init_schema()
    origins = _cors_origins()
    assert "http://localhost:3000" in origins
    assert "http://127.0.0.1:3000" in origins
    assert not any("192.168." in o for o in origins)
    with TestClient(app) as client:
        evil = client.options(
            "/api/topics",
            headers={
                "Origin": "http://evil.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in evil.headers
        del evil

