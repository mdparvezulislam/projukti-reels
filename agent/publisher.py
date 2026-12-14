"""Auto Publisher: YouTube Shorts (Data API v3) & Facebook Page Reels (Graph API v27.0) + Sandbox Mode."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Literal

import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials

from core.ai_router import get_runtime_setting
from core.config import settings
from core.db import sqlite_store, utcnow_iso


def _publish_youtube_live(
    mp4_path: Path, title: str, description: str, tags: list[str]
) -> tuple[str, str]:
    secrets_path = get_runtime_setting(
        "YOUTUBE_CLIENT_SECRETS_PATH", settings.youtube_client_secrets_path
    )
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

    metadata = {
        "snippet": {
            "title": clean_title,
            "description": description[:4900],
            "tags": [t.lstrip("#") for t in tags][:15],
            "categoryId": "28",  # Science & Technology
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    video_bytes = mp4_path.read_bytes()
    with httpx.Client(timeout=180.0) as client:
        init_resp = client.post(
            "https://www.googleapis.com/upload/youtube/v3/videos",
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {creds.token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(len(video_bytes)),
                "X-Upload-Content-Type": "video/mp4",
            },
            json=metadata,
        )
        init_resp.raise_for_status()
        upload_url = init_resp.headers["Location"]

        up_resp = client.put(
            upload_url,
            headers={"Content-Type": "video/mp4"},
            content=video_bytes,
        )
        up_resp.raise_for_status()
        vid = up_resp.json()["id"]
        return vid, f"https://youtube.com/shorts/{vid}"


def _publish_facebook_live(mp4_path: Path, description: str) -> tuple[str, str]:
    page_id = get_runtime_setting("META_PAGE_ID", settings.meta_page_id)
    token = get_runtime_setting("META_PAGE_ACCESS_TOKEN", settings.meta_page_access_token)
    version = get_runtime_setting("META_GRAPH_VERSION", settings.meta_graph_version) or "v27.0"
    if not page_id or not token:
        raise RuntimeError("Facebook live credentials missing. Set META_PAGE_ID and META_PAGE_ACCESS_TOKEN.")

    base = f"https://graph.facebook.com/{version}/{page_id}/video_reels"
    video_bytes = mp4_path.read_bytes()

    with httpx.Client(timeout=180.0) as client:
        # Phase 1: Initialize upload session
        start_resp = client.post(
            base,
            data={"upload_phase": "start", "access_token": token},
        )
        start_resp.raise_for_status()
        start_data = start_resp.json()
        video_id = str(start_data["video_id"])
        upload_url = str(start_data["upload_url"])

        # Phase 2: Binary upload to rupload.facebook.com
        up_resp = client.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(len(video_bytes)),
            },
            content=video_bytes,
        )
        up_resp.raise_for_status()

        # Phase 3: Finish & publish
        fin_resp = client.post(
            base,
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": description[:2000],
                "access_token": token,
            },
        )
        fin_resp.raise_for_status()
        return video_id, f"https://www.facebook.com/reel/{video_id}"


def publish_render(
    render_id: int,
    platforms: list[Literal["youtube", "facebook"]],
    mode: Literal["sandbox", "live"] | None = None,
    scheduled_for: str | None = None,
    title_override: str | None = None,
    description_override: str | None = None,
) -> list[dict[str, Any]]:
    """Publish or schedule a QC-passed render to YouTube Shorts and/or Facebook Reels."""
    render = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (render_id,))
    if not render:
        raise ValueError(f"Render {render_id} not found")
    if int(render.get("qc_passed") or 0) != 1:
        raise ValueError("Render has not passed QC yet. Run QC before publishing.")

    mp4_path = Path(render["final_mp4"])
    if not mp4_path.exists():
        raise FileNotFoundError(f"MP4 file missing: {mp4_path}")

    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (render["script_id"],))
    if not script:
        raise ValueError("Associated script not found")

    effective_mode: Literal["sandbox", "live"] = mode or (
        "live" if get_runtime_setting("PUBLISH_MODE", settings.publish_mode) == "live" else "sandbox"
    )
    title = title_override or script["title"]
    description = description_override or script["seo_description"] or f"{title}\n\n#Shorts"
    tags = json.loads(script.get("hashtags_json") or "[]")

    results: list[dict[str, Any]] = []
    for platform in platforms:
        if scheduled_for:
            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, platform, mode, scheduled_for, status
                ) VALUES (?, ?, ?, ?, 'scheduled')
                """,
                (render_id, platform, effective_mode, scheduled_for),
            )
            results.append(
                {
                    "publication_id": pub_id,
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
            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, platform, mode, post_id, url, posted_at, status
                ) VALUES (?, ?, 'sandbox', ?, ?, ?, 'published_sandbox')
                """,
                (render_id, platform, sim_id, sim_url, now),
            )
            results.append(
                {
                    "publication_id": pub_id,
                    "platform": platform,
                    "mode": "sandbox",
                    "post_id": sim_id,
                    "url": sim_url,
                    "status": "published_sandbox",
                }
            )
            continue

        try:
            if platform == "youtube":
                post_id, post_url = _publish_youtube_live(mp4_path, title, description, tags)
            else:
                post_id, post_url = _publish_facebook_live(mp4_path, description)

            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, platform, mode, post_id, url, posted_at, status
                ) VALUES (?, ?, 'live', ?, ?, ?, 'published')
                """,
                (render_id, platform, post_id, post_url, utcnow_iso()),
            )
            results.append(
                {
                    "publication_id": pub_id,
                    "platform": platform,
                    "mode": "live",
                    "post_id": post_id,
                    "url": post_url,
                    "status": "published",
                }
            )
        except Exception as exc:
            pub_id = sqlite_store.execute(
                """
                INSERT INTO publications (
                    render_id, platform, mode, status, error_message
                ) VALUES (?, ?, 'live', 'failed', ?)
                """,
                (render_id, platform, str(exc)),
            )
            results.append(
                {
                    "publication_id": pub_id,
                    "platform": platform,
                    "mode": "live",
                    "status": "failed",
                    "error": str(exc),
                }
            )

    return results
