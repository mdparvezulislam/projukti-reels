"""Trend & subtitle scraper: RSS (Verge, TechCrunch, HN), GitHub Trending, and yt-dlp transcripts."""

from __future__ import annotations

import concurrent.futures
import html as _html
import json
import re
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import feedparser
import httpx
import yt_dlp
from bs4 import BeautifulSoup

from core.categories import classify_topic_category, get_google_category_feeds
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.runtime import get_runtime_setting

DEFAULT_RSS_FEEDS: list[tuple[str, str]] = [
    # AI & Tech flagship
    ("theverge", "https://www.theverge.com/rss/index.xml"),
    ("techcrunch", "https://techcrunch.com/feed/"),
    ("arstechnica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ("hackernews", "https://hnrss.org/frontpage?count=20"),
    # Cybersecurity & Scams (verified HTTP 200)
    ("bleepingcomputer", "https://www.bleepingcomputer.com/feed/"),
    ("thehackernews", "https://feeds.feedburner.com/TheHackersNews"),
    ("krebsonsecurity", "https://krebsonsecurity.com/feed/"),
    # DIY Hardware, ESP32 & Coding (verified HTTP 200)
    ("hackaday", "https://hackaday.com/feed/"),
    ("raspberrypi", "https://www.raspberrypi.com/news/feed/"),
    # Science, Space & Future Tech (verified HTTP 200)
    ("nasa_breaking", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
    ("sciencedaily_space", "https://www.sciencedaily.com/rss/space_time.xml"),
    ("space_com", "https://www.space.com/feeds/all"),
    ("bbc_science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
    # Health, Nutrition & Daily Facts (verified HTTP 200)
    ("sciencedaily_nutri", "https://www.sciencedaily.com/rss/health_medicine/nutrition.xml"),
    ("sciencedaily_fit", "https://www.sciencedaily.com/rss/health_medicine/fitness.xml"),
    ("medicalxpress", "https://medicalxpress.com/rss-feed/"),
    # Ghost Mode, Routine, Mind & Sleep Protocols (verified HTTP 200)
    ("sciencedaily_mind", "https://www.sciencedaily.com/rss/mind_brain.xml"),
    ("sciencedaily_sleep", "https://www.sciencedaily.com/rss/health_medicine/sleep_disorders.xml"),
    ("fs_blog", "https://fs.blog/feed/"),
    # Map Animation, Data Rankings & What-If (verified HTTP 200)
    ("visualcapitalist", "https://www.visualcapitalist.com/feed/"),
    ("atlasobscura", "https://www.atlasobscura.com/feeds/latest"),
    # Sports, Cricket & Viral Records (verified HTTP 200)
    ("espncricinfo", "https://www.espncricinfo.com/rss/content/story/feeds/0.xml"),
    ("bbc_sport", "https://feeds.bbci.co.uk/sport/rss.xml"),
]


_DEDUP_STRIP_RE = re.compile(r"[^\w\u0980-\u09FF]+", re.UNICODE)


def _norm_title_key(title: str) -> str:
    return _DEDUP_STRIP_RE.sub(" ", str(title or "").lower()).strip()


def _title_token_set(title: str) -> set[str]:
    norm = _norm_title_key(title)
    return {
        w
        for w in norm.split()
        if len(w) >= 3
        and w
        not in {
            "the", "and", "for", "with", "from", "new", "how", "why",
            "this", "that", "news", "update", "নিয়ে", "নিয়ে", "থেকে", "করে", "হবে", "জন্য",
        }
    }


def _load_recent_dedup_index(hours: int = 72) -> tuple[set[str], set[str], list[set[str]]]:
    """Build exact-URL, normalized-title, and token-set index of recent topics to block cross-feed duplicates."""
    from datetime import UTC, datetime, timedelta

    cutoff = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
    rows = sqlite_store.query_all("SELECT url, title FROM topics WHERE created_at >= ? ORDER BY id DESC LIMIT 1500", (cutoff,))
    urls: set[str] = set()
    norms: set[str] = set()
    tokens: list[set[str]] = []
    for r in rows:
        u = str(r.get("url") or "").strip()
        t = str(r.get("title") or "").strip()
        if u:
            urls.add(u)
        nk = _norm_title_key(t)
        if nk:
            norms.add(nk)
            ts = _title_token_set(t)
            if len(ts) >= 4:
                tokens.append(ts)
    return urls, norms, tokens


def _is_duplicate_topic(
    title: str,
    url: str,
    seen_urls: set[str],
    seen_norms: set[str],
    seen_tokens: list[set[str]],
) -> bool:
    if url in seen_urls:
        return True
    nk = _norm_title_key(title)
    if nk and nk in seen_norms:
        return True
    ts = _title_token_set(title)
    if len(ts) >= 4:
        for prev in seen_tokens:
            inter = len(ts & prev)
            if inter >= 4:
                union = len(ts | prev)
                if union > 0 and (inter / union) >= 0.70:
                    return True
    return False


def _register_topic_dedup(
    title: str,
    url: str,
    seen_urls: set[str],
    seen_norms: set[str],
    seen_tokens: list[set[str]],
) -> None:
    seen_urls.add(url)
    nk = _norm_title_key(title)
    if nk:
        seen_norms.add(nk)
    ts = _title_token_set(title)
    if len(ts) >= 4:
        seen_tokens.append(ts)

_MOBILE_REVIEW_PAT = re.compile(
    r"\b(phone review|smartphone review|mobile review|unboxing|camera test|battery drain|hands[- ]on|"
    r"galaxy s\d+|redmi\s+\w+|realme\s+\w+|poco\s+\w+|oneplus\s+\d+|vivo\s+\w+|oppo\s+\w+|xiaomi\s+\d+|"
    r"best phones|budget phone|flagship killer)\b",
    re.IGNORECASE,
)


_LOW_QUALITY_OR_RISKY_PAT = re.compile(
    r"(যৌনস্বাস্থ্য|যৌন\s*শক্তি|যৌন\s*জীবন|লিবিডো|sex\s*health|sexual\s*health|libido|erectile|"
    r"সাইবেরিয়ান\s*ওয়েলনেস|বিশ্বস্ত\s*পণ্য|ভিয়েতনামের\s*২০২৬|top\s*10\s*trusted\s*product|"
    r"জুয়া|বেটিং|ক্যাসিনো|লটারি|casino|betting|gambling|adult\s*only|"
    r"\bnihilism\b|obituary|crypto\s*giveaway|airdrop\s*scam)",
    re.IGNORECASE,
)


def _is_mobile_review_topic(title: str, raw_text: str = "") -> bool:
    """Reject phone reviews, MLM promo spam, risky clickbait & off-brand topics."""
    hay = f"{title} {raw_text[:280]}"
    if _LOW_QUALITY_OR_RISKY_PAT.search(hay):
        return True
    return bool(_MOBILE_REVIEW_PAT.search(hay))


def _get_rss_feeds() -> list[tuple[str, str]]:
    """Resolve RSS feeds dynamically from RSS_FEEDS_JSON setting or defaults + Google News category feeds."""
    raw = get_runtime_setting("RSS_FEEDS_JSON", settings.rss_feeds_json).strip()
    if raw:
        try:
            parsed = json.loads(raw)
            custom_feeds: list[tuple[str, str]] = []
            for item in parsed:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    src = str(item[0]).strip()
                    url = str(item[1]).strip()
                    if src and url.startswith("http"):
                        custom_feeds.append((src, url))
            if custom_feeds:
                return custom_feeds
        except Exception:
            pass
    base_feeds = list(DEFAULT_RSS_FEEDS)
    seen_urls = {u for _, u in base_feeds}
    for src, url in get_google_category_feeds():
        if url not in seen_urls:
            base_feeds.append((src, url))
            seen_urls.add(url)
    return base_feeds

HOOK_POWER_WORDS = {
    "ai", "agent", "gemini", "claude", "openai", "chatgpt", "apple", "m1", "mac", "macbook",
    "iphone", "ipad", "ios", "android", "samsung", "galaxy", "pixel", "oneplus", "xiaomi",
    "gadget", "smartphone", "laptop", "chip", "snapdragon", "battery", "mah", "camera",
    "free", "open-source", "opensource", "fast", "secret", "warning", "stop", "new",
    "release", "launch", "official", "price", "specs", "review", "flagship", "ultra",
    "python", "local", "gpu", "rtx", "llm", "benchmark", "hack", "trick", "security",
    "breach", "coding", "developer", "future", "model", "video", "automation", "faster",
    "why", "how", "never", "best", "top", "2026", "breakthrough", "update", "beta", "app",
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
    decoded = _html.unescape(_html.unescape(raw))
    soup = BeautifulSoup(decoded, "html.parser")
    txt = soup.get_text(" ", strip=True).replace("\xa0", " ")
    return re.sub(r"\s+", " ", txt).strip()


def fetch_full_article_context(url: str, timeout: float = 8.0) -> str:
    """Fetch clean main-body facts, specs & paragraphs from a tech news/gadget article URL."""
    clean_url = (url or "").strip()
    if not clean_url.startswith(("http://", "https://")):
        return ""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
    }
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
            resp = client.get(clean_url)
            if resp.status_code >= 400 or "html" not in str(resp.headers.get("content-type", "text/html")).lower():
                return ""
            html_body = resp.text
    except Exception:
        return ""

    soup = BeautifulSoup(html_body, "html.parser")
    meta_desc = ""
    for attr_name, attr_val in (("name", "description"), ("property", "og:description")):
        tag = soup.find("meta", attrs={attr_name: attr_val})
        if tag and tag.get("content"):
            meta_desc = str(tag["content"]).strip()
            break

    for noise in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        noise.decompose()

    container = soup.find("article") or soup.find("main") or soup.body
    if not container:
        return meta_desc[:1200]

    noise_phrases = (
        "cookie policy",
        "privacy policy",
        "all rights reserved",
        "sign up for",
        "subscribe to our newsletter",
        "advertisement",
    )
    chunks: list[str] = []
    seen_txt: set[str] = set()
    if meta_desc and len(meta_desc) >= 24:
        chunks.append(meta_desc)
        seen_txt.add(meta_desc.lower())

    for node in container.find_all(["p", "li"]):
        txt = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if len(txt) < 28 or txt.lower() in seen_txt:
            continue
        low = txt.lower()
        if any(np in low for np in noise_phrases):
            continue
        seen_txt.add(low)
        chunks.append(txt)
        if sum(len(c) for c in chunks) >= 4500:
            break

    return "\n".join(chunks)[:4500].strip()


def _gather_multi_source_context(title: str, exclude_id: int, max_items: int = 5) -> str:
    """Pull free multi-source coverage for paywalled/short headlines (DB siblings + Google News RSS search)."""
    from urllib.parse import quote_plus

    clean_title = re.sub(r"\s*[-|—–]\s*[^-|—–]{2,36}$", "", str(title or "")).strip()
    tokens = {
        t
        for t in re.findall(r"[a-zA-Z0-9\u0980-\u09FF]{3,}", clean_title.lower())
        if t not in STOPWORDS
    }
    if len(tokens) < 2:
        return ""

    snippets: list[str] = []
    seen_norm: set[str] = {clean_title.lower()[:48]}

    def _add_snippet(src: str, txt: str) -> None:
        line = re.sub(r"\s+", " ", _strip_html(txt)).strip()
        if len(line) < 24:
            return
        sig = line.lower()[:48]
        if sig in seen_norm:
            return
        seen_norm.add(sig)
        snippets.append(f"[{src}] {line[:320]}")

    # A) Instant local DB sibling articles covering the exact same story
    try:
        rows = sqlite_store.query_all(
            "SELECT id, source, title, raw_text FROM topics WHERE id != ? ORDER BY id DESC LIMIT 400",
            (exclude_id,),
        )
        for r in rows:
            blob = f"{r.get('title') or ''} {r.get('raw_text') or ''}".lower()
            hits = sum(1 for tok in tokens if tok in blob)
            if hits >= min(3, max(2, len(tokens) - 1)):
                _add_snippet(str(r.get("source") or "db"), f"{r.get('title') or ''}. {str(r.get('raw_text') or '')[:260]}")
                if len(snippets) >= max_items:
                    break
    except Exception:
        pass

    # B) Free Google News RSS search fallback when DB has fewer than 3 cross-outlet facts
    if len(snippets) < 3 and clean_title:
        try:
            q = quote_plus(" ".join(clean_title.split()[:9]))
            rss_url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
            with httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": "ProjuktiReels/1.0"}) as client:
                resp = client.get(rss_url)
                if resp.status_code == 200:
                    parsed = feedparser.parse(resp.text)
                    for entry in list(parsed.entries[:8]):
                        e_title = str(entry.get("title") or "").strip()
                        e_sum = _strip_html(str(entry.get("summary") or entry.get("description") or ""))
                        e_src = str((entry.get("source") or {}).get("title") or "gnews_search")
                        overlap = sum(1 for tok in tokens if tok in f"{e_title} {e_sum}".lower())
                        if overlap >= min(2, len(tokens)):
                            _add_snippet(e_src, f"{e_title}. {e_sum}")
                        if len(snippets) >= max_items:
                            break
        except Exception:
            pass

    return "\n".join(snippets)[:2800].strip()


def enrich_topic_with_article(topic_id: int, min_chars: int = 700) -> dict[str, Any]:
    """Enrich an ingested topic row with full article + free multi-source facts so scripts & 3D visuals cite real details."""
    topic = sqlite_store.query_one("SELECT * FROM topics WHERE id = ?", (topic_id,))
    if not topic:
        raise ValueError(f"Topic {topic_id} not found")
    existing = str(topic.get("raw_text") or "").strip()
    url = str(topic.get("url") or "").strip()
    if len(existing) >= min_chars:
        return {**topic, "enriched": False}

    parts: list[str] = [existing] if existing else []
    if url.startswith(("http://", "https://")):
        article_txt = fetch_full_article_context(url)
        if article_txt and len(article_txt) > len(existing) + 120:
            parts.append(article_txt)

    merged_so_far = "\n\n".join(parts).strip()
    if len(merged_so_far) < min_chars:
        multi_ctx = _gather_multi_source_context(str(topic.get("title") or ""), exclude_id=topic_id, max_items=6)
        if multi_ctx:
            parts.append(f"Additional Verified Coverage:\n{multi_ctx}")

    merged = "\n\n".join(parts).strip()[:4500]
    if len(merged) <= len(existing) + 40:
        return {**topic, "enriched": False}

    sqlite_store.execute("UPDATE topics SET raw_text = ? WHERE id = ?", (merged, topic_id))
    words = extract_word_candidates(f"{topic.get('title', '')} {merged}", topic_id=topic_id)
    if words:
        analytics_db.insert_word_candidates(words)
    return {**topic, "raw_text": merged, "enriched": True}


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
    """Fetch latest tech news from RSS feeds concurrently and persist new unique topics."""
    inserted = 0
    word_rows: list[tuple[Any, ...]] = []
    feeds = _get_rss_feeds()

    def _fetch_one(pair: tuple[str, str]) -> tuple[str, list[Any]]:
        source, url = pair
        try:
            with httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": "ProjuktiReels/1.0"}) as client:
                resp = client.get(url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
                return source, list(parsed.entries[:limit_per_feed])
        except Exception:
            return source, []

    fetched_batches: list[tuple[str, list[Any]]] = []
    if feeds:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(feeds))) as pool:
            fetched_batches = list(pool.map(_fetch_one, feeds))

    seen_urls, seen_norms, seen_tokens = _load_recent_dedup_index(hours=72)
    for source, entries in fetched_batches:
        for entry in entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            raw_summary = entry.get("summary") or entry.get("description") or ""
            if entry.get("content") and isinstance(entry.get("content"), list):
                encoded_val = str(entry["content"][0].get("value") or "")
                if len(encoded_val) > len(raw_summary):
                    raw_summary = encoded_val
            summary = _strip_html(raw_summary)
            if not title or not link or _is_mobile_review_topic(title, summary):
                continue

            if _is_duplicate_topic(title, link, seen_urls, seen_norms, seen_tokens):
                continue
            exists = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (link,))
            if exists:
                _register_topic_dedup(title, link, seen_urls, seen_norms, seen_tokens)
                continue

            category = classify_topic_category(title, summary, source)
            topic_id = sqlite_store.execute(
                """
                INSERT INTO topics (source, title, url, raw_text, category, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'new', ?)
                """,
                (source, title[:280], link, summary[:3500], category, utcnow_iso()),
            )
            _register_topic_dedup(title, link, seen_urls, seen_norms, seen_tokens)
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

    seen_urls, seen_norms, seen_tokens = _load_recent_dedup_index(hours=72)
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

        if _is_duplicate_topic(title, link, seen_urls, seen_norms, seen_tokens):
            continue
        exists = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (link,))
        if exists:
            _register_topic_dedup(title, link, seen_urls, seen_norms, seen_tokens)
            continue

        topic_id = sqlite_store.execute(
            """
            INSERT INTO topics (source, title, url, raw_text, category, status, created_at)
            VALUES (?, ?, ?, ?, 'coding_diy', 'new', ?)
            """,
            ("github_trending", title[:280], link, desc[:2000], utcnow_iso()),
        )
        _register_topic_dedup(title, link, seen_urls, seen_norms, seen_tokens)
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


