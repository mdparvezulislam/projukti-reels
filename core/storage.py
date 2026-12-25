"""Unified disk cleanup & dynamic retention helpers for Projukti Reels."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from core.config import settings
from core.db import sqlite_store


def safe_unlink(path_str: str | Path) -> bool:
    """Delete a file only if it resides safely inside out/ or assets/."""
    if not path_str:
        return False
    p = Path(path_str).resolve()
    allowed_roots = (settings.out_dir.resolve(), settings.assets_dir.resolve())
    if any(root in p.parents for root in allowed_roots) and p.is_file():
        p.unlink(missing_ok=True)
        return True
    return False


def safe_rmtree(target: Path) -> bool:
    """Delete a directory only if it resides safely inside out/ or assets/."""
    resolved = target.resolve()
    allowed_roots = (settings.out_dir.resolve(), settings.assets_dir.resolve())
    if any(root in resolved.parents for root in allowed_roots) and resolved.is_dir():
        shutil.rmtree(resolved, ignore_errors=True)
        return True
    return False


def purge_script_artifacts(
    script_id: int,
    *,
    remove_render_dir: bool = True,
    remove_audio_dir: bool = True,
    remove_visuals_dir: bool = True,
    remove_stock_dir: bool = True,
    remove_qc_fix: bool = True,
) -> dict[str, int]:
    """Remove all on-disk files associated with a script_id safely."""
    removed_dirs = 0
    if remove_qc_fix:
        renders = sqlite_store.query_all(
            "SELECT id FROM renders WHERE script_id = ?", (script_id,)
        )
        for r in renders:
            if safe_rmtree(settings.out_dir / "qc_fix" / f"render_{int(r['id'])}"):
                removed_dirs += 1
    if remove_render_dir and safe_rmtree(settings.out_dir / "renders" / f"script_{script_id}"):
        removed_dirs += 1
    if remove_visuals_dir and safe_rmtree(settings.out_dir / "visuals" / f"script_{script_id}"):
        removed_dirs += 1
    if remove_audio_dir and safe_rmtree(settings.out_dir / "audio" / f"script_{script_id}"):
        removed_dirs += 1
    if remove_stock_dir and safe_rmtree(settings.assets_dir / "stock" / f"script_{script_id}"):
        removed_dirs += 1
    return {"script_id": script_id, "removed_dirs": removed_dirs}


def _protected_render_ids() -> set[int]:
    """Renders whose deletion would erase publication history or break queued work."""
    protected: set[int] = set()
    for row in sqlite_store.query_all("SELECT DISTINCT render_id FROM publications"):
        protected.add(int(row["render_id"]))
    for row in sqlite_store.query_all("SELECT DISTINCT render_id FROM group_share_tasks"):
        protected.add(int(row["render_id"]))
    for job in sqlite_store.query_all(
        "SELECT payload_json FROM jobs WHERE status IN ('queued', 'running')"
    ):
        try:
            payload = json.loads(job.get("payload_json") or "{}")
            render_id = payload.get("render_id")
            if render_id is not None:
                protected.add(int(render_id))
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
    return protected


def prune_duplicate_renders(script_id: int, keep_latest: int = 1) -> int:
    """Prune old renders only when they have no history and no active work.

    Deleting a render cascades to publications, group-share tasks and analytics
    joins, and a queued publish job would fail its FK. Any publication record
    (successful, failed or scheduled), group-share task, or current queued/running
    job therefore pins its render until the operator explicitly deletes it.
    """
    rows = sqlite_store.query_all(
        "SELECT id, final_mp4, thumbnail_path FROM renders WHERE script_id = ? ORDER BY id DESC",
        (script_id,),
    )
    if len(rows) <= keep_latest:
        return 0
    protected_ids = _protected_render_ids()
    pruned = 0
    for old in rows[keep_latest:]:
        rid = int(old["id"])
        if rid in protected_ids:
            continue
        if old.get("final_mp4"):
            safe_unlink(str(old["final_mp4"]))
        if old.get("thumbnail_path"):
            safe_unlink(str(old["thumbnail_path"]))
        safe_rmtree(settings.out_dir / "qc_fix" / f"render_{rid}")
        sqlite_store.execute("DELETE FROM renders WHERE id = ?", (rid,))
        pruned += 1
    return pruned


def cleanup_orphaned_script_dirs() -> int:
    """Remove any script_* folder in out/ or assets/stock/ with no live script row."""
    live_ids = {int(r["id"]) for r in sqlite_store.query_all("SELECT id FROM scripts")}
    removed = 0
    for root in (
        settings.out_dir / "renders",
        settings.out_dir / "visuals",
        settings.out_dir / "audio",
        settings.assets_dir / "stock",
    ):
        if not root.exists():
            continue
        for sub in root.glob("script_*"):
            tail = sub.name.split("_", 1)[1] if "_" in sub.name else ""
            if tail.isdigit() and int(tail) not in live_ids:
                if safe_rmtree(sub):
                    removed += 1
    return removed
