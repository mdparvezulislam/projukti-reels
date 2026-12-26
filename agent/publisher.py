"""Auto Publisher: YouTube Shorts, Multi-Page Facebook Reels (Graph API v27.0), First-Comment Links, Insights Sync & Group Share Kit."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.model_registry import get_model
from core.runtime import resolve_youtube_secrets_path
from core.secrets import decrypt_token
from core.shop import get_default_cta_keyword


def mask_token(token: str) -> str:
    """Mask an access token for safe API/UI display."""
    clean = (token or "").strip()
    if not clean:
        return ""
    if len(clean) <= 10:
        return "••••••••"
    return f"{clean[:4]}...{clean[-4:]}"


def extract_verified_resource_info(script: dict[str, Any]) -> dict[str, str]:
    """Extract a clean, safe tool/source name & official public URL (GitHub/docs/article) from a script's topic."""
    if not script:
        return {"name": "", "url": "", "kind": ""}
    topic_id = script.get("topic_id")
    topic = (
        sqlite_store.query_one("SELECT source, title, url, raw_text FROM topics WHERE id = ?", (int(topic_id),))
        if topic_id
        else None
    )
    raw_url = str((topic or {}).get("url") or "").strip()
    raw_title = str((topic or {}).get("title") or script.get("title") or "").strip()
    source_name = str((topic or {}).get("source") or "").strip().lower()

    # Never attach internal schemes, opaque RSS redirects, social reels, or unrelated e-commerce shop URLs
    shop_host = ""
    try:
        from urllib.parse import urlparse

        from core.shop import get_shop_url

        shop_host = urlparse(get_shop_url() or "").netloc.lower()
    except Exception:
        shop_host = ""

    clean_url = ""
    kind = ""
    if raw_url.startswith(("http://", "https://")):
        low_u = raw_url.lower()
        blocked_sub = (
            "news.google.com/rss",
            "news.google.com/read",
            "127.0.0.1",
            "localhost",
            "facebook.com/reel",
            "youtube.com/shorts",
            "sandbox://",
        )
        if not any(b in low_u for b in blocked_sub) and (not shop_host or shop_host not in low_u):
            clean_url = raw_url
            if "github.com/" in low_u:
                kind = "github"
            else:
                kind = "source"

    # Derive crisp tool/project name
    clean_name = ""
    if kind == "github":
        m = re.search(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", clean_url)
        if m:
            clean_name = m.group(1).rstrip("/")
    if not clean_name and raw_title:
        head = raw_title.split(" - ")[0].split(" | ")[0].split(":")[0].strip()
        head = re.sub(r"\s*\([^)]*\)\s*$", "", head).strip()
        head = re.sub(r"#Shorts\b", "", head, flags=re.IGNORECASE).strip()
        clean_name = head[:64]

    if source_name == "custom_prompt" and not clean_url:
        return {"name": clean_name, "url": "", "kind": "custom"}
    return {"name": clean_name, "url": clean_url, "kind": kind}


def format_resource_comment_line(resource: dict[str, str], lang: str = "bn") -> str:
    """Format a viewer-helpful first-comment line naming the tool/update and verified link."""
    name = (resource.get("name") or "").strip()
    url = (resource.get("url") or "").strip()
    kind = resource.get("kind") or ""
    if url:
        if kind == "github":
            lbl = f"টুল / GitHub ({name})" if lang == "bn" else f"Tool / GitHub ({name})"
        else:
            lbl = f"সোর্স / বিস্তারিত ({name})" if lang == "bn" else f"Source / Details ({name})"
        return f"🔗 {lbl}: {url}"
    if name and kind != "custom":
        lbl = "📌 টুল / টপিক" if lang == "bn" else "📌 Tool / Topic"
        return f"{lbl}: {name}"
    return ""


def _build_default_first_comment(script: dict[str, Any]) -> str:
    """Build a helpful first comment with tool/source name + verified URL (tech reels) or product CTA (shop reels)."""
    lang = "en" if script.get("language") == "en" else "bn"
    pid = script.get("product_id")
    if not pid:
        title = str(script.get("title") or "").strip()
        hook = str(script.get("hook") or "").strip()
        resource = extract_verified_resource_info(script)
        resource_line = format_resource_comment_line(resource, lang=lang)
        question_txt = ""
        if ai_router.has_gemini() and title:
            try:
                from pydantic import BaseModel, Field

                class DynamicFirstComment(BaseModel):
                    comment: str = Field(min_length=8, max_length=200)

                res = ai_router.gemini_structured(
                    prompt=(
                        f"Write ONE short, friendly, engaging discussion question (1 sentence) in {'Bangla' if lang == 'bn' else 'English'} "
                        f"for a Facebook/YouTube tech Reel titled '{title}' (hook: '{hook[:120]}'). "
                        "STRICT RULES: NEVER include any URL, store link, price, 'order now', or claim we sell/stock parts."
                    ),
                    schema_cls=DynamicFirstComment,
                    model=get_model("fast"),
                )
                cleaned = res.comment.strip()
                if cleaned and "http" not in cleaned.lower():
                    question_txt = cleaned
            except Exception:
                pass
        if not question_txt:
            question_txt = (
                f"👇 '{title[:48]}' — আপনার মতে এর কোন অংশটা সবচেয়ে কাজের মনে হলো? কমেন্টে জানান!"
                if lang == "bn"
                else f"👇 What do you think about '{title[:48]}'? Drop your thoughts below!"
            )
        if resource_line:
            return f"{resource_line}\n\n{question_txt}"
        return question_txt

    prod = sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (int(pid),))
    if not prod:
        return ""
    order_url = str(prod.get("order_url") or "").strip()
    price_part = (
        f"অফার মূল্য: {prod['offer_price']} {prod['currency']}"
        if prod.get("offer_price") and lang == "bn"
        else (f"Offer Price: {prod['offer_price']} {prod['currency']}" if prod.get("offer_price") else "")
    )
    link_part = (
        f"বিস্তারিত: {order_url}"
        if order_url and lang == "bn"
        else (f"Details: {order_url}" if order_url else "")
    )
    kw = prod.get("cta_keyword") or get_default_cta_keyword() or "INFO"
    if lang == "bn":
        parts = [f"🔥 {prod['name']}", price_part, link_part, f"জানতে কমেন্টে '{kw}' লিখুন!"]
    else:
        parts = [f"🔥 {prod['name']}", price_part, link_part, f"Comment '{kw}' for details!"]
    return " | ".join(p for p in parts if p)