def scrape_google_trends(geos: tuple[str, ...] = ("BD", "US"), limit_per_geo: int = 10) -> dict[str, int]:
    """Fetch live Google Daily Search Trends RSS (BD + US) and index hot trend keywords."""
    inserted = 0
    word_rows: list[tuple[Any, ...]] = []
    trend_feeds = [(f"gtrends_{geo.lower()}", f"https://trends.google.com/trending/rss?geo={geo}") for geo in geos]

    seen_urls, seen_norms, seen_tokens = _load_recent_dedup_index(hours=72)
    with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": "ProjuktiReels/1.0"}) as client:
        for src, feed_url in trend_feeds:
            try:
                resp = client.get(feed_url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
            except Exception:
                continue

            for entry in parsed.entries[:limit_per_geo]:
                trend_kw = (entry.get("title") or "").strip()
                news_title = (entry.get("ht_news_item_title") or "").strip()
                news_url = (entry.get("ht_news_item_url") or entry.get("link") or "").strip()
                traffic = (entry.get("ht_approx_traffic") or "").strip()
                snippet = _strip_html(str(entry.get("ht_news_item_snippet") or entry.get("summary") or ""))

                display_title = f"{trend_kw}: {news_title}" if news_title and trend_kw.lower() not in news_title.lower() else (news_title or trend_kw)
                if not display_title or not news_url or _is_mobile_review_topic(display_title, snippet):
                    continue

                raw_parts = [p for p in (f"Google Trends ({traffic})" if traffic else "", snippet, news_title) if p]
                raw_text = " | ".join(raw_parts)[:2500]
                category = classify_topic_category(display_title, raw_text, src)

                exists = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (news_url,))
                topic_id: int | None = int(exists["id"]) if exists else None
                if topic_id is None and not _is_duplicate_topic(display_title, news_url, seen_urls, seen_norms, seen_tokens):
                    topic_id = sqlite_store.execute(
                        """
                        INSERT INTO topics (source, title, url, raw_text, category, status, created_at)
                        VALUES (?, ?, ?, ?, ?, 'new', ?)
                        """,
                        (src, display_title[:280], news_url, raw_text, category, utcnow_iso()),
                    )
                    _register_topic_dedup(display_title, news_url, seen_urls, seen_norms, seen_tokens)
                    inserted += 1
                elif topic_id is None:
                    continue

                # Always boost DuckDB hook vocabulary with live Google Trends queries
                if trend_kw and len(trend_kw) >= 2:
                    word_rows.append((topic_id, trend_kw.lower()[:48], min(3, max(1, len(trend_kw.split()))), 3, 92.0, 0.0, None))
                word_rows.extend(extract_word_candidates(f"{display_title} {raw_text}", topic_id=topic_id))

    if word_rows:
        analytics_db.insert_word_candidates(word_rows)
    return {"gtrends_inserted": inserted, "word_candidates_added": len(word_rows)}


