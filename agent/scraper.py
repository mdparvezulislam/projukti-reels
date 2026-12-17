"""Trend & subtitle scraper: RSS (Verge, TechCrunch, HN), GitHub Trending, and yt-dlp transcripts."""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import feedparser
import httpx
import yt_dlp
from bs4 import BeautifulSoup

from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.runtime import get_runtime_setting

DEFAULT_RSS_FEEDS: list[tuple[str, str]] = [
    ("theverge", "https://www.theverge.com/rss/index.xml"),
    ("techcrunch", "https://techcrunch.com/feed/"),
    ("hackernews", "https://hnrss.org/frontpage?count=20"),
]


def _get_rss_feeds() -> list[tuple[str, str]]:
    """Resolve RSS feeds dynamically from RSS_FEEDS_JSON setting or defaults."""
    raw = get_runtime_setting("RSS_FEEDS_JSON", settings.rss_feeds_json).strip()
    if raw:
        try:
            parsed = json.loads(raw)
            feeds: list[tuple[str, str]] = []
            for item in parsed:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    src = str(item[0]).strip()
                    url = str(item[1]).strip()
                    if src and url.startswith("http"):
                        feeds.append((src, url))
            if feeds:
                return feeds
        except Exception:
            pass
    return DEFAULT_RSS_FEEDS

HOOK_POWER_WORDS = {
    "ai", "agent", "gemini", "claude", "openai", "apple", "m1", "mac", "free",
    "open-source", "opensource", "fast", "secret", "warning", "stop", "new",
    "release", "python", "local", "gpu", "llm", "benchmark", "hack", "trick",
    "coding", "developer", "future", "model", "video", "automation", "faster",
    "why", "how", "never", "best", "top", "2026", "breakthrough", "update",
}

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "you", "your", "into", "about", "what", "when", "where",
    "which", "will", "would", "could", "should", "they", "their", "them", "been",
    "more", "than", "just", "over", "also", "some", "after", "only", "like",
}


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def extract_word_candidates(
    text: str, topic_id: int | None = None, source_subtitle_id: int | None = None
) -> list[tuple[Any, ...]]:
    """Extract 1-3 word tech & hook n-grams with hook_strength scores for DuckDB."""
    tokens = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9\-\+\.]{1,24}", text.lower())
    clean_tokens = [t for t in tokens if t not in STOPWORDS and len(t) >= 2]
    if not clean_tokens:
        return []

    ngrams: Counter[tuple[str, int]] = Counter()
    for n in (1, 2, 3):
        for i in range(0, max(0, len(clean_tokens) - n + 1)):
            phrase = " ".join(clean_tokens[i : i + n])
            ngrams[(phrase, n)] += 1

    rows: list[tuple[Any, ...]] = []
    for (phrase, n), freq in ngrams.most_common(45):
        words = set(phrase.split())
        power_hits = len(words & HOOK_POWER_WORDS)
        hook_strength = min(100.0, 20.0 + power_hits * 28.0 + (n - 1) * 10.0 + min(freq, 5) * 4.0)
        rows.append((topic_id, phrase, n, int(freq), float(hook_strength), 0.0, source_subtitle_id))
    return rows


def scrape_rss_feeds(limit_per_feed: int = 12) -> dict[str, int]:
    """Fetch latest tech news from RSS feeds and persist new unique topics."""
    inserted = 0
    word_rows: list[tuple[Any, ...]] = []

    with httpx.Client(timeout=15.0, follow_redirects=True, headers={"User-Agent": "ProjuktiReels/1.0"}) as client:
        for source, url in _get_rss_feeds():
            try:
                resp = client.get(url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
            except Exception:
                continue

            for entry in parsed.entries[:limit_per_feed]:
                title = (entry.get("title") or "").strip()
                link = (entry.get("link") or "").strip()
                summary = _strip_html(entry.get("summary") or entry.get("description") or "")
                if not title or not link:
                    continue

                exists = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (link,))
                if exists:
                    continue

                topic_id = sqlite_store.execute(
                    """
                    INSERT INTO topics (source, title, url, raw_text, status, created_at)
                    VALUES (?, ?, ?, ?, 'new', ?)
                    """,
                    (source, title[:280], link, summary[:2500], utcnow_iso()),
                )
                inserted += 1
                word_rows.extend(extract_word_candidates(f"{title} {summary}", topic_id=topic_id))

    if word_rows:
        analytics_db.insert_word_candidates(word_rows)
    return {"rss_inserted": inserted, "word_candidates_added": len(word_rows)}