def spin_caption_variation(
    base_caption: str,
    dest_name: str,
    niche: str = "ecommerce",
    language: str = "bn",
    variant_idx: int = 0,
) -> str:
    """Create a natural, non-identical caption variation for multi-page/group posting."""
    clean = base_caption.strip()
    if variant_idx == 0:
        return clean

    bn_leads = [
        "🔥 আজকের ভাইরাল আপডেট — শেষ পর্যন্ত দেখুন!",
        "⚡ অনেকেই এটা খুঁজছিলেন — বিস্তারিত রিলসে!",
        "💡 স্মার্ট সমাধান এখন হাতের নাগালে!",
        "✅ বাস্তব প্রমাণসহ দেখুন ভিডিওতে!",
    ]
    en_leads = [
        "🔥 Worth watching until the end!",
        "⚡ Most people miss this detail — watch closely!",
        "💡 Practical upgrade you can use today!",
        "✅ Real demo — let us know what you think!",
    ]
    if ai_router.has_gemini() and len(clean) > 15:
        try:
            from pydantic import BaseModel, Field

            class SpunCaption(BaseModel):
                caption: str = Field(min_length=10, max_length=1200)

            res = ai_router.gemini_structured(
                prompt=(
                    f"Rewrite this Facebook Reels caption slightly for destination '{dest_name}' (niche: {niche}) "
                    f"so it feels fresh and avoids duplicate-text spam flags. Language: {language}. "
                    f"Keep hashtags at the bottom and DO NOT include external URLs.\n\nOriginal:\n{clean[:900]}"
                ),
                schema_cls=SpunCaption,
                model=get_model("fast"),
            )
            return res.caption
        except Exception:
            pass

    leads = bn_leads if language == "bn" else en_leads
    lead = leads[variant_idx % len(leads)]
    return f"{lead}\n\n{clean}"


def _parse_cloud_schedule_utc(scheduled_for: str | None) -> tuple[str | None, int | None, str]:
    """Validate future UTC schedule time for native YouTube/Facebook cloud scheduling.

    Returns (yt_iso_z, fb_unix_ts, reason_if_not_eligible).
    Facebook Reels requires 10 min..29 days in the future; YouTube benefits from the same 10 min HD buffer.
    """
    if not scheduled_for or not str(scheduled_for).strip():
        return None, None, "empty"
    try:
        dt = datetime.fromisoformat(str(scheduled_for).strip().replace("Z", "+00:00"))
    except ValueError:
        return None, None, "invalid_timestamp"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt_utc = dt.astimezone(UTC)
    now_utc = datetime.now(UTC)
    ahead = (dt_utc - now_utc).total_seconds()
    if ahead < 600:
        return None, None, "less_than_10m_ahead"
    if ahead > 29 * 86400:
        return None, None, "more_than_29d_ahead"
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), int(dt_utc.timestamp()), ""


