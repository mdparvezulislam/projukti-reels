#!/usr/bin/env python3
"""Consistent, verified SQLite + DuckDB backups and restores for Projukti Reels.

Deliverables and behaviour are documented in docs/BACKUP_AND_RESTORE.md.

Quick CLI examples (run from the repository root):

    uv run python scripts/backup.py create --json
    uv run python scripts/backup.py list --json
    uv run python scripts/backup.py verify --json
    uv run python scripts/backup.py restore --target-dir out/restore-drills/2026-12-25 --json
    uv run python scripts/backup.py prune --keep 14 --keep-days 30 --dry-run --json

Importable entry points for the scheduler/API:

    run_backup(...)            # create + verify + prune + best-effort status; never raises
    run_backup_if_due(...)     # due-check helper + run_backup
    backup_due(...) / is_backup_due(...)
    latest_backup(...)
    create_backup(...)         # strict low-level variant (raises BackupError)
    verify_backup(...) / restore_backup(...) / prune_backups(...) / list_backups(...)

Design notes:
* SQLite is snapshotted with the sqlite3.Connection.backup online backup API from a
  read-only source connection (it includes committed WAL pages). The destination is
  switched to journal_mode=DELETE so the backup is a single self-contained file.
* DuckDB is snapshotted with a read-only EXPORT DATABASE (PARQUET + schema.sql +
  load.sql; sequence START values are preserved) and then imported into a fresh
  analytics.duckdb snapshot. Both the export directory and the snapshot are kept.
* Everything is written into a hidden staging directory, verified, and then atomically
  renamed into out/backups/<UTC timestamp>/. A failed run never publishes a partial set
  and never removes earlier backups.
* Nothing in this module imports core.db/core.config: importing it has no side effects
  on the live databases, which keeps tests and scheduler imports safe.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT_DIR / "db" / "projukti.db"
DEFAULT_DUCKDB_PATH = ROOT_DIR / "db" / "analytics.duckdb"
DEFAULT_BACKUPS_DIR = ROOT_DIR / "out" / "backups"

MANIFEST_NAME = "manifest.json"
DUCKDB_EXPORT_DIR_NAME = "duckdb_export"
BACKUP_FORMAT_VERSION = 1
GENERATOR = "scripts/backup.py"

DEFAULT_KEEP = 14
DEFAULT_KEEP_DAYS = 30.0
SQLITE_BACKUP_ATTEMPTS = 3
DUCKDB_LOCK_RETRIES = 6
DUCKDB_LOCK_SLEEP_SEC = 1.0
STALE_STAGING_AGE_HOURS = 12.0

#: SQLite settings rows (key/value, is_secret=0) written best-effort after a run.
#: The Automation Health UI reads these exact keys.
BACKUP_STATUS_KEYS: tuple[str, ...] = (
    "BACKUP_LAST_STATUS",
    "BACKUP_LAST_RUN_AT",
    "BACKUP_LAST_SUCCESS_AT",
    "BACKUP_LAST_BACKUP_ID",
    "BACKUP_LAST_DUCKDB_STATUS",
    "BACKUP_LAST_DURATION_SEC",
    "BACKUP_LAST_ERROR",
    "BACKUP_LAST_BACKUP_DIR",
)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class BackupError(RuntimeError):
    """Structured error raised by strict backup/restore functions."""

    default_code = "backup_error"

    def __init__(self, message: str, *, code: str | None = None, details: Any = None) -> None:
        super().__init__(message)
        self.code = code or self.default_code
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": False,
            "error": _sanitize_error(str(self)),
            "error_code": self.code,
        }
        if self.details is not None:
            payload["details"] = self.details
        return payload


class BackupSourceError(BackupError):
    default_code = "source_error"


class BackupNotFoundError(BackupError):
    default_code = "backup_not_found"


class BackupVerificationError(BackupError):
    default_code = "verification_failed"


class BackupTargetError(BackupError):
    default_code = "invalid_target"


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b((?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|password|authorization)\s*[=:]\s*)([^\s,;]+)"
)
_KNOWN_TOKEN_RE = re.compile(r"\b(?:sk|ghp|gho|ghu|ghs|ghr|xox[baprs]|ya29)[-_][A-Za-z0-9._-]{8,}\b")
_LONG_HEX_RE = re.compile(r"\b[A-Fa-f0-9]{32,}\b")


def _sanitize_error(value: object, *, limit: int = 500) -> str:
    """Return a short, single-line error string without credentials or home paths."""
    text = " ".join(str(value).split())
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")
    text = _SECRET_ASSIGNMENT_RE.sub(lambda m: m.group(1) + "<redacted>", text)
    text = _KNOWN_TOKEN_RE.sub("<redacted>", text)
    text = _LONG_HEX_RE.sub("<redacted>", text)
    if len(text) > limit:
        text = text[: max(1, limit - 1)].rstrip() + "…"
    return text


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _as_utc(value).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime:
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_file(path: Path) -> None:
    try:
        with path.open("rb") as handle:
            os.fsync(handle.fileno())
    except OSError:
        pass


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    with tmp_path.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)
    _fsync_dir(path.parent)


def _file_record(path: Path, *, relative_to: Path | None = None) -> dict[str, Any]:
    return {
        "path": path.relative_to(relative_to).as_posix() if relative_to else path.name,
        "size_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
    }


def _harden_tree(root: Path) -> None:
    """Best-effort owner-only permissions for a backup set (it may contain secrets)."""
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    for current, dirs, files in os.walk(root):
        base = Path(current)
        for name in dirs:
            try:
                os.chmod(base / name, 0o700)
            except OSError:
                pass
        for name in files:
            try:
                os.chmod(base / name, 0o600)
            except OSError:
                pass


def _resolve_inside(root: Path, relative: str | Path) -> Path:
    """Resolve a manifest-relative path and refuse escapes outside the backup set."""
    rel = Path(str(relative))
    if rel.is_absolute():
        raise BackupVerificationError(
            f"Unsafe absolute path in manifest: {relative}", code="unsafe_manifest_path"
        )
    root_resolved = root.resolve()
    candidate = (root_resolved / rel).resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise BackupVerificationError(
            f"Unsafe path escapes the backup set: {relative}", code="unsafe_manifest_path"
        )
    return candidate


def _resolve_db_path(value: str | Path | None) -> Path:
    if value is not None:
        return Path(value).expanduser().resolve()
    env = os.environ.get("PROJUKTI_DB_PATH") or os.environ.get("DB_PATH")
    return (Path(env).expanduser() if env else DEFAULT_DB_PATH).resolve()


def _resolve_duckdb_path(value: str | Path | None) -> Path:
    if value is not None:
        return Path(value).expanduser().resolve()
    env = os.environ.get("PROJUKTI_DUCKDB_PATH") or os.environ.get("DUCKDB_PATH")
    return (Path(env).expanduser() if env else DEFAULT_DUCKDB_PATH).resolve()


def _resolve_backups_dir(value: str | Path | None) -> Path:
    if value is not None:
        return Path(value).expanduser().resolve()
    env = os.environ.get("PROJUKTI_BACKUPS_DIR")
    return (Path(env).expanduser() if env else DEFAULT_BACKUPS_DIR).resolve()


# ---------------------------------------------------------------------------
# Manifest reading / validation
# ---------------------------------------------------------------------------


def _read_manifest(backup_dir: Path) -> dict[str, Any]:
    manifest_path = backup_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        raise BackupVerificationError(
            f"manifest.json is missing in {backup_dir}", code="manifest_missing"
        )
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupVerificationError(
            f"manifest.json is not valid JSON: {exc}", code="manifest_invalid"
        ) from exc
    if not isinstance(data, dict):
        raise BackupVerificationError(
            "manifest.json must contain a JSON object", code="manifest_invalid"
        )
    return data


def _validate_manifest_basic(manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["manifest is not a JSON object"]
    format_version = manifest.get("format_version")
    if format_version != BACKUP_FORMAT_VERSION:
        errors.append(
            f"unsupported format_version {format_version!r} (expected {BACKUP_FORMAT_VERSION})"
        )
    if not isinstance(manifest.get("backup_id"), str) or not manifest.get("backup_id"):
        errors.append("missing backup_id")
    created_at = manifest.get("created_at")
    if not isinstance(created_at, str):
        errors.append("missing created_at")
    else:
        try:
            _parse_iso(created_at)
        except (TypeError, ValueError):
            errors.append("created_at is not an ISO-8601 timestamp")
    databases = manifest.get("databases")
    if not isinstance(databases, dict):
        errors.append("missing databases section")
        return errors
    sqlite_meta = databases.get("sqlite")
    if not isinstance(sqlite_meta, dict):
        errors.append("missing databases.sqlite")
        return errors
    if sqlite_meta.get("status") != "ok":
        errors.append("databases.sqlite.status must be 'ok'")
    for key in ("file", "sha256", "size_bytes", "tables", "total_rows", "schema_version"):
        if key not in sqlite_meta:
            errors.append(f"databases.sqlite.{key} missing")
    if not isinstance(sqlite_meta.get("tables"), dict):
        errors.append("databases.sqlite.tables must be an object")
    duck_meta = databases.get("duckdb")
    if not isinstance(duck_meta, dict):
        errors.append("missing databases.duckdb")
    elif duck_meta.get("status") not in {"ok", "skipped"}:
        errors.append("databases.duckdb.status must be 'ok' or 'skipped'")
    elif duck_meta.get("status") == "ok":
        for key in (
            "file",
            "sha256",
            "size_bytes",
            "tables",
            "total_rows",
            "schema_version",
            "export_dir",
            "export_files",
        ):
            if key not in duck_meta:
                errors.append(f"databases.duckdb.{key} missing")
    return errors


# ---------------------------------------------------------------------------
# SQLite helpers
# ---------------------------------------------------------------------------


def _quote_sqlite_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sqlite_uri_ro(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro"


def _open_sqlite_ro(path: Path, *, timeout: float = 15.0) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(str(path))
    try:
        conn = sqlite3.connect(_sqlite_uri_ro(path), uri=True, timeout=timeout)
    except sqlite3.Error:
        # Some filesystems / WAL states reject read-only URIs; a normal read
        # connection is the safe fallback (it does not change database content).
        conn = sqlite3.connect(str(path), timeout=timeout)
    conn.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
    return conn


def _sqlite_schema_info(conn: sqlite3.Connection, *, run_integrity: bool = True) -> dict[str, Any]:
    """Return schema fingerprint, per-table row counts and (optionally) integrity."""
    user_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    application_id = int(conn.execute("PRAGMA application_id").fetchone()[0])
    master = conn.execute(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' AND sql IS NOT NULL ORDER BY type, name"
    ).fetchall()
    tables = [str(row[1]) for row in master if str(row[0]) == "table"]
    views = [str(row[1]) for row in master if str(row[0]) == "view"]
    counts: dict[str, int] = {}
    for table in tables:
        count_row = conn.execute(
            f"SELECT COUNT(*) FROM {_quote_sqlite_ident(table)}"
        ).fetchone()
        counts[table] = int(count_row[0]) if count_row else 0
    payload = [
        [str(row[0]), str(row[1]), " ".join(str(row[2]).split())] for row in master
    ]
    fingerprint = hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    info: dict[str, Any] = {
        "schema_version": {
            "user_version": user_version,
            "application_id": application_id,
            "schema_fingerprint": fingerprint,
        },
        "tables": counts,
        "views": views,
        "total_rows": sum(counts.values()),
    }
    if run_integrity:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
        lines = [str(row[0]) for row in rows]
        info["integrity_check"] = "ok" if lines == ["ok"] else "; ".join(lines[:5])
        info["integrity_ok"] = lines == ["ok"]
    return info


def _describe_sqlite_snapshot(path: Path) -> dict[str, Any]:
    conn = _open_sqlite_ro(path)
    try:
        info = _sqlite_schema_info(conn, run_integrity=True)
        try:
            info["journal_mode"] = str(
                conn.execute("PRAGMA journal_mode").fetchone()[0]
            ).lower()
        except sqlite3.Error:
            info["journal_mode"] = ""
        info["sqlite_library_version"] = sqlite3.sqlite_version
    finally:
        conn.close()
    return info


def _sqlite_backup(source: Path, dest: Path) -> None:
    """Consistent online SQLite backup via Connection.backup (never a blind cp)."""
    last_exc: Exception | None = None
    for attempt in range(1, SQLITE_BACKUP_ATTEMPTS + 1):
        if dest.exists():
            try:
                dest.unlink()
            except OSError:
                pass
        src: sqlite3.Connection | None = None
        dst: sqlite3.Connection | None = None
        try:
            src = _open_sqlite_ro(source, timeout=30.0)
            dst = sqlite3.connect(str(dest), timeout=30.0)
            dst.execute("PRAGMA busy_timeout = 30000")
            src.backup(dst, pages=256, sleep=0.02)
            dst.commit()
            # Make the snapshot a single self-contained file (no -wal/-shm needed).
            dst.execute("PRAGMA journal_mode = DELETE")
            dst.commit()
            rows = dst.execute("PRAGMA integrity_check").fetchall()
            lines = [str(row[0]) for row in rows]
            if lines != ["ok"]:
                raise BackupSourceError(
                    "SQLite backup failed integrity_check: " + "; ".join(lines[:3]),
                    code="sqlite_corrupt",
                )
            return
        except BackupError:
            raise
        except sqlite3.Error as exc:
            last_exc = exc
            try:
                if dest.exists():
                    dest.unlink()
            except OSError:
                pass
            if "locked" in str(exc).lower() and attempt < SQLITE_BACKUP_ATTEMPTS:
                time.sleep(0.5 * attempt)
                continue
            raise BackupSourceError(
                f"SQLite online backup failed: {exc}", code="sqlite_backup_failed"
            ) from exc
        finally:
            if src is not None:
                try:
                    src.close()
                except Exception:
                    pass
            if dst is not None:
                try:
                    dst.close()
                except Exception:
                    pass
    raise BackupSourceError(
        f"SQLite online backup failed after {SQLITE_BACKUP_ATTEMPTS} attempts: {last_exc}",
        code="sqlite_backup_failed",
    ) from last_exc


# ---------------------------------------------------------------------------
# DuckDB helpers
# ---------------------------------------------------------------------------


def _load_duckdb() -> Any:
    try:
        import duckdb
    except Exception as exc:  # pragma: no cover - optional dependency at runtime
        raise ImportError(f"DuckDB module unavailable: {exc}") from exc
    return duckdb


def _sql_literal(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _quote_duckdb_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _is_duckdb_lock_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    needles = (
        "could not set lock",
        "conflicting lock",
        "different configuration",
        "database is locked",
        "lock on file",
    )
    return any(needle in text for needle in needles)


def _duckdb_schema_info(conn: Any) -> dict[str, Any]:
    """Schema fingerprint + per-table row counts for the main schema of current DB."""
    table_rows = conn.execute(
        "SELECT table_name, table_type FROM information_schema.tables "
        "WHERE table_catalog = current_database() AND table_schema = 'main' "
        "ORDER BY table_name"
    ).fetchall()
    tables = [str(row[0]) for row in table_rows if str(row[1]).upper() == "BASE TABLE"]
    views = [str(row[0]) for row in table_rows if str(row[1]).upper() == "VIEW"]
    column_rows = conn.execute(
        "SELECT table_name, column_name, data_type, is_nullable, column_default, ordinal_position "
        "FROM information_schema.columns WHERE table_catalog = current_database() "
        "AND table_schema = 'main' ORDER BY table_name, ordinal_position"
    ).fetchall()
    columns = [[None if value is None else str(value) for value in row] for row in column_rows]
    sequences: list[str] = []
    try:
        sequence_rows = conn.execute(
            "SELECT sequence_name FROM duckdb_sequences() "
            "WHERE database_name = current_database() ORDER BY sequence_name"
        ).fetchall()
        sequences = [str(row[0]) for row in sequence_rows]
    except Exception:
        sequences = []
    counts: dict[str, int] = {}
    for table in tables:
        row = conn.execute(
            f"SELECT COUNT(*) FROM main.{_quote_duckdb_ident(table)}"
        ).fetchone()
        counts[table] = int(row[0]) if row else 0
    payload = {
        "tables": tables,
        "views": views,
        "columns": columns,
        "sequences": sequences,
    }
    fingerprint = hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False, sort_keys=True).encode(
            "utf-8"
        )
    ).hexdigest()
    return {
        "schema_version": {
            "schema_fingerprint": fingerprint,
            "sequences": sequences,
        },
        "tables": counts,
        "views": views,
        "total_rows": sum(counts.values()),
    }


def _describe_duckdb_snapshot(path: Path) -> dict[str, Any]:
    duckdb = _load_duckdb()
    conn = duckdb.connect(str(path), read_only=True)
    try:
        info = _duckdb_schema_info(conn)
    finally:
        conn.close()
    info["library_version"] = str(getattr(duckdb, "__version__", "unknown"))
    return info


def _relativize_duckdb_load_sql(export_dir: Path) -> None:
    """EXPORT DATABASE writes absolute parquet paths; make load.sql relocatable."""
    load_sql = export_dir / "load.sql"
    if not load_sql.is_file():
        return
    text = load_sql.read_text(encoding="utf-8")
    variants = {
        str(export_dir) + os.sep,
        str(export_dir) + "/",
        export_dir.as_posix() + "/",
    }
    for variant in variants:
        text = text.replace(variant, "")
    load_sql.write_text(text, encoding="utf-8")


def _duckdb_snapshot(
    source: Path,
    export_dir: Path,
    snapshot_path: Path,
    *,
    lock_retries: int = DUCKDB_LOCK_RETRIES,
    lock_sleep: float = DUCKDB_LOCK_SLEEP_SEC,
) -> None:
    """Read-only EXPORT DATABASE -> IMPORT DATABASE snapshot (consistent at one tx)."""
    duckdb = _load_duckdb()
    attempts = max(1, int(lock_retries))
    for attempt in range(1, attempts + 1):
        if export_dir.exists():
            shutil.rmtree(export_dir, ignore_errors=True)
        conn = None
        try:
            conn = duckdb.connect(str(source), read_only=True)
            conn.execute(f"EXPORT DATABASE {_sql_literal(export_dir)} (FORMAT PARQUET)")
            conn.close()
            conn = None
            break
        except Exception as exc:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if export_dir.exists():
                shutil.rmtree(export_dir, ignore_errors=True)
            if _is_duckdb_lock_error(exc) and attempt < attempts:
                time.sleep(lock_sleep)
                continue
            raise BackupSourceError(
                f"DuckDB EXPORT DATABASE failed: {exc}", code="duckdb_export_failed"
            ) from exc
    _relativize_duckdb_load_sql(export_dir)
    if snapshot_path.exists():
        snapshot_path.unlink()
    conn = None
    try:
        conn = duckdb.connect(str(snapshot_path))
        conn.execute(f"IMPORT DATABASE {_sql_literal(export_dir)}")
        conn.close()
        conn = None
    except Exception as exc:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if snapshot_path.exists():
            try:
                snapshot_path.unlink()
            except OSError:
                pass
        raise BackupSourceError(
            f"DuckDB IMPORT DATABASE failed: {exc}", code="duckdb_import_failed"
        ) from exc


def _duckdb_import_export(export_dir: Path, target_db: Path) -> dict[str, Any]:
    """Import an export directory into a fresh DuckDB file and describe it."""
    duckdb = _load_duckdb()
    conn = None
    try:
        conn = duckdb.connect(str(target_db))
        conn.execute(f"IMPORT DATABASE {_sql_literal(export_dir)}")
        conn.close()
        conn = None
        conn = duckdb.connect(str(target_db), read_only=True)
        try:
            return _duckdb_schema_info(conn)
        finally:
            conn.close()
            conn = None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Code/schema metadata
# ---------------------------------------------------------------------------


def _collect_code_version() -> dict[str, Any]:
    app_version = "unknown"
    try:
        data = tomllib.loads((ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8"))
        app_version = str(data.get("project", {}).get("version") or "unknown")
    except Exception:
        pass
    info: dict[str, Any] = {
        "app_version": app_version,
        "git_commit": None,
        "git_branch": None,
        "git_dirty": None,
        "python_version": platform.python_version(),
    }
    try:
        def _git(*args: str) -> str | None:
            proc = subprocess.run(
                ["git", "-C", str(ROOT_DIR), *args],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return proc.stdout.strip() if proc.returncode == 0 else None

        info["git_commit"] = _git("rev-parse", "HEAD")
        info["git_branch"] = _git("rev-parse", "--abbrev-ref", "HEAD")
        status = _git("status", "--porcelain")
        info["git_dirty"] = None if status is None else bool(status)
    except Exception:
        pass
    return info


# ---------------------------------------------------------------------------
# Backup set discovery
# ---------------------------------------------------------------------------


def _summarize_backup_set(directory: Path) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "backup_id": directory.name,
        "backup_dir": str(directory),
        "created_at": None,
        "format_version": None,
        "manifest_valid": False,
        "usable": False,
        "error": None,
        "sqlite": None,
        "duckdb": None,
        "total_rows": None,
        "size_bytes": 0,
        "_sort_ts": directory.stat().st_mtime,
    }
    try:
        entry["size_bytes"] = sum(
            item.stat().st_size for item in directory.rglob("*") if item.is_file()
        )
    except OSError:
        pass
    try:
        manifest = _read_manifest(directory)
    except BackupError as exc:
        entry["error"] = _sanitize_error(str(exc))
        return entry
    errors = _validate_manifest_basic(manifest)
    entry["backup_id"] = str(manifest.get("backup_id") or directory.name)
    entry["format_version"] = manifest.get("format_version")
    try:
        created = _parse_iso(str(manifest.get("created_at")))
    except (TypeError, ValueError):
        created = None
    if created is not None:
        entry["created_at"] = _iso(created)
        entry["_sort_ts"] = created.timestamp()
    if errors:
        entry["error"] = "; ".join(errors)
        return entry
    entry["manifest_valid"] = True
    sqlite_meta = manifest["databases"]["sqlite"]
    duck_meta = manifest["databases"]["duckdb"]
    sqlite_tables = sqlite_meta.get("tables") or {}
    duck_tables = duck_meta.get("tables") or {}
    entry["sqlite"] = {
        "file": sqlite_meta.get("file"),
        "sha256": sqlite_meta.get("sha256"),
        "size_bytes": sqlite_meta.get("size_bytes"),
        "total_rows": sqlite_meta.get("total_rows"),
        "table_count": len(sqlite_tables) if isinstance(sqlite_tables, dict) else 0,
    }
    entry["duckdb"] = {
        "status": duck_meta.get("status"),
        "file": duck_meta.get("file"),
        "total_rows": duck_meta.get("total_rows"),
        "table_count": len(duck_tables) if isinstance(duck_tables, dict) else 0,
        "size_bytes": duck_meta.get("size_bytes"),
        "reason": duck_meta.get("reason"),
    }
    sqlite_rows = int(sqlite_meta.get("total_rows") or 0)
    duck_rows = (
        int(duck_meta.get("total_rows") or 0)
        if duck_meta.get("status") == "ok"
        else 0
    )
    entry["total_rows"] = sqlite_rows + duck_rows
    usable = True
    try:
        sqlite_file = _resolve_inside(directory, str(sqlite_meta.get("file", "")))
        usable = sqlite_file.is_file()
        if usable and duck_meta.get("status") == "ok":
            duck_file = _resolve_inside(directory, str(duck_meta.get("file", "")))
            usable = duck_file.is_file()
    except BackupError:
        usable = False
    entry["usable"] = usable
    if not usable and not entry.get("error"):
        entry["error"] = "expected database file is missing from the backup set"
    return entry


def _scan_backup_sets(backups_dir: Path) -> list[dict[str, Any]]:
    if not backups_dir.exists():
        return []
    if not backups_dir.is_dir():
        raise BackupError(
            f"Backups directory is not a directory: {backups_dir}", code="invalid_backups_dir"
        )
    entries: list[dict[str, Any]] = []
    for child in backups_dir.iterdir():
        if child.is_symlink() or not child.is_dir():
            continue
        if child.name.startswith("."):
            continue
        if not (child / MANIFEST_NAME).is_file():
            continue
        try:
            entries.append(_summarize_backup_set(child))
        except OSError:
            continue
    entries.sort(key=lambda item: (item.get("_sort_ts", 0.0), item["backup_dir"]), reverse=True)
    return entries


def _public_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in entry.items() if not key.startswith("_")}


def _resolve_backup_dir(
    backup_ref: str | Path | None, backups_dir: str | Path | None
) -> Path:
    root = _resolve_backups_dir(backups_dir)
    if backup_ref is None:
        entries = _scan_backup_sets(root)
        if not entries:
            raise BackupNotFoundError(
                f"No managed backup sets found in {root}", code="backup_not_found"
            )
        return Path(entries[0]["backup_dir"])
    ref_text = str(backup_ref)
    candidate = Path(ref_text).expanduser()
    if candidate.exists():
        if not candidate.is_dir():
            raise BackupNotFoundError(
                f"Backup path is not a directory: {candidate}", code="backup_not_found"
            )
        return candidate.resolve()
    if candidate.is_absolute() or "/" in ref_text or os.sep in ref_text:
        raise BackupNotFoundError(f"Backup not found: {backup_ref}", code="backup_not_found")
    direct = root / ref_text
    if direct.is_dir():
        return direct.resolve()
    for entry in _scan_backup_sets(root):
        if entry.get("backup_id") == ref_text:
            return Path(entry["backup_dir"])
    raise BackupNotFoundError(
        f"Backup not found: {backup_ref} (looked in {root})", code="backup_not_found"
    )


# ---------------------------------------------------------------------------
# Listing / due checks
# ---------------------------------------------------------------------------


def list_backups(backups_dir: str | Path | None = None) -> dict[str, Any]:
    """List managed backup sets (newest first) without modifying anything."""
    root = _resolve_backups_dir(backups_dir)
    entries = [_public_entry(entry) for entry in _scan_backup_sets(root)]
    return {
        "ok": True,
        "backups_dir": str(root),
        "count": len(entries),
        "usable_count": sum(1 for entry in entries if entry.get("usable")),
        "latest_usable_id": next(
            (entry["backup_id"] for entry in entries if entry.get("usable")), None
        ),
        "total_size_bytes": sum(int(entry.get("size_bytes") or 0) for entry in entries),
        "backups": entries,
    }


def latest_backup(backups_dir: str | Path | None = None) -> dict[str, Any] | None:
    """Return the newest usable backup entry, or None when none exists."""
    root = _resolve_backups_dir(backups_dir)
    for entry in _scan_backup_sets(root):
        if entry.get("usable"):
            return _public_entry(entry)
    return None


def backup_due(
    backups_dir: str | Path | None = None,
    *,
    interval_hours: float = 24.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Structured due-check for the scheduler.

    A backup is due when there is no usable backup set or the newest usable set
    is at least interval_hours old.
    """
    interval = float(interval_hours)
    if interval <= 0:
        raise ValueError("interval_hours must be greater than zero")
    ref_now = _as_utc(now)
    latest = latest_backup(backups_dir)
    if latest is None:
        return {
            "due": True,
            "reason": "no_usable_backup",
            "interval_hours": interval,
            "now": _iso(ref_now),
            "last_backup_id": None,
            "last_backup_at": None,
            "age_hours": None,
            "next_due_at": None,
        }
    last_at = _parse_iso(str(latest["created_at"]))
    age_hours = (ref_now - last_at).total_seconds() / 3600.0
    next_due_at = last_at + timedelta(hours=interval)
    due = age_hours >= interval
    return {
        "due": due,
        "reason": "interval_elapsed" if due else "recent_backup",
        "interval_hours": interval,
        "now": _iso(ref_now),
        "last_backup_id": latest["backup_id"],
        "last_backup_at": _iso(last_at),
        "age_hours": round(age_hours, 3),
        "next_due_at": _iso(next_due_at),
    }


