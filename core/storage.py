"""Unified disk cleanup & dynamic retention helpers for Projukti Reels."""

from __future__ import annotations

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


def prune_duplicate_renders(script_id: int, keep_latest: int = 1) -> int:
    """Keep only the newest N final MP4 renders for a script (unless scheduled for publish)."""
    rows = sqlite_store.query_all(
        "SELECT id, final_mp4, thumbnail_path FROM renders WHERE script_id = ? ORDER BY id DESC",
        (script_id,),
    )
    if len(rows) <= keep_latest:
        return 0
    scheduled_ids = {
        int(p["render_id"])
        for p in sqlite_store.query_all(
            "SELECT render_id FROM publications WHERE status IN ('scheduled', 'queued')"
        )
    }
    pruned = 0
    for old in rows[keep_latest:]:
        rid = int(old["id"])
        if rid in scheduled_ids:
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