def run_all_scrapers(
    include_youtube: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run Google Trends, parallel Google News + Tech RSS, GitHub Trending, and optional YT subtitle mining."""
    if progress_cb:
        progress_cb(18, "Fetching Google Daily Trends (BD + US)")
    gt_res = scrape_google_trends()
    if progress_cb:
        progress_cb(34, f"Parallel fetching RSS & Google News (Trends +{gt_res.get('gtrends_inserted', 0)})")
    rss_res = scrape_rss_feeds(limit_per_feed=10)
    if progress_cb:
        progress_cb(48, f"Scanning GitHub Trending (RSS +{rss_res.get('rss_inserted', 0)})")
    gh_res = scrape_github_trending(limit=12)
    if include_youtube:
        if progress_cb:
            progress_cb(56, "Extracting YouTube Shorts hook transcripts")
        yt_res = scrape_youtube_subtitles()
    else:
        yt_res = {"subtitles_saved": 0}
    # Smart tiered retention: breaking buzz archives at 36h; high-signal evergreen categories stay ready for 72h!
    from datetime import UTC, datetime, timedelta

    fast_cutoff = (datetime.now(UTC) - timedelta(hours=36)).isoformat()
    evergreen_cutoff = (datetime.now(UTC) - timedelta(hours=72)).isoformat()
    sqlite_store.execute(
        """
        UPDATE topics
        SET status = 'archived'
        WHERE status IN ('new', 'ranked')
          AND (
            category = 'gadgets_mobile'
            OR (category IN ('global_viral', 'sports_viral') AND created_at < ?)
            OR (category NOT IN ('global_viral', 'sports_viral') AND created_at < ?)
          )
        """,
        (fast_cutoff, evergreen_cutoff),
    )
    sqlite_store.set_setting("TRENDS_LAST_SYNC_AT", utcnow_iso(), is_secret=False)
    try:
        from core.verified_health_facts import seed_verified_health_topics

        health_seed = seed_verified_health_topics()
    except Exception:
        health_seed = {"health_bundles_seeded": 0}
    return {
        "gtrends_inserted": gt_res.get("gtrends_inserted", 0),
        "rss_inserted": rss_res.get("rss_inserted", 0),
        "github_inserted": gh_res.get("github_inserted", 0),
        "health_bundles_seeded": health_seed.get("health_bundles_seeded", 0),
        "subtitles_saved": yt_res.get("subtitles_saved", 0),
        "analytics": analytics_db.corpus_stats(),
    }