def _publish_youtube_live(
    mp4_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumb_path: Path | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    publish_at: str | None = None,
) -> tuple[str, str]:
    secrets_path = resolve_youtube_secrets_path()
    refresh_token = get_runtime_setting("YOUTUBE_REFRESH_TOKEN", settings.youtube_refresh_token)
    if not secrets_path or not refresh_token or not Path(secrets_path).exists():
        raise RuntimeError(
            "YouTube live credentials missing. Set YOUTUBE_CLIENT_SECRETS_PATH and YOUTUBE_REFRESH_TOKEN."
        )

    client_cfg = json.loads(Path(secrets_path).read_text(encoding="utf-8"))
    sec = client_cfg.get("installed") or client_cfg.get("web") or client_cfg
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=sec.get("token_uri", "https://oauth2.googleapis.com/token"),
        client_id=sec["client_id"],
        client_secret=sec["client_secret"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(GoogleAuthRequest())

    clean_title = title.strip()[:98]
    if "#Shorts" not in clean_title and len(clean_title) <= 90:
        clean_title = f"{clean_title} #Shorts"

    status_obj: dict[str, Any] = {
        "privacyStatus": "private" if publish_at else "public",
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_obj["publishAt"] = publish_at

    metadata = {
        "snippet": {
            "title": clean_title,
            "description": description[:4900],
            "tags": [t.lstrip("#") for t in tags][:15],
            "categoryId": "28",  # Science & Technology
        },
        "status": status_obj,
    }

    video_bytes = mp4_path.read_bytes()
    total_size = len(video_bytes)
    chunk_size = 4 * 1024 * 1024  # 4 MiB chunks prevent broadband write timeouts
    http_timeout = httpx.Timeout(connect=25.0, read=120.0, write=120.0, pool=25.0)

    if progress_cb:
        progress_cb(18, "Initializing YouTube Shorts resumable upload session")

    with httpx.Client(timeout=http_timeout, http2=False) as client:
        init_resp = client.post(
            "https://www.googleapis.com/upload/youtube/v3/videos",
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {creds.token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(total_size),
                "X-Upload-Content-Type": "video/mp4",
            },
            json=metadata,
        )
        init_resp.raise_for_status()
        upload_url = init_resp.headers["Location"]

        vid = ""
        offset = 0
        while offset < total_size:
            end = min(total_size, offset + chunk_size)
            chunk = video_bytes[offset:end]
            headers = {
                "Content-Type": "video/mp4",
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {offset}-{end - 1}/{total_size}",
            }
            resp: httpx.Response | None = None
            for attempt in range(3):
                try:
                    resp = client.put(upload_url, headers=headers, content=chunk)
                    if resp.status_code in {200, 201, 308} or resp.status_code < 500:
                        break
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 2:
                        raise
            assert resp is not None
            if resp.status_code in {200, 201}:
                vid = str(resp.json()["id"])
                break
            if resp.status_code == 308:
                offset = end
                if progress_cb:
                    pct = 22 + int((offset / max(1, total_size)) * 63)
                    progress_cb(pct, f"Uploading YouTube Shorts ({int((offset / max(1, total_size)) * 100)}%)")
                continue
            resp.raise_for_status()

        if not vid:
            raise RuntimeError("YouTube resumable upload finished without returning a video ID.")

        if progress_cb:
            progress_cb(90, "Uploading YouTube Shorts cover thumbnail")
        if thumb_path and thumb_path.exists():
            try:
                thumb_mime = "image/png" if thumb_path.suffix.lower() == ".png" else "image/jpeg"
                client.post(
                    "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                    params={"videoId": vid, "uploadType": "media"},
                    headers={
                        "Authorization": f"Bearer {creds.token}",
                        "Content-Type": thumb_mime,
                    },
                    content=thumb_path.read_bytes(),
                )
            except Exception:
                pass
        return vid, f"https://youtube.com/shorts/{vid}"


def _publish_facebook_live(
    mp4_path: Path,
    description: str,
    page_id: str | None = None,
    access_token: str | None = None,
    thumb_path: Path | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    scheduled_publish_time: int | None = None,
) -> tuple[str, str]:
    eff_page_id = (page_id or get_runtime_setting("META_PAGE_ID", settings.meta_page_id)).strip()
    eff_token = (
        access_token or get_runtime_setting("META_PAGE_ACCESS_TOKEN", settings.meta_page_access_token)
    ).strip()
    version = get_runtime_setting("META_GRAPH_VERSION", settings.meta_graph_version) or "v27.0"
    if not eff_page_id or not eff_token:
        raise RuntimeError(
            "Facebook live credentials missing. Configure Page ID & Access Token in Destinations or Settings."
        )

    base = f"https://graph.facebook.com/{version}/{eff_page_id}/video_reels"
    video_bytes = mp4_path.read_bytes()
    http_timeout = httpx.Timeout(connect=30.0, read=180.0, write=180.0, pool=30.0)

    if progress_cb:
        progress_cb(20, "Initializing Meta Graph Reels upload session")

    with httpx.Client(timeout=http_timeout, http2=False) as client:
        start_resp = client.post(
            base,
            data={"upload_phase": "start", "access_token": eff_token},
        )
        if start_resp.status_code >= 400:
            try:
                err_msg = start_resp.json().get("error", {}).get("message") or start_resp.text[:240]
            except Exception:
                err_msg = start_resp.text[:240]
            raise RuntimeError(f"Facebook Reels init failed ({start_resp.status_code}): {err_msg}")
        start_data = start_resp.json()
        video_id = str(start_data["video_id"])
        upload_url = str(start_data["upload_url"])

        if progress_cb:
            mb = len(video_bytes) / (1024 * 1024)
            progress_cb(45, f"Streaming {mb:.1f} MB Reel binary to Facebook")

        import time as _time
        up_resp: httpx.Response | None = None
        for attempt in range(3):
            try:
                up_resp = client.post(
                    upload_url,
                    headers={
                        "Authorization": f"OAuth {eff_token}",
                        "offset": "0",
                        "file_offset": "0",
                        "file_size": str(len(video_bytes)),
                    },
                    content=video_bytes,
                )
                if up_resp.status_code < 500:
                    break
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt == 2:
                    raise
                if progress_cb:
                    progress_cb(45, f"Retrying Facebook upload ({attempt + 2}/3)")
                _time.sleep(2.0 * (attempt + 1))
        assert up_resp is not None
        if up_resp.status_code >= 400:
            raise RuntimeError(f"Facebook Reels binary upload failed ({up_resp.status_code}): {up_resp.text[:240]}")

        if progress_cb:
            msg = (
                "Finalizing Facebook Reel & scheduling on Meta cloud"
                if scheduled_publish_time
                else "Finalizing Facebook Reel & publishing live"
            )
            progress_cb(75, msg)
        _time.sleep(1.5)

        fin_data: dict[str, Any] = {
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "SCHEDULED" if scheduled_publish_time else "PUBLISHED",
            "description": description[:2000],
            "access_token": eff_token,
        }
        if scheduled_publish_time:
            fin_data["scheduled_publish_time"] = str(int(scheduled_publish_time))
        else:
            fin_data["privacy"] = json.dumps({"value": "EVERYONE"})

        fin_resp = client.post(base, data=fin_data)
        if fin_resp.status_code >= 400:
            raise RuntimeError(f"Facebook Reels publish failed ({fin_resp.status_code}): {fin_resp.text[:240]}")
        if thumb_path and thumb_path.exists():
            try:
                # Attach custom cover thumbnail to the uploaded Graph video object when permitted
                client.post(
                    f"https://graph.facebook.com/{version}/{video_id}/thumbnails",
                    data={"is_preferred": "true", "access_token": eff_token},
                    files={"source": (thumb_path.name, thumb_path.read_bytes(), "image/jpeg")},
                )
            except Exception:
                pass
        return video_id, f"https://www.facebook.com/reel/{video_id}"


def _post_facebook_first_comment(
    video_id: str,
    comment_text: str,
    access_token: str,
) -> str:
    """Post product order link / price CTA as the first comment to protect Reel reach."""
    version = get_runtime_setting("META_GRAPH_VERSION", settings.meta_graph_version) or "v27.0"
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            f"https://graph.facebook.com/{version}/{video_id}/comments",
            data={"message": comment_text[:4000], "access_token": access_token},
        )
        resp.raise_for_status()
        return str(resp.json().get("id") or "")


def _count_today_posts_for_destination(dest_id: int) -> int:
    """Count live published posts today (sandbox dry-runs do not consume live daily quota)."""
    today_prefix = datetime.now(UTC).strftime("%Y-%m-%d")
    row = sqlite_store.query_one(
        """
        SELECT COUNT(*) AS c FROM publications
        WHERE destination_id = ? AND status = 'published'
          AND posted_at LIKE ?
        """,
        (dest_id, f"{today_prefix}%"),
    )
    return int(row["c"]) if row else 0


def create_group_share_tasks_for_render(
    render_id: int,
    page_post_url: str,
    base_caption: str,
    hashtags: list[str],
    language: str = "bn",
    spin_captions: bool = True,
) -> list[dict[str, Any]]:
    """Populate compliant Group Share Kit queue with unique spun captions for enabled Facebook Groups."""
    groups = sqlite_store.query_all(
        "SELECT * FROM destinations WHERE dest_type = 'facebook_group' AND enabled = 1 ORDER BY id ASC"
    )
    if not groups:
        return []
    tag_str = " ".join(hashtags) if hashtags else ""
    now = utcnow_iso()
    created: list[dict[str, Any]] = []
    for idx, grp in enumerate(groups):
        spun = (
            spin_caption_variation(
                base_caption,
                dest_name=str(grp["name"]),
                niche=str(grp.get("niche") or "ecommerce"),
                language=language,
                variant_idx=idx + 1,
            )
            if spin_captions
            else base_caption
        )
        grp_tags = str(grp.get("default_hashtags") or tag_str).strip()
        if grp.get("default_cta"):
            spun = f"{spun}\n\n{grp['default_cta']}"
        tid = sqlite_store.execute(
            """
            INSERT INTO group_share_tasks (
                render_id, destination_id, page_post_url, spun_caption, hashtags, status, created_at
            ) VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (render_id, int(grp["id"]), page_post_url, spun[:2000], grp_tags[:400], now),
        )
        created.append(
            {
                "task_id": tid,
                "destination_id": int(grp["id"]),
                "group_name": grp["name"],
                "group_url": grp.get("url") or "",
                "status": "pending",
            }
        )
    return created


def _cleanup_render_if_complete(render_id: int, script_id: int) -> bool:
    """Purge heavy local media only when no scheduled/queued/pending default uploads remain."""
    auto_clean_raw = get_runtime_setting(
        "AUTO_CLEANUP_AFTER_PUBLISH",
        "true" if settings.auto_cleanup_after_publish else "false",
    ).strip().lower()
    if auto_clean_raw not in {"1", "true", "yes", "on"}:
        return False

    has_pending = sqlite_store.query_one(
        "SELECT COUNT(*) AS c FROM publications WHERE render_id = ? AND status IN ('scheduled', 'queued')",
        (render_id,),
    )
    if has_pending and int(has_pending["c"]) > 0:
        return False

    # Do not purge local MP4 before all enabled default publish destinations receive it
    raw_defs = sqlite_store.get_setting("DEFAULT_PUBLISH_DEST_IDS", "[]")
    try:
        default_ids = [int(x) for x in json.loads(raw_defs or "[]")]
    except Exception:
        default_ids = []
    if default_ids:
        placeholders = ",".join("?" for _ in default_ids)
        enabled_defs = sqlite_store.query_all(
            f"SELECT id FROM destinations WHERE id IN ({placeholders}) AND enabled = 1 AND dest_type != 'facebook_group'",
            tuple(default_ids),
        )
        req_ids = {int(d["id"]) for d in enabled_defs}
        if req_ids:
            pub_rows = sqlite_store.query_all(
                "SELECT destination_id FROM publications WHERE render_id = ? AND status = 'published' AND destination_id IS NOT NULL",
                (render_id,),
            )
            done_ids = {int(r["destination_id"]) for r in pub_rows}
            if not req_ids.issubset(done_ids):
                return False

    from core.storage import purge_script_artifacts

    purge_script_artifacts(script_id)
    sqlite_store.execute(
        "UPDATE renders SET status = 'published_cleaned', final_mp4 = '', thumbnail_path = '' WHERE id = ?",
        (render_id,),
    )
    return True


def publish_render(
    render_id: int,
    platforms: list[Literal["youtube", "facebook"]] | None = None,
    mode: Literal["sandbox", "live"] | None = None,
    scheduled_for: str | None = None,
    title_override: str | None = None,
    description_override: str | None = None,
    destination_ids: list[int] | None = None,
    first_comment: str | None = None,
    spin_captions: bool = True,
    create_group_shares: bool = True,
    auto_cleanup: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
) -> list[dict[str, Any]]:
    """Publish or schedule a QC-passed render to YouTube Shorts and/or multiple Facebook Pages."""
    if progress_cb:
        progress_cb(10, "Preparing QC-passed MP4 & captions")
    render = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (render_id,))
    if not render:
        raise ValueError(f"Render {render_id} not found")
    if int(render.get("qc_passed") or 0) != 1:
        raise ValueError("Render has not passed QC yet. Run QC before publishing.")

    raw_mp4 = str(render.get("final_mp4") or "").strip()
    if not raw_mp4:
        raise FileNotFoundError(
            "Local MP4 was already cleaned up after publishing. Re-render this script before posting again."
        )
    mp4_path = Path(raw_mp4)
    if not mp4_path.is_file():
        raise FileNotFoundError(f"MP4 file missing: {mp4_path}")
    thumb_raw = str(render.get("thumbnail_path") or "").strip()
    thumb_path = Path(thumb_raw) if thumb_raw and Path(thumb_raw).is_file() else None

    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (render["script_id"],))
    if not script:
        raise ValueError("Associated script not found")

    effective_mode: Literal["sandbox", "live"] = mode or (
        "live" if get_runtime_setting("PUBLISH_MODE", settings.publish_mode) == "live" else "sandbox"
    )
    lang = "en" if script.get("language") == "en" else "bn"

    def _strip_foreign_leaks(txt: str) -> str:
        # Remove accidental Arabic/Cyrillic/CJK script tokens leaked by LLMs inside Bangla copy
        if lang != "bn":
            return txt
        cleaned = re.sub(r"[\u0600-\u06FF\u0400-\u04FF\u4E00-\u9FFF]+", "", txt)
        return re.sub(r"[ \t]{2,}", " ", cleaned).strip()

    title = _strip_foreign_leaks(title_override or script["title"])
    base_description = _strip_foreign_leaks(
        description_override or script["seo_description"] or f"{title}\n\n#Shorts"
    )
    tags = json.loads(script.get("hashtags_json") or "[]")
    auto_cmt = _strip_foreign_leaks(
        first_comment if first_comment is not None else _build_default_first_comment(script)
    )
    try:
        import os

        from agent.publish_verifier import verify_and_clean_publish_payload

        auto_cmt, _pub_verdict = verify_and_clean_publish_payload(
            title=title,
            caption=base_description,
            first_comment=auto_cmt,
            render_id=render_id,
            script_id=int(script["id"]),
            check_live_urls=not bool(os.environ.get("PYTEST_CURRENT_TEST")),
        )
    except Exception:
        pass

    targets: list[dict[str, Any]] = []
    if destination_ids:
        placeholders = ",".join("?" for _ in destination_ids)
        rows = sqlite_store.query_all(
            f"SELECT * FROM destinations WHERE id IN ({placeholders}) ORDER BY id ASC",
            tuple(destination_ids),
        )
        for row in rows:
            if row["dest_type"] == "facebook_page":
                targets.append(
                    {
                        "platform": "facebook",
                        "destination_id": int(row["id"]),
                        "name": row["name"],
                        "page_id": row["external_id"],
                        "token": decrypt_token(row["access_token"]),
                        "niche": row.get("niche") or "ecommerce",
                        "daily_limit": min(30, int(row.get("daily_limit") or 5)),
                        "default_cta": row.get("default_cta") or "",
                    }
                )
            elif row["dest_type"] == "youtube_channel":
                targets.append(
                    {
                        "platform": "youtube",
                        "destination_id": int(row["id"]),
                        "name": row["name"],
                        "daily_limit": 30,
                    }
                )
    else:
        for plat in platforms or ["facebook"]:
            targets.append({"platform": plat, "destination_id": None, "name": plat.title()})

    results: list[dict[str, Any]] = []
    latest_fb_url = ""
    for idx, target in enumerate(targets):
        platform: Literal["youtube", "facebook"] = target["platform"]
        dest_id: int | None = target.get("destination_id")

        if dest_id is not None:
            daily_cap = int(target.get("daily_limit") or 25)
            used_today = _count_today_posts_for_destination(dest_id)
            if used_today >= daily_cap:
                results.append(
                    {
                        "destination_id": dest_id,
                        "destination_name": target["name"],
                        "platform": platform,
                        "status": "skipped_quota",
                        "error": f"Daily limit reached ({used_today}/{daily_cap}) for {target['name']}",
                    }
                )
                continue

        desc = base_description
        if spin_captions and len(targets) > 1 and idx > 0:
            desc = spin_caption_variation(
                base_description,
                dest_name=str(target["name"]),
                niche=str(target.get("niche") or "ecommerce"),
                language=lang,
                variant_idx=idx,
            )
        if target.get("default_cta"):
            desc = f"{desc}\n\n{target['default_cta']}"

        if scheduled_for:
            yt_publish_at, fb_sched_ts, skip_reason = _parse_cloud_schedule_utc(scheduled_for)
            if effective_mode == "live" and yt_publish_at and fb_sched_ts:
                # Native Cloud Scheduling: upload NOW to YouTube/Facebook servers so publishing
                # happens automatically even when the user's Mac mini is completely powered off!
                try:
                    total_t = max(1, len(targets))
                    base_pct = int((idx / total_t) * 80) + 10
                    span_pct = max(10, int(80 / total_t))

                    def _sched_cb(sub_pct: int, msg: str, _base=base_pct, _span=span_pct, _name=target["name"]):
                        if progress_cb:
                            mapped = min(94, _base + int((sub_pct / 100.0) * _span))
                            progress_cb(mapped, f"[{_name}] {msg}")

                    if platform == "youtube":
                        post_id, post_url = _publish_youtube_live(
                            mp4_path,
                            title,
                            desc,
                            tags,
                            thumb_path=thumb_path,
                            progress_cb=_sched_cb,
                            publish_at=yt_publish_at,
                        )
                    else:
                        eff_token = str(
                            target.get("token")
                            or get_runtime_setting("META_PAGE_ACCESS_TOKEN", settings.meta_page_access_token)
                        ).strip()
                        post_id, post_url = _publish_facebook_live(
                            mp4_path,
                            desc,
                            page_id=target.get("page_id"),
                            access_token=eff_token,
                            thumb_path=thumb_path,
                            progress_cb=_sched_cb,
                            scheduled_publish_time=fb_sched_ts,
                        )
                    pub_id = sqlite_store.execute(
                        """
                        INSERT INTO publications (
                            render_id, destination_id, platform, mode, scheduled_for,
                            post_id, url, status, first_comment_status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled_cloud', ?)
                        """,
                        (
                            render_id,
                            dest_id,
                            platform,
                            effective_mode,
                            scheduled_for,
                            post_id,
                            post_url,
                            "pending_live" if (platform == "facebook" and auto_cmt) else "",
                        ),
                    )
                    results.append(
                        {
                            "publication_id": pub_id,
                            "destination_id": dest_id,
                            "destination_name": target["name"],
                            "platform": platform,
                            "mode": effective_mode,
                            "post_id": post_id,
                            "url": post_url,
                            "status": "scheduled_cloud",
                            "scheduled_for": scheduled_for,
                        }
                    )
                    continue
                except Exception as cloud_exc:
                    pub_id = sqlite_store.execute(
                        """
                        INSERT INTO publications (
                            render_id, destination_id, platform, mode, scheduled_for, status, error_message
                        ) VALUES (?, ?, ?, ?, ?, 'scheduled', ?)
                        """,
                        (
                            render_id,
                            dest_id,
                            platform,
                            effective_mode,
                            scheduled_for,
                            f"Cloud schedule fallback ({str(cloud_exc)[:120]})",
                        ),
                    )
                    results.append(
                        {
                            "publication_id": pub_id,
                            "destination_id": dest_id,
                            "destination_name": target["name"],
                            "platform": platform,
                            "mode": effective_mode,
                            "status": "scheduled",
                            "scheduled_for": scheduled_for,
                            "cloud_fallback": True,
                        }
                    )
                    continue

            note = ""
            if effective_mode == "live" and skip_reason == "less_than_10m_ahead":
                note = "Local schedule (<10m ahead; Meta cloud schedule requires >=10m)."
            elif effective_mode == "live" and skip_reason == "more_than_29d_ahead":
                note = "Local schedule (>29d ahead; Meta cloud schedule limit is 29 days)."

            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, destination_id, platform, mode, scheduled_for, status, error_message
                ) VALUES (?, ?, ?, ?, ?, 'scheduled', ?)
                """,
                (render_id, dest_id, platform, effective_mode, scheduled_for, note),
            )
            results.append(
                {
                    "publication_id": pub_id,
                    "destination_id": dest_id,
                    "destination_name": target["name"],
                    "platform": platform,
                    "mode": effective_mode,
                    "status": "scheduled",
                    "scheduled_for": scheduled_for,
                }
            )
            continue

        if effective_mode == "sandbox":
            sim_id = f"sbx_{platform[:2]}_{uuid.uuid4().hex[:10]}"
            sim_url = (
                f"sandbox://youtube.com/shorts/{sim_id}"
                if platform == "youtube"
                else f"sandbox://facebook.com/reel/{sim_id}"
            )
            now = utcnow_iso()
            cmt_id = f"sbx_cmt_{uuid.uuid4().hex[:8]}" if (platform == "facebook" and auto_cmt) else ""
            cmt_status = "posted_sandbox" if cmt_id else ""
            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, destination_id, platform, mode, post_id, url, posted_at,
                    status, first_comment_id, first_comment_status
                ) VALUES (?, ?, ?, 'sandbox', ?, ?, ?, 'published_sandbox', ?, ?)
                """,
                (render_id, dest_id, platform, sim_id, sim_url, now, cmt_id, cmt_status),
            )
            if platform == "facebook" and not latest_fb_url:
                latest_fb_url = sim_url
            results.append(
                {
                    "publication_id": pub_id,
                    "destination_id": dest_id,
                    "destination_name": target["name"],
                    "platform": platform,
                    "mode": "sandbox",
                    "post_id": sim_id,
                    "url": sim_url,
                    "first_comment_status": cmt_status,
                    "status": "published_sandbox",
                }
            )
            continue

        try:
            total_t = max(1, len(targets))
            base_pct = int((idx / total_t) * 80) + 10
            span_pct = max(10, int(80 / total_t))

            def _sub_cb(sub_pct: int, msg: str, _base=base_pct, _span=span_pct, _name=target["name"]):
                if progress_cb:
                    mapped = min(94, _base + int((sub_pct / 100.0) * _span))
                    progress_cb(mapped, f"[{_name}] {msg}")

            if platform == "youtube":
                post_id, post_url = _publish_youtube_live(
                    mp4_path, title, desc, tags, thumb_path=thumb_path, progress_cb=_sub_cb
                )
                cmt_id, cmt_status = "", ""
            else:
                eff_token = str(
                    target.get("token")
                    or get_runtime_setting("META_PAGE_ACCESS_TOKEN", settings.meta_page_access_token)
                ).strip()
                post_id, post_url = _publish_facebook_live(
                    mp4_path,
                    desc,
                    page_id=target.get("page_id"),
                    access_token=eff_token,
                    thumb_path=thumb_path,
                    progress_cb=_sub_cb,
                )
                latest_fb_url = latest_fb_url or post_url
                cmt_id, cmt_status = "", ""
                if auto_cmt and eff_token:
                    if progress_cb:
                        progress_cb(min(96, base_pct + span_pct), f"[{target['name']}] Posting first comment")
                    try:
                        cmt_id = _post_facebook_first_comment(post_id, auto_cmt, eff_token)
                        cmt_status = "posted"
                    except Exception as c_exc:
                        cmt_status = f"failed: {str(c_exc)[:120]}"

            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, destination_id, platform, mode, post_id, url, posted_at,
                    status, first_comment_id, first_comment_status
                ) VALUES (?, ?, ?, 'live', ?, ?, ?, 'published', ?, ?)
                """,
                (
                    render_id,
                    dest_id,
                    platform,
                    post_id,
                    post_url,
                    utcnow_iso(),
                    cmt_id,
                    cmt_status,
                ),
            )
            results.append(
                {
                    "publication_id": pub_id,
                    "destination_id": dest_id,
                    "destination_name": target["name"],
                    "platform": platform,
                    "mode": "live",
                    "post_id": post_id,
                    "url": post_url,
                    "first_comment_status": cmt_status,
                    "status": "published",
                }
            )
        except Exception as exc:
            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, destination_id, platform, mode, status, error_message
                ) VALUES (?, ?, ?, 'live', 'failed', ?)
                """,
                (render_id, dest_id, platform, str(exc)),
            )
            results.append(
                {
                    "publication_id": pub_id,
                    "destination_id": dest_id,
                    "destination_name": target["name"],
                    "platform": platform,
                    "mode": "live",
                    "status": "failed",
                    "error": str(exc),
                }
            )

    if create_group_shares and any(t["platform"] == "facebook" for t in targets):
        create_group_share_tasks_for_render(
            render_id=render_id,
            page_post_url=latest_fb_url,
            base_caption=base_description,
            hashtags=tags,
            language=lang,
            spin_captions=spin_captions,
        )

    # Auto-cleanup heavy on-disk media after ALL batch destinations succeed (keeps DB analytics & history intact)
    if (
        auto_cleanup
        and effective_mode == "live"
        and results
        and any(r.get("status") == "published" for r in results)
        and not any(r.get("status") in {"failed", "skipped_quota"} for r in results)
    ):
        _cleanup_render_if_complete(render_id, int(render["script_id"]))

    return results


def sync_facebook_insights(limit: int = 25) -> dict[str, Any]:
    """Fetch live Facebook Reels video_insights into SQLite & DuckDB reach analytics."""
    pubs = sqlite_store.query_all(
        """
        SELECT p.*, r.script_id, s.hook_framework, s.source_mode, s.language,
               s.hook, s.source_ingest_id
        FROM publications p
        JOIN renders r ON p.render_id = r.id
        JOIN scripts s ON r.script_id = s.id
        WHERE p.platform = 'facebook' AND p.mode = 'live' AND p.status = 'published' AND p.post_id != ''
        ORDER BY p.id DESC LIMIT ?
        """,
        (limit,),
    )
    version = get_runtime_setting("META_GRAPH_VERSION", settings.meta_graph_version) or "v27.0"
    default_token = get_runtime_setting("META_PAGE_ACCESS_TOKEN", settings.meta_page_access_token)
    synced = 0
    errors: list[str] = []
    tz_name = get_runtime_setting("TIMEZONE", settings.timezone) or "Asia/Dhaka"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Dhaka")

    with httpx.Client(timeout=20.0) as client:
        for pub in pubs:
            token = default_token
            if pub.get("destination_id"):
                dest = sqlite_store.query_one(
                    "SELECT access_token FROM destinations WHERE id = ?", (int(pub["destination_id"]),)
                )
                if dest and dest.get("access_token"):
                    token = decrypt_token(dest["access_token"])
            if not token:
                continue

            try:
                resp = client.get(
                    f"https://graph.facebook.com/{version}/{pub['post_id']}/video_insights",
                    params={
                        "metric": "blue_reels_play_count,post_impressions_unique,post_video_likes_by_reaction_type,comments,shares",
                        "access_token": token,
                    },
                )
                resp.raise_for_status()
                metrics_raw = resp.json().get("data") or []
                metric_map: dict[str, int] = {}
                for item in metrics_raw:
                    name = str(item.get("name") or "")
                    vals = item.get("values") or []
                    v = vals[0].get("value", 0) if vals else 0
                    if isinstance(v, dict):
                        metric_map[name] = sum(int(x) for x in v.values() if isinstance(x, (int, float)))
                    elif isinstance(v, (int, float)):
                        metric_map[name] = int(v)

                plays = metric_map.get("blue_reels_play_count", 0)
                reach = metric_map.get("post_impressions_unique", plays)
                likes = metric_map.get("post_video_likes_by_reaction_type", 0)
                comments = metric_map.get("comments", 0)
                shares = metric_map.get("shares", 0)

                sqlite_store.execute(
                    """
                    UPDATE publications
                    SET plays_count = ?, reach_count = ?, likes_count = ?,
                        comments_count = ?, shares_count = ?, insights_synced_at = ?
                    WHERE id = ?
                    """,
                    (plays, reach, likes, comments, shares, utcnow_iso(), int(pub["id"])),
                )

                post_hour = 12
                if pub.get("posted_at"):
                    try:
                        dt = datetime.fromisoformat(str(pub["posted_at"]).replace("Z", "+00:00"))
                        post_hour = dt.astimezone(tz).hour
                    except Exception:
                        pass

                analytics_db.record_reach_metric(
                    publication_id=int(pub["id"]),
                    render_id=int(pub["render_id"]),
                    hook_framework=str(pub.get("hook_framework") or "auto"),
                    hook_variant=str(pub.get("hook") or "")[:160],
                    ingest_group=int(pub.get("source_ingest_id") or 0),
                    source_mode=str(pub.get("source_mode") or "ai_original"),
                    language=str(pub.get("language") or "bn"),
                    post_hour_local=post_hour,
                    plays=plays,
                    reach=reach,
                    likes=likes,
                    comments=comments,
                    shares=shares,
                )
                synced += 1
            except Exception as exc:
                errors.append(f"pub#{pub['id']}: {str(exc)[:100]}")

    yt_pubs = sqlite_store.query_all(
        """
        SELECT id, post_id FROM publications
        WHERE platform = 'youtube' AND mode = 'live' AND status = 'published' AND post_id != ''
        ORDER BY id DESC LIMIT ?
        """,
        (limit,),
    )
    yt_checked = 0
    if yt_pubs:
        secrets_path = get_runtime_setting(
            "YOUTUBE_CLIENT_SECRETS_PATH", settings.youtube_client_secrets_path
        )
        refresh_token = get_runtime_setting("YOUTUBE_REFRESH_TOKEN", settings.youtube_refresh_token)
        if secrets_path and refresh_token and Path(secrets_path).exists():
            try:
                client_cfg = json.loads(Path(secrets_path).read_text(encoding="utf-8"))
                sec = client_cfg.get("installed") or client_cfg.get("web") or client_cfg
                creds = Credentials(
                    token=None,
                    refresh_token=refresh_token,
                    token_uri=sec.get("token_uri", "https://oauth2.googleapis.com/token"),
                    client_id=sec["client_id"],
                    client_secret=sec["client_secret"],
                    scopes=[
                        "https://www.googleapis.com/auth/youtube.upload",
                        "https://www.googleapis.com/auth/youtube.readonly",
                    ],
                )
                creds.refresh(GoogleAuthRequest())
                vid_ids = ",".join(str(p["post_id"]) for p in yt_pubs[:45])
                yt_checked = len(yt_pubs)
                with httpx.Client(timeout=15.0) as yt_client:
                    r_yt = yt_client.get(
                        "https://www.googleapis.com/youtube/v3/videos",
                        params={"part": "statistics,processingDetails", "id": vid_ids},
                        headers={"Authorization": f"Bearer {creds.token}"},
                    )
                    if r_yt.status_code == 200:
                        by_vid = {str(it["id"]): it for it in (r_yt.json().get("items") or [])}
                        for p in yt_pubs:
                            it = by_vid.get(str(p["post_id"]))
                            if not it:
                                continue
                            stats = it.get("statistics") or {}
                            proc = str((it.get("processingDetails") or {}).get("processingStatus") or "")
                            views = int(stats.get("viewCount") or 0)
                            likes = int(stats.get("likeCount") or 0)
                            cmts = int(stats.get("commentCount") or 0)
                            sqlite_store.execute(
                                """
                                UPDATE publications
                                SET plays_count = ?, reach_count = ?, likes_count = ?, comments_count = ?,
                                    first_comment_status = CASE WHEN ? != '' THEN ? ELSE first_comment_status END,
                                    insights_synced_at = ?
                                WHERE id = ?
                                """,
                                (
                                    views,
                                    views,
                                    likes,
                                    cmts,
                                    proc,
                                    f"yt:{proc}",
                                    utcnow_iso(),
                                    int(p["id"]),
                                ),
                            )
                            synced += 1
            except Exception as exc:
                errors.append(f"yt_sync: {str(exc)[:100]}")

    return {"checked": len(pubs) + yt_checked, "synced": synced, "errors": errors[:5]}


def run_autopilot_rule(rule_id: int) -> dict[str, Any]:
    """Select the next eligible QC-passed Reel not recently posted and publish across rule destinations."""
    rule = sqlite_store.query_one("SELECT * FROM autopilot_rules WHERE id = ?", (rule_id,))
    if not rule:
        raise ValueError(f"Autopilot rule #{rule_id} not found")

    dest_ids: list[int] = [int(x) for x in json.loads(rule.get("destination_ids_json") or "[]")]
    if not dest_ids:
        return {"rule_id": rule_id, "published": 0, "reason": "No destinations configured."}

    lang_filter = str(rule.get("language") or "any")
    cooldown_days = int(rule.get("cooldown_days") or 3)
    cutoff_iso = (datetime.now(UTC) - timedelta(days=cooldown_days)).isoformat()

    sql = """
        SELECT r.id AS render_id, r.script_id, r.final_mp4, s.language, r.qc_score
        FROM renders r
        JOIN scripts s ON r.script_id = s.id
        WHERE r.qc_passed = 1 AND r.final_mp4 != ''
    """
    params: list[Any] = []
    if lang_filter in {"bn", "en"}:
        sql += " AND s.language = ?"
        params.append(lang_filter)
    sql += " ORDER BY r.qc_score DESC, r.id DESC LIMIT 40"
    raw_candidates = sqlite_store.query_all(sql, tuple(params))
    candidates = [
        c for c in raw_candidates
        if str(c.get("final_mp4") or "").strip() and Path(str(c["final_mp4"])).is_file()
    ]
    if not candidates:
        return {"rule_id": rule_id, "published": 0, "reason": "No QC-passed renders with local MP4 available."}

    mode: Literal["sandbox", "live"] = (
        "live" if get_runtime_setting("PUBLISH_MODE", settings.publish_mode) == "live" else "sandbox"
    )
    published_batches: list[dict[str, Any]] = []
    grouped_dests: dict[int, list[dict[str, Any]]] = {}
    script_by_render: dict[int, int] = {}

    for dest_id in dest_ids:
        dest = sqlite_store.query_one(
            "SELECT * FROM destinations WHERE id = ? AND enabled = 1", (dest_id,)
        )
        if not dest or dest["dest_type"] == "facebook_group":
            continue

        chosen_render_id: int | None = None
        for cand in candidates:
            rid = int(cand["render_id"])
            recent = sqlite_store.query_one(
                """
                SELECT id FROM publications
                WHERE render_id = ? AND destination_id = ?
                  AND status IN ('published', 'published_sandbox')
                  AND posted_at >= ?
                """,
                (rid, dest_id, cutoff_iso),
            )
            if not recent:
                chosen_render_id = rid
                script_by_render[rid] = int(cand["script_id"])
                break

        if chosen_render_id is None:
            continue
        grouped_dests.setdefault(chosen_render_id, []).append(dest)

    # Publish all destinations per render in ONE batch before cleaning up the MP4
    for rid, dest_list in grouped_dests.items():
        res = publish_render(
            render_id=rid,
            destination_ids=[int(d["id"]) for d in dest_list],
            mode=mode,
            first_comment=None if int(rule.get("auto_first_comment") or 1) == 1 else "",
            spin_captions=True,
            create_group_shares=any(d["dest_type"] == "facebook_page" for d in dest_list),
            auto_cleanup=False,
        )
        published_batches.extend(res)
        if (
            mode == "live"
            and res
            and any(r.get("status") == "published" for r in res)
            and not any(r.get("status") in {"failed", "skipped_quota"} for r in res)
        ):
            _cleanup_render_if_complete(rid, script_by_render[rid])

    sqlite_store.execute(
        "UPDATE autopilot_rules SET last_run_at = ? WHERE id = ?",
        (utcnow_iso(), rule_id),
    )
    return {
        "rule_id": rule_id,
        "published": len(published_batches),
        "results": published_batches,
    }


def compute_slot_with_jitter(rule_id: int, slot_hhmm: str, date_str: str, jitter_min: int) -> str:
    """Deterministic daily slot HH:MM + jitter so each day posts naturally without repeating."""
    hh_s, mm_s = slot_hhmm.strip().split(":", 1)
    base_min = int(hh_s) * 60 + int(mm_s)
    if jitter_min > 0:
        digest = hashlib.sha256(f"{rule_id}:{date_str}:{slot_hhmm}".encode()).digest()
        offset = (digest[0] % (2 * jitter_min + 1)) - jitter_min
        base_min = max(0, min(23 * 60 + 59, base_min + offset))
    return f"{base_min // 60:02d}:{base_min % 60:02d}"