def scrape_github_trending(limit: int = 10) -> dict[str, int]:
    """Scrape GitHub Trending repositories for developer/AI topics."""
    inserted = 0
    word_rows: list[tuple[Any, ...]] = []
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True, headers={"User-Agent": "ProjuktiReels/1.0"}) as client:
            resp = client.get("https://github.com/trending?since=daily")
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
    except Exception:
        return {"github_inserted": 0}

    articles = soup.select("article.Box-row")[:limit]
    for art in articles:
        a_tag = art.select_one("h2 a")
        if not a_tag or not a_tag.get("href"):
            continue
        repo_path = str(a_tag["href"]).strip("/")
        link = f"https://github.com/{repo_path}"
        desc_el = art.select_one("p")
        desc = desc_el.get_text(" ", strip=True) if desc_el else ""
        lang_el = art.select_one("[itemprop='programmingLanguage']")
        lang = lang_el.get_text(" ", strip=True) if lang_el else "Tech"
        title = f"{repo_path} ({lang}): {desc[:120]}" if desc else f"Trending GitHub Repo: {repo_path}"

        exists = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (link,))
        if exists:
            continue

        topic_id = sqlite_store.execute(
            """
            INSERT INTO topics (source, title, url, raw_text, status, created_at)
            VALUES (?, ?, ?, ?, 'new', ?)
            """,
            ("github_trending", title[:280], link, desc[:2000], utcnow_iso()),
        )
        inserted += 1
        word_rows.extend(extract_word_candidates(f"{repo_path} {lang} {desc}", topic_id=topic_id))

    if word_rows:
        analytics_db.insert_word_candidates(word_rows)
    return {"github_inserted": inserted, "word_candidates_added": len(word_rows)}


def _parse_json3_subtitles(raw_json: str) -> str:
    try:
        data = json.loads(raw_json)
        parts: list[str] = []
        for event in data.get("events", []):
            for seg in event.get("segs", []):
                txt = (seg.get("utf8") or "").strip()
                if txt and txt != "\n":
                    parts.append(txt)
        return re.sub(r"\s+", " ", " ".join(parts)).strip()
    except Exception:
        return ""


def scrape_youtube_subtitles(search_query: str | None = None, max_videos: int = 3) -> dict[str, int]:
    """Download ONLY subtitle/transcript metadata via yt-dlp (never video footage) into DuckDB."""
    effective_query = (
        search_query
        or get_runtime_setting("YOUTUBE_SCRAPE_QUERY", settings.youtube_scrape_query)
        or "tech news ai shorts"
    )
    saved_subs = 0
    word_rows: list[tuple[Any, ...]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        ydl_opts = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en", "bn"],
            "subtitlesformat": "json3",
            "outtmpl": str(Path(tmpdir) / "%(id)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
            "extract_flat": False,
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                target = effective_query if effective_query.startswith("http") else f"ytsearch{max_videos}:{effective_query}"
                info = ydl.extract_info(target, download=True)
        except Exception:
            return {"subtitles_saved": 0, "word_candidates_added": 0}

        entries = info.get("entries", [info]) if isinstance(info, dict) else []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            vid = entry.get("id")
            title = entry.get("title") or ""
            channel = entry.get("channel") or entry.get("uploader") or ""
            if not vid:
                continue

            sub_files = list(Path(tmpdir).glob(f"{vid}*.json3"))
            transcript = ""
            lang = "en"
            for sf in sub_files:
                transcript = _parse_json3_subtitles(sf.read_text(encoding="utf-8", errors="ignore"))
                if ".bn." in sf.name:
                    lang = "bn"
                if transcript:
                    break

            if not transcript:
                transcript = (entry.get("description") or "")[:1500]
            if not transcript:
                continue

            sub_id = analytics_db.insert_subtitle(vid, channel, title, lang, transcript[:12000])
            saved_subs += 1
            word_rows.extend(extract_word_candidates(f"{title} {transcript[:4000]}", source_subtitle_id=sub_id))

    if word_rows:
        analytics_db.insert_word_candidates(word_rows)
    return {"subtitles_saved": saved_subs, "word_candidates_added": len(word_rows)}


def run_all_scrapers(include_youtube: bool = True) -> dict[str, Any]:
    """Run RSS, GitHub Trending, and optional YT subtitle mining."""
    rss_res = scrape_rss_feeds()
    gh_res = scrape_github_trending()
    yt_res = scrape_youtube_subtitles() if include_youtube else {"subtitles_saved": 0}
    return {
        "rss_inserted": rss_res.get("rss_inserted", 0),
        "github_inserted": gh_res.get("github_inserted", 0),
        "subtitles_saved": yt_res.get("subtitles_saved", 0),
        "analytics": analytics_db.corpus_stats(),
    }
