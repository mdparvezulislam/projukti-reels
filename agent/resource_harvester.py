"""Daily Resource Bank Harvester.

Extracts reusable high-value ideas from every generated Reel/script/topic — verified
tool/repo URLs, winning hooks, emerging keywords, and missing 3D icon candidates —
and organizes them cleanly inside docs/DAILY_RESOURCE_BANK.md for collaborative planning.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.config import settings
from core.db import sqlite_store
from engine.fluent_3d_icons import detect_3d_concepts

RESOURCE_BANK_PATH = settings.root_dir / "docs" / "DAILY_RESOURCE_BANK.md"
_URL_RE = re.compile(r"https?://[^\s)\]>]+")
_SKIP_DOMAINS = ("news.google.com/rss", "custom://", "uniquestorebd.top", "localhost", "127.0.0.1")

_HEADER = """# Daily Content Resource Bank (Auto-Harvested)

This file automatically collects high-value reusable resources from every daily Reel/script
created by Projukti Reels — verified tools/repos, winning hooks, BD/AI keywords, and missing
3D icon ideas — so we can review and plan future upgrades together.

| Date | Type | Resource / Idea | Source Script |
|---|---|---|---|
"""


def _ensure_file(bank_path: Path) -> str:
    bank_path.parent.mkdir(parents=True, exist_ok=True)
    if not bank_path.exists():
        bank_path.write_text(_HEADER, encoding="utf-8")
    return bank_path.read_text(encoding="utf-8")


def harvest_resources_from_script(
    script_id: int,
    *,
    bank_path: Path | None = None,
) -> dict[str, Any]:
    """Harvest verified URLs, hook line, and new 3D icon ideas from a generated script."""
    target = bank_path or RESOURCE_BANK_PATH
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        return {"added": 0}
    scenes = sqlite_store.query_all(
        "SELECT order_no, narration_text, on_screen_headline FROM scenes WHERE script_id = ? ORDER BY order_no",
        (script_id,),
    )
    existing = _ensure_file(target)
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    new_rows: list[str] = []

    def _add(kind: str, text: str) -> None:
        clean = re.sub(r"\s+", " ", str(text or "")).replace("|", "/").strip()
        if len(clean) < 4:
            return
        if clean[:70] in existing or any(clean[:70] in r for r in new_rows):
            return
        new_rows.append(f"| {today} | {kind} | {clean[:150]} | Script #{script_id} |")

    # 1. Verified tool/source URL from linked topic
    if script.get("topic_id"):
        topic = sqlite_store.query_one("SELECT title, url, raw_text FROM topics WHERE id = ?", (int(script["topic_id"]),))
        if topic:
            url = str(topic.get("url") or "").strip()
            if url.startswith("http") and not any(bad in url.lower() for bad in _SKIP_DOMAINS):
                _add("Tool / Source URL", f"{str(topic.get('title') or '')[:60]} — {url}")

    # 2. Winning hook line
    hook = str(script.get("hook") or "").strip()
    if hook:
        _add("Hook Idea", hook)

    # 3. Any URL mentioned inside script description
    desc = str(script.get("seo_description") or "")
    for u in _URL_RE.findall(desc):
        if not any(bad in u.lower() for bad in _SKIP_DOMAINS):
            _add("Mentioned Link", u)

    # 4. Missing 3D icon gap detection (headline words that didn't match a curated 3D icon)
    for sc in scenes:
        head = str(sc.get("on_screen_headline") or "").strip()
        if head and not detect_3d_concepts(f"{head} {sc.get('narration_text') or ''}", max_icons=1):
            _add("3D Icon Candidate", f"Add 3D animated icon for: {head}")

    if new_rows:
        with target.open("a", encoding="utf-8") as fh:
            for row in new_rows:
                fh.write(row + "\n")
    return {"added": len(new_rows), "path": str(target)}