def is_backup_due(
    backups_dir: str | Path | None = None,
    *,
    interval_hours: float = 24.0,
    now: datetime | None = None,
) -> bool:
    """Convenience boolean around backup_due()."""
    return bool(backup_due(backups_dir, interval_hours=interval_hours, now=now)["due"])


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _add_check(
    checks: list[dict[str, Any]],
    errors: list[str],
    name: str,
    ok: bool,
    *,
    detail: str | None = None,
    error: str | None = None,
) -> bool:
    entry: dict[str, Any] = {"name": name, "ok": bool(ok)}
    if detail:
        entry["detail"] = detail
    if not ok:
        entry["error"] = error or detail or "check failed"
        errors.append(f"{name}: {entry['error']}")
    checks.append(entry)
    return bool(ok)


def _diff_counts(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    differences: list[str] = []
    for name in sorted(set(expected) | set(actual)):
        if expected.get(name) != actual.get(name):
            differences.append(
                f"{name}: expected {expected.get(name)!r}, got {actual.get(name)!r}"
            )
    return differences


def _verify_sqlite_section(
    backup_dir: Path,
    meta: dict[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
) -> None:
    rel = meta.get("file")
    try:
        file_path = _resolve_inside(backup_dir, str(rel))
    except BackupError as exc:
        _add_check(checks, errors, "sqlite.path", False, error=str(exc))
        return
    if not file_path.is_file():
        _add_check(checks, errors, "sqlite.file", False, error=f"missing file: {rel}")
        return
    _add_check(checks, errors, "sqlite.file", True, detail=str(rel))
    actual_size = file_path.stat().st_size
    _add_check(
        checks,
        errors,
        "sqlite.size",
        actual_size == meta.get("size_bytes"),
        detail=f"{actual_size} bytes",
        error=f"size mismatch: expected {meta.get('size_bytes')}, got {actual_size}",
    )
    actual_sha = _sha256_file(file_path)
    _add_check(
        checks,
        errors,
        "sqlite.sha256",
        actual_sha == meta.get("sha256"),
        detail=actual_sha,
        error=f"sha256 mismatch: expected {meta.get('sha256')}, got {actual_sha}",
    )
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = file_path.with_name(file_path.name + suffix)
        if sidecar.exists():
            warnings.append(
                f"Unexpected SQLite sidecar file in backup set: {sidecar.name}; "
                "the snapshot may not be self-contained"
            )
    try:
        info = _describe_sqlite_snapshot(file_path)
    except (sqlite3.Error, OSError) as exc:
        _add_check(checks, errors, "sqlite.open", False, error=_sanitize_error(str(exc)))
        return
    _add_check(
        checks,
        errors,
        "sqlite.integrity_check",
        bool(info.get("integrity_ok")),
        detail=str(info.get("integrity_check")),
        error=f"integrity_check failed: {info.get('integrity_check')}",
    )
    expected_schema = meta.get("schema_version") or {}
    actual_schema = info["schema_version"]
    _add_check(
        checks,
        errors,
        "sqlite.schema_fingerprint",
        actual_schema["schema_fingerprint"] == expected_schema.get("schema_fingerprint"),
        detail=actual_schema["schema_fingerprint"],
        error="schema fingerprint mismatch (schema differs from the manifest)",
    )
    version_ok = (
        actual_schema["user_version"] == expected_schema.get("user_version")
        and actual_schema["application_id"] == expected_schema.get("application_id")
    )
    _add_check(
        checks,
        errors,
        "sqlite.schema_version",
        version_ok,
        detail=(
            f"user_version={actual_schema['user_version']} "
            f"application_id={actual_schema['application_id']}"
        ),
        error="user_version/application_id mismatch",
    )
    expected_tables = meta.get("tables") or {}
    tables_ok = info["tables"] == expected_tables
    detail = (
        f"{len(info['tables'])} tables, {info['total_rows']} rows"
        if tables_ok
        else "; ".join(_diff_counts(expected_tables, info["tables"])[:6])
    )
    _add_check(
        checks, errors, "sqlite.row_counts", tables_ok, detail=detail, error=detail
    )
    total_ok = info["total_rows"] == meta.get("total_rows")
    _add_check(
        checks,
        errors,
        "sqlite.total_rows",
        total_ok,
        detail=f"{info['total_rows']} rows",
        error=f"expected {meta.get('total_rows')} rows, got {info['total_rows']}",
    )
    views_ok = list(info.get("views") or []) == list(meta.get("views") or [])
    _add_check(
        checks,
        errors,
        "sqlite.views",
        views_ok,
        detail=f"{len(info.get('views') or [])} views",
        error="view list mismatch",
    )


def _verify_duckdb_export_reimport(
    export_dir: Path,
    meta: dict[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    with tempfile.TemporaryDirectory(prefix="projukti-backup-verify-") as tmp_dir:
        target_db = Path(tmp_dir) / "verify.duckdb"
        try:
            info = _duckdb_import_export(export_dir, target_db)
        except Exception as exc:
            _add_check(
                checks,
                errors,
                "duckdb.export_reimport",
                False,
                error=_sanitize_error(str(exc)),
            )
            return
    expected_tables = meta.get("tables") or {}
    expected_schema = meta.get("schema_version") or {}
    problems: list[str] = []
    if info["tables"] != expected_tables:
        problems.extend(_diff_counts(expected_tables, info["tables"])[:5])
    if (
        info["schema_version"]["schema_fingerprint"]
        != expected_schema.get("schema_fingerprint")
    ):
        problems.append("schema fingerprint differs from manifest")
    detail = (
        f"{len(info['tables'])} tables, {info['total_rows']} rows imported from export"
        if not problems
        else "; ".join(problems)
    )
    _add_check(
        checks,
        errors,
        "duckdb.export_reimport",
        not problems,
        detail=detail,
        error=detail,
    )


def _verify_duckdb_section(
    backup_dir: Path,
    meta: dict[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
    *,
    verify_export: bool,
) -> None:
    if meta.get("status") == "skipped":
        _add_check(
            checks,
            errors,
            "duckdb.skipped",
            True,
            detail=f"skipped ({meta.get('reason', 'unknown')})",
        )
        return
    rel = meta.get("file")
    try:
        file_path = _resolve_inside(backup_dir, str(rel))
    except BackupError as exc:
        _add_check(checks, errors, "duckdb.path", False, error=str(exc))
        return
    if not file_path.is_file():
        _add_check(checks, errors, "duckdb.file", False, error=f"missing file: {rel}")
        return
    _add_check(checks, errors, "duckdb.file", True, detail=str(rel))
    actual_size = file_path.stat().st_size
    _add_check(
        checks,
        errors,
        "duckdb.size",
        actual_size == meta.get("size_bytes"),
        detail=f"{actual_size} bytes",
        error=f"size mismatch: expected {meta.get('size_bytes')}, got {actual_size}",
    )
    actual_sha = _sha256_file(file_path)
    _add_check(
        checks,
        errors,
        "duckdb.sha256",
        actual_sha == meta.get("sha256"),
        detail=actual_sha,
        error=f"sha256 mismatch: expected {meta.get('sha256')}, got {actual_sha}",
    )
    info: dict[str, Any] | None = None
    try:
        info = _describe_duckdb_snapshot(file_path)
    except ImportError:
        warnings.append(
            "duckdb module unavailable; DuckDB snapshot content checks skipped "
            "(file checksums were still verified)"
        )
        _add_check(
            checks,
            errors,
            "duckdb.content_checks",
            True,
            detail="skipped: duckdb module unavailable",
        )
    except Exception as exc:
        _add_check(checks, errors, "duckdb.open", False, error=_sanitize_error(str(exc)))
    if info is not None:
        expected_tables = meta.get("tables") or {}
        tables_ok = info["tables"] == expected_tables
        detail = (
            f"{len(info['tables'])} tables, {info['total_rows']} rows"
            if tables_ok
            else "; ".join(_diff_counts(expected_tables, info["tables"])[:6])
        )
        _add_check(
            checks, errors, "duckdb.row_counts", tables_ok, detail=detail, error=detail
        )
        total_ok = info["total_rows"] == meta.get("total_rows")
        _add_check(
            checks,
            errors,
            "duckdb.total_rows",
            total_ok,
            detail=f"{info['total_rows']} rows",
            error=f"expected {meta.get('total_rows')} rows, got {info['total_rows']}",
        )
        expected_schema = meta.get("schema_version") or {}
        fp_ok = (
            info["schema_version"]["schema_fingerprint"]
            == expected_schema.get("schema_fingerprint")
        )
        _add_check(
            checks,
            errors,
            "duckdb.schema_fingerprint",
            fp_ok,
            detail=info["schema_version"]["schema_fingerprint"],
            error="schema fingerprint mismatch (schema differs from the manifest)",
        )
        views_ok = list(info.get("views") or []) == list(meta.get("views") or [])
        _add_check(
            checks,
            errors,
            "duckdb.views",
            views_ok,
            detail=f"{len(info.get('views') or [])} views",
            error="view list mismatch",
        )
    export_rel = meta.get("export_dir") or DUCKDB_EXPORT_DIR_NAME
    try:
        export_dir = _resolve_inside(backup_dir, str(export_rel))
    except BackupError as exc:
        _add_check(checks, errors, "duckdb.export_dir", False, error=str(exc))
        return
    if not export_dir.is_dir():
        _add_check(
            checks,
            errors,
            "duckdb.export_dir",
            False,
            error=f"export directory missing: {export_rel}",
        )
        return
    _add_check(checks, errors, "duckdb.export_dir", True, detail=str(export_rel))
    export_files = meta.get("export_files")
    problems: list[str] = []
    verified_files = 0
    if not isinstance(export_files, list) or not export_files:
        problems.append("manifest has no export_files list")
    else:
        for record in export_files:
            if not isinstance(record, dict):
                problems.append("invalid export_files entry")
                continue
            try:
                export_file = _resolve_inside(backup_dir, str(record.get("path", "")))
            except BackupError as exc:
                problems.append(str(exc))
                continue
            if not export_file.is_file():
                problems.append(f"missing {record.get('path')}")
                continue
            size_ok = export_file.stat().st_size == record.get("size_bytes")
            sha_ok = _sha256_file(export_file) == record.get("sha256")
            if not (size_ok and sha_ok):
                problems.append(f"checksum/size mismatch for {record.get('path')}")
            verified_files += 1
    _add_check(
        checks,
        errors,
        "duckdb.export_checksums",
        not problems,
        detail=(
            f"{verified_files} files verified"
            if not problems
            else "; ".join(problems[:6])
        ),
        error="; ".join(problems[:6]) if problems else None,
    )
    if not verify_export:
        return
    if problems:
        _add_check(
            checks,
            errors,
            "duckdb.export_reimport",
            False,
            error="skipped because export file checks failed",
        )
        return
    try:
        _verify_duckdb_export_reimport(export_dir, meta, checks, errors)
    except ImportError:
        warnings.append("duckdb module unavailable; export re-import check skipped")
        _add_check(
            checks,
            errors,
            "duckdb.export_reimport",
            True,
            detail="skipped: duckdb module unavailable",
        )


def verify_backup(
    backup_ref: str | Path | None = None,
    backups_dir: str | Path | None = None,
    *,
    verify_export: bool = True,
) -> dict[str, Any]:
    """Verify one backup set: manifest, checksums, integrity, schema and row counts.

    backup_ref may be a backup id, a directory path, or None (newest set).
    Returns a structured result with ok=False instead of raising when the set is
    corrupt or incomplete; raises BackupNotFoundError only when it cannot be located.
    """
    started = time.monotonic()
    backup_dir = _resolve_backup_dir(backup_ref, backups_dir)
    result: dict[str, Any] = {
        "ok": False,
        "backup_id": backup_dir.name,
        "backup_dir": str(backup_dir),
        "verified_at": _iso(_utcnow()),
        "checks": [],
        "errors": [],
        "warnings": [],
        "manifest_summary": None,
        "duration_sec": None,
    }
    checks: list[dict[str, Any]] = result["checks"]
    errors: list[str] = result["errors"]
    warnings: list[str] = result["warnings"]
    try:
        manifest = _read_manifest(backup_dir)
    except BackupError as exc:
        _add_check(checks, errors, "manifest.readable", False, error=str(exc))
        result["duration_sec"] = round(time.monotonic() - started, 3)
        return result
    result["backup_id"] = str(manifest.get("backup_id") or backup_dir.name)
    basic_errors = _validate_manifest_basic(manifest)
    if not _add_check(
        checks,
        errors,
        "manifest.structure",
        not basic_errors,
        detail=(
            f"format_version={manifest.get('format_version')}"
            if not basic_errors
            else "; ".join(basic_errors[:6])
        ),
        error="; ".join(basic_errors[:6]),
    ):
        result["duration_sec"] = round(time.monotonic() - started, 3)
        return result
    sqlite_meta = manifest["databases"]["sqlite"]
    duck_meta = manifest["databases"]["duckdb"]
    result["manifest_summary"] = {
        "format_version": manifest.get("format_version"),
        "backup_id": manifest.get("backup_id"),
        "created_at": manifest.get("created_at"),
        "code_version": manifest.get("code_version"),
        "sqlite": {
            "tables": len(sqlite_meta.get("tables") or {}),
            "total_rows": sqlite_meta.get("total_rows"),
        },
        "duckdb": {
            "status": duck_meta.get("status"),
            "tables": len(duck_meta.get("tables") or {}),
            "total_rows": duck_meta.get("total_rows"),
            "reason": duck_meta.get("reason"),
        },
    }
    _verify_sqlite_section(backup_dir, sqlite_meta, checks, errors, warnings)
    _verify_duckdb_section(
        backup_dir, duck_meta, checks, errors, warnings, verify_export=verify_export
    )
    schema_versions = manifest.get("schema_versions")
    if isinstance(schema_versions, dict):
        problems: list[str] = []
        if (
            "sqlite" in schema_versions
            and schema_versions.get("sqlite") != sqlite_meta.get("schema_version")
        ):
            problems.append("schema_versions.sqlite differs from databases.sqlite.schema_version")
        if (
            duck_meta.get("status") == "ok"
            and "duckdb" in schema_versions
            and schema_versions.get("duckdb") != duck_meta.get("schema_version")
        ):
            problems.append("schema_versions.duckdb differs from databases.duckdb.schema_version")
        _add_check(
            checks,
            errors,
            "manifest.schema_versions",
            not problems,
            detail="matches per-database schema versions" if not problems else "; ".join(problems),
            error="; ".join(problems),
        )
    result["ok"] = not errors
    result["duration_sec"] = round(time.monotonic() - started, 3)
    return result


# ---------------------------------------------------------------------------
# Retention / pruning
# ---------------------------------------------------------------------------


def _validate_retention(keep: int, keep_days: float) -> None:
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
        raise BackupError(
            f"keep must be a non-negative integer (0 disables the count limit); got {keep!r}",
            code="invalid_retention",
        )
    if isinstance(keep_days, bool) or not isinstance(keep_days, (int, float)) or keep_days < 0:
        raise BackupError(
            f"keep_days must be non-negative (0 disables the age limit); got {keep_days!r}",
            code="invalid_retention",
        )


def prune_backups(
    backups_dir: str | Path | None = None,
    *,
    keep: int = DEFAULT_KEEP,
    keep_days: float = DEFAULT_KEEP_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
    protect: Iterable[str] = (),
) -> dict[str, Any]:
    """Apply retention to managed, usable backup sets.

    A usable set is pruned when it is older than the newest @keep sets OR older
    than @keep_days days (whichever applies). The newest usable set is never pruned.
    keep=0 disables the count limit; keep_days=0 disables the age limit.
    Unusable/corrupt sets and legacy/foreign files are never deleted automatically.
    """
    _validate_retention(keep, keep_days)
    root = _resolve_backups_dir(backups_dir)
    ref_now = _as_utc(now)
    result: dict[str, Any] = {
        "ok": True,
        "backups_dir": str(root),
        "policy": {"keep": int(keep), "keep_days": float(keep_days)},
        "dry_run": bool(dry_run),
        "pruned": [],
        "kept": [],
        "protected": [],
        "skipped": [],
        "stale_staging": [],
        "pruned_bytes": 0,
        "errors": [],
        "warnings": [],
    }
    if not root.exists():
        return result
    if not root.is_dir():
        raise BackupError(
            f"Backups directory is not a directory: {root}", code="invalid_backups_dir"
        )
    entries = _scan_backup_sets(root)
    usable = [entry for entry in entries if entry.get("usable")]
    protect_ids = {str(item) for item in (protect or ())}
    usable_ids = {entry["backup_id"] for entry in usable}
    for entry in entries:
        if entry["backup_id"] not in usable_ids:
            result["skipped"].append(
                {
                    "backup_id": entry["backup_id"],
                    "reason": entry.get("error") or "set is not usable; left untouched for inspection",
                }
            )
    if not usable:
        if entries:
            result["warnings"].append(
                "No usable backups found; retention skipped (nothing was deleted)"
            )
        return result
    count_limit_enabled = keep > 0
    age_limit_enabled = keep_days > 0
    for rank, entry in enumerate(usable):
        backup_id = entry["backup_id"]
        keep_this = (
            rank == 0
            or backup_id in protect_ids
            or not (count_limit_enabled or age_limit_enabled)
        )
        age_days = 0.0
        if not keep_this:
            try:
                created_at = _parse_iso(str(entry["created_at"]))
            except (TypeError, ValueError):
                created_at = datetime.fromtimestamp(
                    Path(entry["backup_dir"]).stat().st_mtime, tz=UTC
                )
            age_days = (ref_now - created_at).total_seconds() / 86400.0
            beyond_count = count_limit_enabled and rank >= keep
            beyond_age = age_limit_enabled and age_days > keep_days
            keep_this = not (beyond_count or beyond_age)
        if keep_this:
            result["kept"].append(backup_id)
            if rank == 0 or backup_id in protect_ids:
                result["protected"].append(backup_id)
            continue
        set_dir = Path(entry["backup_dir"])
        try:
            if set_dir.is_symlink() or set_dir.resolve().parent != root:
                raise OSError(f"refusing to delete suspicious path: {set_dir}")
        except OSError as exc:
            result["errors"].append(f"{backup_id}: {exc}")
            result["ok"] = False
            result["kept"].append(backup_id)
            continue
        if dry_run:
            result["pruned"].append(backup_id)
            result["pruned_bytes"] += int(entry.get("size_bytes") or 0)
            continue
        try:
            shutil.rmtree(set_dir)
        except OSError as exc:
            result["errors"].append(f"{backup_id}: {_sanitize_error(str(exc))}")
            result["ok"] = False
            result["kept"].append(backup_id)
            continue
        result["pruned"].append(backup_id)
        result["pruned_bytes"] += int(entry.get("size_bytes") or 0)
    # Stale staging directories from crashed runs (never active ones).
    now_ts = ref_now.timestamp()
    for child in root.iterdir():
        if not child.name.startswith(".staging-") or child.is_symlink() or not child.is_dir():
            continue
        try:
            age_hours = (now_ts - child.stat().st_mtime) / 3600.0
        except OSError:
            continue
        if age_hours <= STALE_STAGING_AGE_HOURS:
            continue
        result["stale_staging"].append(child.name)
        if not dry_run:
            try:
                shutil.rmtree(child)
            except OSError as exc:
                result["warnings"].append(
                    f"Could not remove stale staging directory {child.name}: "
                    f"{_sanitize_error(str(exc))}"
                )
    return result


# ---------------------------------------------------------------------------
# Settings status recording (best effort; for the Automation Health UI)
# ---------------------------------------------------------------------------


def _upsert_settings(db_path: Path, updates: dict[str, str]) -> dict[str, Any]:
    if not db_path.is_file():
        return {"recorded": False, "error": "SQLite database not found"}
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        conn.execute("PRAGMA busy_timeout = 5000")
        has_settings = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'settings'"
        ).fetchone()
        if not has_settings:
            return {"recorded": False, "error": "settings table not found"}
        updated_at = _iso(_utcnow())
        for key, value in updates.items():
            conn.execute(
                """
                INSERT INTO settings (key, value, is_secret, updated_at)
                VALUES (?, ?, 0, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    is_secret = 0,
                    updated_at = excluded.updated_at
                """,
                (key, value, updated_at),
            )
        conn.commit()
        return {"recorded": True, "keys": sorted(updates)}
    except sqlite3.Error as exc:
        return {"recorded": False, "error": _sanitize_error(str(exc))}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _record_run_status(
    db_path: Path,
    *,
    ok: bool,
    now_dt: datetime,
    duration_sec: float,
    result: dict[str, Any] | None = None,
    error: str = "",
) -> dict[str, Any]:
    now_text = _iso(now_dt)
    if ok and result is not None:
        summary = result.get("summary") or {}
        updates = {
            "BACKUP_LAST_STATUS": "success",
            "BACKUP_LAST_RUN_AT": now_text,
            "BACKUP_LAST_SUCCESS_AT": now_text,
            "BACKUP_LAST_BACKUP_ID": str(result.get("backup_id") or ""),
            "BACKUP_LAST_DUCKDB_STATUS": str(summary.get("duckdb_status") or "skipped"),
            "BACKUP_LAST_DURATION_SEC": f"{duration_sec:.3f}",
            "BACKUP_LAST_ERROR": "",
            "BACKUP_LAST_BACKUP_DIR": str(result.get("backup_dir") or ""),
        }
    else:
        # Keep last-success fields (id, dir, success time) intact for comparison.
        updates = {
            "BACKUP_LAST_STATUS": "failed",
            "BACKUP_LAST_RUN_AT": now_text,
            "BACKUP_LAST_DUCKDB_STATUS": "error",
            "BACKUP_LAST_DURATION_SEC": f"{duration_sec:.3f}",
            "BACKUP_LAST_ERROR": _sanitize_error(error or "backup failed", limit=300),
        }
    return _upsert_settings(db_path, updates)


# ---------------------------------------------------------------------------
# Create backup
# ---------------------------------------------------------------------------


def _allocate_backup_id(root: Path, created: datetime) -> str:
    base = created.strftime("%Y%m%d_%H%M%S")
    candidate = base
    suffix = 2
    while (root / candidate).exists():
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


def create_backup(
    db_path: str | Path | None = None,
    duckdb_path: str | Path | None = None,
    backups_dir: str | Path | None = None,
    *,
    keep: int = DEFAULT_KEEP,
    keep_days: float = DEFAULT_KEEP_DAYS,
    prune: bool = True,
    include_duckdb: bool = True,
    now: datetime | None = None,
    verify: bool = True,
    lock_retries: int = DUCKDB_LOCK_RETRIES,
) -> dict[str, Any]:
    """Create and verify a timestamped backup set.

    Raises BackupError on failure (nothing is published; earlier sets remain).
    run_backup() is the never-raising scheduler wrapper around this function.
    """
    started = time.monotonic()
    _validate_retention(keep, keep_days)
    created = _as_utc(now)
    db = _resolve_db_path(db_path)
    if not db.exists():
        raise BackupSourceError(
            f"SQLite database not found: {db}", code="sqlite_missing"
        )
    if not db.is_file():
        raise BackupSourceError(
            f"SQLite database path is not a file: {db}", code="sqlite_not_file"
        )
    duck = _resolve_duckdb_path(duckdb_path)
    root = _resolve_backups_dir(backups_dir)
    if root.exists() and not root.is_dir():
        raise BackupError(
            f"Backups path is not a directory: {root}", code="invalid_backups_dir"
        )
    reserved_names = {MANIFEST_NAME, DUCKDB_EXPORT_DIR_NAME}
    if db.name in reserved_names:
        raise BackupSourceError(
            f"SQLite filename {db.name!r} conflicts with backup metadata", code="filename_conflict"
        )
    duck_mode: str
    duck_warning: str | None = None
    if not include_duckdb:
        duck_mode = "disabled"
    elif duck.exists():
        if not duck.is_file():
            raise BackupSourceError(
                f"DuckDB path is not a file: {duck}", code="duckdb_not_file"
            )
        try:
            _load_duckdb()
        except ImportError:
            duck_mode = "module_unavailable"
        else:
            duck_mode = "snapshot"
            if duck.name == db.name:
                raise BackupSourceError(
                    f"SQLite and DuckDB files share the name {duck.name!r}; "
                    "a restore would overwrite one with the other",
                    code="filename_conflict",
                )
            if duck.name in reserved_names:
                raise BackupSourceError(
                    f"DuckDB filename {duck.name!r} conflicts with backup metadata",
                    code="filename_conflict",
                )
    else:
        duck_mode = "missing"
    if duck_mode == "module_unavailable":
        duck_warning = "DuckDB Python module is unavailable; backup contains SQLite only."
        duck_mode = "skipped"
    elif duck_mode == "disabled":
        duck_warning = "DuckDB snapshot disabled by caller; backup contains SQLite only."
    elif duck_mode == "missing":
        duck_warning = (
            f"DuckDB database not found at {duck}; this backup contains SQLite only."
        )
        duck_mode = "skipped"

    backups_root_existed = root.exists()
    try:
        root.mkdir(parents=True, exist_ok=True)
        if not backups_root_existed:
            try:
                os.chmod(root, 0o700)
            except OSError:
                pass
    except OSError as exc:
        raise BackupError(
            f"Could not create backups directory {root}: {exc}", code="backups_dir_unwritable"
        ) from exc

    backup_id = _allocate_backup_id(root, created)
    final_dir = root / backup_id
    stage_dir = root / f".staging-{backup_id}-{uuid.uuid4().hex[:8]}"
    try:
        stage_dir.mkdir(mode=0o700, exist_ok=False)
    except OSError as exc:
        raise BackupError(
            f"Could not create staging directory in {root}: {exc}",
            code="backups_dir_unwritable",
        ) from exc
    warnings: list[str] = []
    if duck_warning:
        warnings.append(duck_warning)
    stage_published = False
    try:
        # ---- SQLite online backup ----
        sqlite_dest = stage_dir / db.name
        _sqlite_backup(db, sqlite_dest)
        _fsync_file(sqlite_dest)
        sqlite_info = _describe_sqlite_snapshot(sqlite_dest)
        if not sqlite_info.get("integrity_ok"):
            raise BackupSourceError(
                "SQLite backup failed integrity_check: "
                + str(sqlite_info.get("integrity_check")),
                code="sqlite_corrupt",
            )
        sqlite_meta: dict[str, Any] = {
            "status": "ok",
            "file": sqlite_dest.name,
            "source_path": str(db),
            "method": "sqlite3.Connection.backup online backup API (pages=256)",
            "size_bytes": sqlite_dest.stat().st_size,
            "sha256": _sha256_file(sqlite_dest),
            "journal_mode": sqlite_info.get("journal_mode", "delete"),
            "sqlite_library_version": sqlite_info.get(
                "sqlite_library_version", sqlite3.sqlite_version
            ),
            "schema_version": sqlite_info["schema_version"],
            "tables": sqlite_info["tables"],
            "views": sqlite_info["views"],
            "total_rows": sqlite_info["total_rows"],
            "integrity_check": sqlite_info["integrity_check"],
        }

        # ---- DuckDB snapshot ----
        if duck_mode == "snapshot":
            export_dir = stage_dir / DUCKDB_EXPORT_DIR_NAME
            duck_dest = stage_dir / duck.name
            _duckdb_snapshot(duck, export_dir, duck_dest, lock_retries=lock_retries)
            _fsync_file(duck_dest)
            duck_info = _describe_duckdb_snapshot(duck_dest)
            export_files = [
                _file_record(path, relative_to=stage_dir)
                for path in sorted(export_dir.rglob("*"))
                if path.is_file()
            ]
            if not export_files:
                raise BackupSourceError(
                    "DuckDB EXPORT DATABASE produced no files", code="duckdb_export_empty"
                )
            duck_meta: dict[str, Any] = {
                "status": "ok",
                "file": duck_dest.name,
                "source_path": str(duck),
                "method": "read-only EXPORT DATABASE (PARQUET) -> IMPORT DATABASE snapshot",
                "size_bytes": duck_dest.stat().st_size,
                "sha256": _sha256_file(duck_dest),
                "library_version": duck_info.get("library_version", "unknown"),
                "schema_version": duck_info["schema_version"],
                "tables": duck_info["tables"],
                "views": duck_info["views"],
                "total_rows": duck_info["total_rows"],
                "export_dir": DUCKDB_EXPORT_DIR_NAME,
                "export_files": export_files,
            }
        else:
            duck_meta = {
                "status": "skipped",
                "reason": duck_mode,
                "source_path": str(duck),
            }
            if duck_warning:
                duck_meta["message"] = duck_warning

        schema_versions: dict[str, Any] = {
            "sqlite": sqlite_meta["schema_version"],
            "duckdb": duck_meta.get("schema_version") if duck_meta["status"] == "ok" else None,
        }
        sqlite_rows = int(sqlite_meta.get("total_rows") or 0)
        duck_rows = (
            int(duck_meta.get("total_rows") or 0) if duck_meta["status"] == "ok" else 0
        )
        manifest: dict[str, Any] = {
            "format_version": BACKUP_FORMAT_VERSION,
            "generator": GENERATOR,
            "backup_id": backup_id,
            "created_at": _iso(created),
            "code_version": _collect_code_version(),
            "schema_versions": schema_versions,
            "databases": {"sqlite": sqlite_meta, "duckdb": duck_meta},
            "totals": {
                "sqlite_rows": sqlite_rows,
                "duckdb_rows": duck_rows,
                "size_bytes": int(sqlite_meta.get("size_bytes") or 0)
                + int(duck_meta.get("size_bytes") or 0),
            },
            "retention": {
                "keep": int(keep),
                "keep_days": float(keep_days),
                "auto_prune": bool(prune),
            },
        }
        _write_json_atomic(stage_dir / MANIFEST_NAME, manifest)
        _harden_tree(stage_dir)
        for item in (stage_dir / MANIFEST_NAME, *stage_dir.iterdir()):
            if item.is_file():
                _fsync_file(item)
        _fsync_dir(stage_dir)

        verify_run: dict[str, Any] | None = None
        if verify:
            verify_run = verify_backup(stage_dir, verify_export=True)
            if not verify_run.get("ok"):
                raise BackupVerificationError(
                    "Internal verification failed before publishing: "
                    + "; ".join(verify_run.get("errors", [])[:3]),
                    code="internal_verification_failed",
                    details={"errors": verify_run.get("errors", [])[:20]},
                )
        try:
            os.rename(stage_dir, final_dir)
        except OSError as exc:
            raise BackupError(
                f"Could not atomically publish backup set {backup_id}: {exc}",
                code="publish_failed",
            ) from exc
        stage_published = True
        _fsync_dir(root)
        if verify_run is not None:
            verify_run["backup_dir"] = str(final_dir)
        retention_result: dict[str, Any] | None = None
        if prune and (keep > 0 or keep_days > 0):
            try:
                retention_result = prune_backups(
                    root,
                    keep=keep,
                    keep_days=keep_days,
                    now=created,
                    protect={backup_id},
                )
            except Exception as exc:
                retention_result = {
                    "ok": False,
                    "error": _sanitize_error(str(exc)),
                    "pruned": [],
                    "kept": [],
                }
                warnings.append(
                    f"Retention prune failed: {_sanitize_error(str(exc), limit=200)}"
                )
            else:
                warnings.extend(retention_result.get("warnings") or [])
                if not retention_result.get("ok"):
                    warnings.append(
                        "Retention prune reported errors: "
                        + "; ".join(retention_result.get("errors") or [])[:200]
                    )
        duration_sec = round(time.monotonic() - started, 3)
        return {
            "ok": True,
            "backup_id": backup_id,
            "backup_dir": str(final_dir),
            "created_at": manifest["created_at"],
            "manifest_path": str(final_dir / MANIFEST_NAME),
            "summary": {
                "sqlite": {
                    "file": sqlite_meta["file"],
                    "tables": len(sqlite_meta["tables"]),
                    "total_rows": sqlite_meta["total_rows"],
                    "size_bytes": sqlite_meta["size_bytes"],
                },
                "duckdb": {
                    "status": duck_meta["status"],
                    "file": duck_meta.get("file"),
                    "tables": len(duck_meta.get("tables") or {}),
                    "total_rows": duck_meta.get("total_rows"),
                    "size_bytes": duck_meta.get("size_bytes"),
                    "reason": duck_meta.get("reason"),
                },
                "duckdb_status": duck_meta["status"],
                "total_size_bytes": manifest["totals"]["size_bytes"],
            },
            "manifest": manifest,
            "verification": verify_run,
            "retention": retention_result,
            "warnings": warnings,
            "duration_sec": duration_sec,
        }
    except BackupError:
        if not stage_published and stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    except Exception as exc:
        if not stage_published and stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise BackupError(f"Backup failed: {exc}", code="backup_failed") from exc


def _safe_resolve_for_status(db_path: str | Path | None) -> Path:
    try:
        return _resolve_db_path(db_path)
    except Exception:
        return DEFAULT_DB_PATH


def run_backup(
    db_path: str | Path | None = None,
    duckdb_path: str | Path | None = None,
    backups_dir: str | Path | None = None,
    *,
    keep: int = DEFAULT_KEEP,
    keep_days: float = DEFAULT_KEEP_DAYS,
    prune: bool = True,
    include_duckdb: bool = True,
    verify: bool = True,
    now: datetime | None = None,
    record_status: bool = True,
    lock_retries: int = DUCKDB_LOCK_RETRIES,
) -> dict[str, Any]:
    """Scheduler-safe backup entry point: never raises, always returns JSON-safe dict.

    On success it creates + verifies the set, applies retention, then best-effort
    writes BACKUP_LAST_* rows into the live SQLite settings table (for the health UI).
    On failure the previously recorded success fields are preserved.
    """
    started = time.monotonic()
    ref_now = _as_utc(now)
    db_for_status = _safe_resolve_for_status(db_path)
    try:
        result = create_backup(
            db_path=db_path,
            duckdb_path=duckdb_path,
            backups_dir=backups_dir,
            keep=keep,
            keep_days=keep_days,
            prune=prune,
            include_duckdb=include_duckdb,
            now=ref_now,
            verify=verify,
            lock_retries=lock_retries,
        )
    except Exception as exc:
        duration_sec = round(time.monotonic() - started, 3)
        error_code = exc.code if isinstance(exc, BackupError) else "unexpected_error"
        payload: dict[str, Any] = {
            "ok": False,
            "error": _sanitize_error(str(exc)),
            "error_code": error_code,
            "created_at": _iso(ref_now),
            "duration_sec": duration_sec,
            "warnings": [],
        }
        if isinstance(exc, BackupError) and exc.details is not None:
            payload["details"] = exc.details
        if record_status:
            payload["status_recorded"] = _record_run_status(
                db_for_status,
                ok=False,
                now_dt=ref_now,
                duration_sec=duration_sec,
                error=str(exc),
            )
        return payload
    duration_sec = round(time.monotonic() - started, 3)
    result["duration_sec"] = duration_sec
    if record_status:
        try:
            status_result = _record_run_status(
                db_for_status,
                ok=True,
                now_dt=ref_now,
                duration_sec=duration_sec,
                result=result,
            )
        except Exception as exc:  # pragma: no cover - _record_run_status is defensive
            status_result = {"recorded": False, "error": _sanitize_error(str(exc))}
        result["status_recorded"] = status_result
        if not status_result.get("recorded"):
            result.setdefault("warnings", []).append(
                "Backup status not recorded in SQLite settings: "
                + str(status_result.get("error") or "unknown error")
            )
    return result


def run_backup_if_due(
    db_path: str | Path | None = None,
    duckdb_path: str | Path | None = None,
    backups_dir: str | Path | None = None,
    *,
    interval_hours: float = 24.0,
    keep: int = DEFAULT_KEEP,
    keep_days: float = DEFAULT_KEEP_DAYS,
    prune: bool = True,
    include_duckdb: bool = True,
    verify: bool = True,
    now: datetime | None = None,
    record_status: bool = True,
    lock_retries: int = DUCKDB_LOCK_RETRIES,
) -> dict[str, Any]:
    """Due-check helper: run_backup() only when no sufficiently recent backup exists.

    Useful for an APScheduler job that may fire more often than the backup interval
    or after a restart. Returns {"ok": True, "ran": False, "due": False, ...} when
    skipped, otherwise the run_backup() result plus ran=True and the due_check.
    """
    ref_now = _as_utc(now)
    due_check = backup_due(backups_dir, interval_hours=interval_hours, now=ref_now)
    if not due_check["due"]:
        return {
            "ok": True,
            "ran": False,
            "due": False,
            "due_check": due_check,
            "backup": None,
        }
    result = run_backup(
        db_path=db_path,
        duckdb_path=duckdb_path,
        backups_dir=backups_dir,
        keep=keep,
        keep_days=keep_days,
        prune=prune,
        include_duckdb=include_duckdb,
        verify=verify,
        now=ref_now,
        record_status=record_status,
        lock_retries=lock_retries,
    )
    result["ran"] = True
    result["due"] = True
    result["due_check"] = due_check
    return result


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


def _guard_restore_target(
    target: Path, live_paths: Sequence[Path], backup_dir: Path
) -> None:
    target_res = target.resolve()
    for live in live_paths:
        live_res = Path(live).expanduser().resolve()
        live_dir = live_res.parent
        overlaps = (
            target_res == live_res
            or target_res == live_dir
            or live_dir in target_res.parents
            or target_res in live_res.parents
        )
        if overlaps:
            raise BackupTargetError(
                f"Refusing to restore into {target_res}: it overlaps the live database "
                f"location ({live_res}). Restore to a new empty directory outside db/ and "
                "only copy files into place manually after stopping services.",
                code="target_overlaps_live",
                details={"target_dir": str(target_res), "live_path": str(live_res)},
            )
    backup_res = backup_dir.resolve()
    if (
        target_res == backup_res
        or target_res in backup_res.parents
        or backup_res in target_res.parents
    ):
        raise BackupTargetError(
            f"Refusing to restore into {target_res}: it overlaps the backup set/source "
            f"directory ({backup_res}).",
            code="target_overlaps_backup",
            details={"target_dir": str(target_res), "backup_dir": str(backup_res)},
        )


def restore_backup(
    backup_ref: str | Path | None = None,
    target_dir: str | Path | None = None,
    backups_dir: str | Path | None = None,
    *,
    db_path: str | Path | None = None,
    duckdb_path: str | Path | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    """Restore a verified backup into a NEW or EMPTY target directory.

    Safety guarantees:
    * never writes to the live SQLite/DuckDB paths (targets overlapping db/ are refused);
    * never overwrites existing files or a non-empty target directory;
    * copies into a sibling staging directory, re-validates the copies (checksum,
      integrity, row counts, schema) and only then atomically renames into place;
    * backup sets are verified before any file is copied (unless verify=False);
    * even after restore, copying the files over the live DB is a manual operator step.
    """
    started = time.monotonic()
    if target_dir is None or str(target_dir).strip() == "":
        raise BackupTargetError(
            "target_dir is required for restore", code="target_required"
        )
    backup_dir = _resolve_backup_dir(backup_ref, backups_dir)
    manifest = _read_manifest(backup_dir)
    basic_errors = _validate_manifest_basic(manifest)
    if basic_errors:
        raise BackupVerificationError(
            "Invalid backup manifest: " + "; ".join(basic_errors[:6]),
            code="manifest_invalid",
            details={"errors": basic_errors},
        )
    pre_verify: dict[str, Any] | None = None
    if verify:
        pre_verify = verify_backup(backup_dir, verify_export=False)
        if not pre_verify.get("ok"):
            raise BackupVerificationError(
                "Backup verification failed; refusing to restore: "
                + "; ".join(pre_verify.get("errors", [])[:3]),
                code="verification_failed",
                details={"errors": pre_verify.get("errors", [])[:20]},
            )
    sqlite_meta = manifest["databases"]["sqlite"]
    duck_meta = manifest["databases"]["duckdb"]
    sqlite_name = Path(str(sqlite_meta["file"])).name
    if not sqlite_name or sqlite_name in {MANIFEST_NAME, DUCKDB_EXPORT_DIR_NAME}:
        raise BackupVerificationError(
            f"Invalid SQLite filename in manifest: {sqlite_meta['file']!r}",
            code="manifest_invalid",
        )
    sqlite_src = _resolve_inside(backup_dir, str(sqlite_meta["file"]))
    if not sqlite_src.is_file():
        raise BackupVerificationError(
            f"SQLite backup file is missing: {sqlite_meta['file']}",
            code="verification_failed",
        )
    duck_src: Path | None = None
    duck_name: str | None = None
    if duck_meta.get("status") == "ok":
        duck_name = Path(str(duck_meta["file"])).name
        if not duck_name or duck_name in {MANIFEST_NAME, DUCKDB_EXPORT_DIR_NAME}:
            raise BackupVerificationError(
                f"Invalid DuckDB filename in manifest: {duck_meta['file']!r}",
                code="manifest_invalid",
            )
        if duck_name == sqlite_name:
            raise BackupVerificationError(
                f"SQLite and DuckDB restore filenames collide: {sqlite_name!r}",
                code="manifest_invalid",
            )
        duck_src = _resolve_inside(backup_dir, str(duck_meta["file"]))
        if not duck_src.is_file():
            raise BackupVerificationError(
                f"DuckDB backup file is missing: {duck_meta['file']}",
                code="verification_failed",
            )
    target = Path(target_dir).expanduser().resolve()
    live_paths = [_resolve_db_path(db_path), _resolve_duckdb_path(duckdb_path)]
    _guard_restore_target(target, live_paths, backup_dir)
    if target.exists():
        if target.is_symlink() or not target.is_dir():
            raise BackupTargetError(
                f"target_dir exists and is not a plain directory: {target}",
                code="target_not_directory",
            )
        try:
            occupied = next(target.iterdir(), None) is not None
        except OSError as exc:
            raise BackupTargetError(
                f"Could not inspect target_dir {target}: {exc}", code="target_unwritable"
            ) from exc
        if occupied:
            raise BackupTargetError(
                f"target_dir is not empty: {target}. Choose a new or empty directory; "
                "existing data is never overwritten.",
                code="target_not_empty",
            )
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupTargetError(
            f"Could not create parent of target_dir {target}: {exc}",
            code="target_unwritable",
        ) from exc
    staging = target.parent / f".restore-{manifest.get('backup_id', 'backup')}-{uuid.uuid4().hex[:8]}.tmp"
    try:
        staging.mkdir(mode=0o700, exist_ok=False)
    except OSError as exc:
        raise BackupTargetError(
            f"Could not create restore staging directory in {target.parent}: {exc}",
            code="target_unwritable",
        ) from exc
    warnings: list[str] = []
    restored: dict[str, Any] = {}
    try:
        # ---- SQLite copy + validation ----
        dst_sqlite = staging / sqlite_name
        shutil.copy2(sqlite_src, dst_sqlite)
        _fsync_file(dst_sqlite)
        copied_sha = _sha256_file(dst_sqlite)
        if (
            copied_sha != sqlite_meta.get("sha256")
            or dst_sqlite.stat().st_size != sqlite_meta.get("size_bytes")
        ):
            raise BackupVerificationError(
                "SQLite copy checksum/size mismatch after restore",
                code="restore_checksum_failed",
            )
        sqlite_info = _describe_sqlite_snapshot(dst_sqlite)
        if not sqlite_info.get("integrity_ok"):
            raise BackupVerificationError(
                "Restored SQLite integrity_check failed: "
                + str(sqlite_info.get("integrity_check")),
                code="restore_integrity_failed",
            )
        if sqlite_info["tables"] != (sqlite_meta.get("tables") or {}):
            raise BackupVerificationError(
                "Restored SQLite row counts do not match the manifest",
                code="restore_mismatch",
                details={
                    "differences": _diff_counts(
                        sqlite_meta.get("tables") or {}, sqlite_info["tables"]
                    )[:20]
                },
            )
        if sqlite_info["schema_version"] != (sqlite_meta.get("schema_version") or {}):
            raise BackupVerificationError(
                "Restored SQLite schema does not match the manifest",
                code="restore_mismatch",
            )
        restored["sqlite"] = {
            "status": "ok",
            "path": str(target / sqlite_name),
            "file": sqlite_name,
            "size_bytes": dst_sqlite.stat().st_size,
            "sha256": copied_sha,
            "tables": sqlite_info["tables"],
            "total_rows": sqlite_info["total_rows"],
            "integrity_check": sqlite_info["integrity_check"],
            "schema_version": sqlite_info["schema_version"],
        }
        # ---- DuckDB copy + validation ----
        if duck_src is not None and duck_name is not None:
            dst_duck = staging / duck_name
            shutil.copy2(duck_src, dst_duck)
            _fsync_file(dst_duck)
            duck_sha = _sha256_file(dst_duck)
            if (
                duck_sha != duck_meta.get("sha256")
                or dst_duck.stat().st_size != duck_meta.get("size_bytes")
            ):
                raise BackupVerificationError(
                    "DuckDB copy checksum/size mismatch after restore",
                    code="restore_checksum_failed",
                )
            try:
                duck_info = _describe_duckdb_snapshot(dst_duck)
                if duck_info["tables"] != (duck_meta.get("tables") or {}):
                    raise BackupVerificationError(
                        "Restored DuckDB row counts do not match the manifest",
                        code="restore_mismatch",
                        details={
                            "differences": _diff_counts(
                                duck_meta.get("tables") or {}, duck_info["tables"]
                            )[:20]
                        },
                    )
                if duck_info["schema_version"] != (duck_meta.get("schema_version") or {}):
                    raise BackupVerificationError(
                        "Restored DuckDB schema does not match the manifest",
                        code="restore_mismatch",
                    )
                duck_integrity = "ok"
            except ImportError:
                warnings.append(
                    "duckdb module unavailable; restored DuckDB copy was verified by "
                    "checksum only"
                )
                duck_integrity = "unverified_module_unavailable"
                duck_info = {
                    "tables": duck_meta.get("tables"),
                    "total_rows": duck_meta.get("total_rows"),
                    "schema_version": duck_meta.get("schema_version"),
                }
            restored["duckdb"] = {
                "status": "ok",
                "path": str(target / duck_name),
                "file": duck_name,
                "size_bytes": dst_duck.stat().st_size,
                "sha256": duck_sha,
                "tables": duck_info.get("tables"),
                "total_rows": duck_info.get("total_rows"),
                "schema_version": duck_info.get("schema_version"),
                "integrity": duck_integrity,
            }
        else:
            restored["duckdb"] = {
                "status": "skipped",
                "reason": duck_meta.get("reason", "unknown"),
            }
        for child in staging.iterdir():
            try:
                os.chmod(child, 0o600)
            except OSError:
                pass
        _fsync_dir(staging)
        # ---- Publish atomically into target_dir ----
        if target.exists():
            try:
                os.replace(staging, target)
            except OSError:
                try:
                    target.rmdir()
                except OSError as exc:
                    raise BackupTargetError(
                        f"Could not replace empty target_dir {target}: {exc}",
                        code="target_unwritable",
                    ) from exc
                os.rename(staging, target)
        else:
            os.rename(staging, target)
        staging = None  # type: ignore[assignment]
        _fsync_dir(target.parent)
    except BackupError:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
    except Exception as exc:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise BackupError(f"Restore failed: {exc}", code="restore_failed") from exc
    return {
        "ok": True,
        "backup_id": manifest.get("backup_id"),
        "backup_dir": str(backup_dir),
        "target_dir": str(target),
        "restored_at": _iso(_utcnow()),
        "restored": restored,
        "pre_restore_verification": (
            {
                "ok": bool(pre_verify.get("ok")),
                "checks": len(pre_verify.get("checks") or []),
            }
            if pre_verify is not None
            else None
        ),
        "live_paths": [str(path) for path in live_paths],
        "live_paths_untouched": True,
        "warnings": warnings,
        "duration_sec": round(time.monotonic() - started, 3),
        "note": "Restore wrote only to target_dir. Live databases were not modified.",
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _human_size(size_bytes: Any) -> str:
    try:
        value = float(size_bytes)
    except (TypeError, ValueError):
        return "-"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def _render_human(command: str, result: dict[str, Any]) -> None:
    if command in {"create", "backup", "run"}:
        if not result.get("ok"):
            print(
                f"Backup FAILED [{result.get('error_code', 'error')}]: "
                f"{result.get('error', 'unknown error')}",
                file=sys.stderr,
            )
            return
        summary = result.get("summary") or {}
        sqlite_summary = summary.get("sqlite") or {}
        duck_summary = summary.get("duckdb") or {}
        verification = result.get("verification") or {}
        print(f"Backup created: {result.get('backup_id')}")
        print(f"  directory : {result.get('backup_dir')}")
        print(f"  created_at: {result.get('created_at')} (UTC)")
        print(
            f"  SQLite    : {sqlite_summary.get('tables')} tables, "
            f"{sqlite_summary.get('total_rows')} rows, "
            f"{_human_size(sqlite_summary.get('size_bytes'))}"
        )
        duck_text = str(duck_summary.get("status"))
        if duck_summary.get("status") == "ok":
            duck_text += (
                f", {duck_summary.get('tables')} tables, "
                f"{duck_summary.get('total_rows')} rows, "
                f"{_human_size(duck_summary.get('size_bytes'))}"
            )
        else:
            duck_text += f" ({duck_summary.get('reason')})"
        print(f"  DuckDB    : {duck_text}")
        print(
            f"  verified  : {'yes' if verification.get('ok') else 'no'} "
            f"({len(verification.get('checks') or [])} checks)"
        )
        retention = result.get("retention")
        if retention:
            print(
                f"  retention : kept {len(retention.get('kept') or [])}, "
                f"pruned {len(retention.get('pruned') or [])}"
            )
        else:
            print("  retention : skipped")
        for warning in result.get("warnings") or []:
            print(f"  warning   : {warning}", file=sys.stderr)
        return
    if command == "list":
        backups = result.get("backups") or []
        if not backups:
            print(f"No managed backup sets in {result.get('backups_dir')}")
            return
        print(f"Backups in {result.get('backups_dir')}:")
        for entry in backups:
            status = "usable" if entry.get("usable") else "INVALID"
            duck = entry.get("duckdb") or {}
            sqlite_info = entry.get("sqlite") or {}
            print(
                f"  {entry.get('backup_id')}  {entry.get('created_at') or '-'}  "
                f"sqlite_rows={sqlite_info.get('total_rows')}  "
                f"duckdb={duck.get('status') or '-'}  "
                f"size={_human_size(entry.get('size_bytes'))}  [{status}]"
            )
            if entry.get("error"):
                print(f"    error: {entry.get('error')}")
        return
    if command == "verify":
        if result.get("ok"):
            print(
                f"VERIFIED {result.get('backup_id')} "
                f"({len(result.get('checks') or [])} checks, "
                f"{result.get('duration_sec')}s)"
            )
        else:
            print(f"VERIFY FAILED {result.get('backup_id')}", file=sys.stderr)
            for error in result.get("errors") or []:
                print(f"  - {error}", file=sys.stderr)
        for warning in result.get("warnings") or []:
            print(f"  warning: {warning}", file=sys.stderr)
        return
    if command == "restore":
        print(f"Restored {result.get('backup_id')} -> {result.get('target_dir')}")
        for name in ("sqlite", "duckdb"):
            record = (result.get("restored") or {}).get(name) or {}
            if record.get("status") == "skipped":
                print(f"  {name}: skipped ({record.get('reason')})")
            else:
                print(
                    f"  {name}: {record.get('path')} "
                    f"({record.get('total_rows')} rows)"
                )
        print("  live databases were not modified")
        for warning in result.get("warnings") or []:
            print(f"  warning: {warning}", file=sys.stderr)
        return
    if command == "prune":
        policy = result.get("policy") or {}
        print(
            f"Retention policy keep={policy.get('keep')} "
            f"keep_days={policy.get('keep_days')} dry_run={result.get('dry_run')}"
        )
        print(f"  pruned: {', '.join(result.get('pruned') or []) or '-'}")
        print(f"  kept  : {', '.join(result.get('kept') or []) or '-'}")
        for error in result.get("errors") or []:
            print(f"  error: {error}", file=sys.stderr)
        for warning in result.get("warnings") or []:
            print(f"  warning: {warning}", file=sys.stderr)
        return
    _print_json(result)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="backup.py",
        description=(
            "Create, verify, list, restore and prune consistent SQLite + DuckDB "
            "backups for Projukti Reels. Defaults: db/projukti.db, "
            "db/analytics.duckdb, out/backups."
        ),
        epilog="See docs/BACKUP_AND_RESTORE.md for scheduling and restore drills.",
    )
    parser.add_argument(
        "--json", action="store_true", default=False, help="Print machine-readable JSON."
    )
    parser.add_argument(
        "--backups-dir",
        default=None,
        help="Backup root directory (default: out/backups or PROJUKTI_BACKUPS_DIR).",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Print machine-readable JSON.",
    )
    common.add_argument(
        "--backups-dir",
        default=argparse.SUPPRESS,
        help="Backup root directory (default: out/backups or PROJUKTI_BACKUPS_DIR).",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    create_parser = sub.add_parser(
        "create",
        aliases=["backup", "run"],
        parents=[common],
        help="Create a timestamped backup set (verified, then pruned by default).",
    )
    create_parser.add_argument(
        "--db-path", default=None, help="SQLite database path (default: db/projukti.db)."
    )
    create_parser.add_argument(
        "--duckdb-path",
        default=None,
        help="DuckDB database path (default: db/analytics.duckdb).",
    )
    create_parser.add_argument(
        "--no-duckdb",
        action="store_true",
        help="Skip the DuckDB snapshot even if the file exists.",
    )
    create_parser.add_argument(
        "--keep",
        type=int,
        default=DEFAULT_KEEP,
        help=f"Retain at most this many newest usable sets (default {DEFAULT_KEEP}; 0 disables).",
    )
    create_parser.add_argument(
        "--keep-days",
        type=float,
        default=DEFAULT_KEEP_DAYS,
        help=(
            f"Prune usable sets older than this many days (default {DEFAULT_KEEP_DAYS:g}; "
            "0 disables)."
        ),
    )
    create_parser.add_argument(
        "--no-prune", action="store_true", help="Do not apply retention after the backup."
    )

    verify_parser = sub.add_parser(
        "verify",
        parents=[common],
        help="Verify a backup set: manifest, checksums, integrity, schema, row counts.",
    )
    verify_parser.add_argument(
        "backup", nargs="?", default=None, help="Backup id or directory (default: newest)."
    )
    verify_parser.add_argument(
        "--skip-export-check",
        action="store_true",
        help="Skip re-importing duckdb_export (checksum checks still run).",
    )

    restore_parser = sub.add_parser(
        "restore",
        parents=[common],
        help="Restore a backup into a NEW empty directory (never into live DBs).",
    )
    restore_parser.add_argument(
        "backup", nargs="?", default=None, help="Backup id or directory (default: newest)."
    )
    restore_parser.add_argument(
        "--target-dir",
        required=True,
        help="New or empty directory for the restored DB copies (never db/).",
    )
    restore_parser.add_argument(
        "--db-path",
        default=None,
        help="Live SQLite path, used only for overwrite protection (default: db/projukti.db).",
    )
    restore_parser.add_argument(
        "--duckdb-path",
        default=None,
        help="Live DuckDB path, used only for overwrite protection (default: db/analytics.duckdb).",
    )

    sub.add_parser("list", parents=[common], help="List managed backup sets.")

    prune_parser = sub.add_parser(
        "prune", parents=[common], help="Apply the retention policy to usable backup sets."
    )
    prune_parser.add_argument(
        "--keep",
        type=int,
        default=DEFAULT_KEEP,
        help=f"Retain at most this many newest usable sets (default {DEFAULT_KEEP}; 0 disables).",
    )
    prune_parser.add_argument(
        "--keep-days",
        type=float,
        default=DEFAULT_KEEP_DAYS,
        help=(
            f"Prune usable sets older than this many days (default {DEFAULT_KEEP_DAYS:g}; "
            "0 disables)."
        ),
    )
    prune_parser.add_argument(
        "--dry-run", action="store_true", help="Show what would be pruned without deleting."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point. Exit codes: 0 success, 1 operation failed, 2 usage error."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "json", False))
    backups_dir = getattr(args, "backups_dir", None)
    command = str(args.command)
    try:
        if command in {"create", "backup", "run"}:
            result = run_backup(
                db_path=args.db_path,
                duckdb_path=args.duckdb_path,
                backups_dir=backups_dir,
                keep=args.keep,
                keep_days=args.keep_days,
                prune=not args.no_prune,
                include_duckdb=not args.no_duckdb,
            )
        elif command == "list":
            result = list_backups(backups_dir)
        elif command == "verify":
            result = verify_backup(
                args.backup,
                backups_dir=backups_dir,
                verify_export=not args.skip_export_check,
            )
        elif command == "restore":
            result = restore_backup(
                args.backup,
                target_dir=args.target_dir,
                backups_dir=backups_dir,
                db_path=args.db_path,
                duckdb_path=args.duckdb_path,
            )
        elif command == "prune":
            result = prune_backups(
                backups_dir,
                keep=args.keep,
                keep_days=args.keep_days,
                dry_run=args.dry_run,
            )
        else:  # pragma: no cover - argparse enforces the choices
            parser.error(f"Unknown command: {command}")
            return 2
    except BackupError as exc:
        if as_json:
            _print_json(exc.to_dict())
        else:
            print(
                f"ERROR [{exc.code}]: {_sanitize_error(str(exc))}",
                file=sys.stderr,
            )
        return 1
    except Exception as exc:
        payload = {
            "ok": False,
            "error": _sanitize_error(str(exc)),
            "error_code": "unexpected_error",
        }
        if as_json:
            _print_json(payload)
        else:
            print(f"ERROR: {payload['error']}", file=sys.stderr)
        return 1
    if as_json:
        _print_json(result)
    else:
        _render_human(command, result)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
