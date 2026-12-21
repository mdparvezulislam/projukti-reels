"""YouTube & Facebook Video Link Ingestor: yt-dlp download, FFmpeg audio/peak probe, and Whisper/Gemini STT."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yt_dlp

from agent.scraper import extract_word_candidates
from core.ai_router import ai_router, get_runtime_setting, heavy_stage_lock
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso


def detect_video_platform(url: str) -> str:
    """Validate URL and detect 'youtube' or 'facebook'."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Provide a valid http(s) YouTube or Facebook video URL.")
    host = parsed.netloc.lower()
    if any(d in host for d in ("youtube.com", "youtu.be", "youtube-nocookie.com")):
        return "youtube"
    if any(d in host for d in ("facebook.com", "fb.watch", "fb.com", "m.facebook.com")):
        return "facebook"
    raise ValueError("Only YouTube and Facebook video/reel links are supported.")


def _parse_json3_segments(raw_json: str) -> tuple[str, list[dict[str, Any]]]:
    """Parse yt-dlp json3 subtitle file into plain text + timestamped segments."""
    try:
        data = json.loads(raw_json)
        segments: list[dict[str, Any]] = []
        full_parts: list[str] = []
        for event in data.get("events", []):
            segs = event.get("segs") or []
            txt = " ".join((s.get("utf8") or "").strip() for s in segs).strip()
            txt = re.sub(r"\s+", " ", txt)
            if not txt or txt == "\n":
                continue
            start_s = round(float(event.get("tStartMs", 0)) / 1000.0, 2)
            dur_s = round(float(event.get("dDurationMs", 2500)) / 1000.0, 2)
            segments.append(
                {
                    "start": start_s,
                    "end": round(start_s + max(0.5, dur_s), 2),
                    "text": txt,
                }
            )
            full_parts.append(txt)
        return re.sub(r"\s+", " ", " ".join(full_parts)).strip(), segments
    except Exception:
        return "", []


def _has_audio_stream(video_path: Path) -> bool:
    """Return True if the video file contains at least one audio stream."""
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    return bool((res.stdout or "").strip())


def _extract_audio_wav(video_path: Path, out_wav: Path) -> Path | None:
    """Extract 16 kHz mono WAV audio track if an audio stream exists (handles silent videos safely)."""
    if not _has_audio_stream(video_path):
        return None
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
    )
    return out_wav if res.returncode == 0 and out_wav.exists() else None


def _detect_scene_cuts(video_path: Path, duration_sec: float) -> list[float]:
    """Detect visual shot/scene transition timestamps via FFmpeg (vital for silent product videos)."""
    if not video_path.exists() or duration_sec <= 2.0:
        return []
    res = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(video_path),
            "-vf",
            "fps=2,select='gt(scene,0.25)',showinfo",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    cuts: list[float] = []
    for line in (res.stderr or "").splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            ts = round(float(m.group(1)), 2)
            if not cuts or (ts - cuts[-1]) >= 2.5:
                cuts.append(ts)
            if len(cuts) >= 12:
                break
    return cuts


def _probe_duration(media_path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
    )
    try:
        return round(float((res.stdout or "0").strip()), 2)
    except Exception:
        return 0.0


def _detect_audio_energy_peaks(audio_wav: Path, duration_sec: float) -> list[dict[str, float]]:
    """Detect high-energy audio moments via FFmpeg ebur128 momentary loudness without heavy Python libs."""
    if not audio_wav.exists() or duration_sec <= 1.0:
        return []
    res = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(audio_wav),
            "-af",
            "ebur128=metadata=1,ametadata=print:key=lavfi.r128.M:file=-",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    samples: list[tuple[float, float]] = []
    cur_t = 0.0
    for line in (res.stdout or "").splitlines():
        if "pts_time:" in line:
            m = re.search(r"pts_time:([0-9.]+)", line)
            if m:
                cur_t = float(m.group(1))
        elif "lavfi.r128.M=" in line:
            val_str = line.split("=", 1)[1].strip()
            try:
                lufs = float(val_str)
                if lufs > -60.0:
                    samples.append((cur_t, lufs))
            except ValueError:
                continue

    if not samples:
        return []

    # Group into 4-second windows and pick top 5 distinct loudest windows
    bucket_scores: dict[int, list[float]] = {}
    for t, lufs in samples:
        b = int(t // 4)
        bucket_scores.setdefault(b, []).append(lufs)

    ranked = sorted(
        ((b * 4.0, sum(vals) / len(vals)) for b, vals in bucket_scores.items()),
        key=lambda x: x[1],
        reverse=True,
    )
    peaks: list[dict[str, float]] = []
    for start_t, avg_lufs in ranked:
        if any(abs(start_t - p["start_sec"]) < 7.0 for p in peaks):
            continue
        end_t = min(duration_sec, start_t + 12.0)
        peaks.append(
            {
                "start_sec": round(start_t, 2),
                "end_sec": round(max(start_t + 4.0, end_t), 2),
                "lufs": round(avg_lufs, 2),
            }
        )
        if len(peaks) >= 5:
            break
    return peaks


def _transcribe_local_whisper(audio_wav: Path) -> tuple[str, list[dict[str, Any]]]:
    """Run M1 GPU mlx-whisper for timestamped Bangla/English segments."""
    if not audio_wav.exists():
        return "", []
    try:
        import mlx_whisper

        with heavy_stage_lock:
            result = mlx_whisper.transcribe(
                str(audio_wav),
                path_or_hf_repo="mlx-community/whisper-large-v3-turbo",
                word_timestamps=False,
            )
        text = str(result.get("text") or "").strip()
        segs: list[dict[str, Any]] = []
        for s in result.get("segments") or []:
            st = str(s.get("text") or "").strip()
            if st:
                segs.append(
                    {
                        "start": round(float(s.get("start", 0.0)), 2),
                        "end": round(float(s.get("end", 0.0)), 2),
                        "text": st,
                    }
                )
        return text, segs
    except Exception:
        return "", []


def ingest_video_link(
    url: str,
    use_mlx_whisper: bool = False,
    ingest_id: int | None = None,
) -> dict[str, Any]:
    """Download video metadata/subtitles/media from YouTube or Facebook, transcribe, and probe peaks."""
    clean_url = url.strip()
    platform = detect_video_platform(clean_url)

    if ingest_id is None:
        ingest_id = sqlite_store.execute(
            """
            INSERT INTO source_ingests (source_url, platform, status, created_at)
            VALUES (?, ?, 'downloading', ?)
            """,
            (clean_url, platform, utcnow_iso()),
        )
    else:
        sqlite_store.execute(
            "UPDATE source_ingests SET status = 'downloading', error_message = '' WHERE id = ?",
            (ingest_id,),
        )

    work_dir = settings.out_dir / "ingests" / f"ingest_{ingest_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    cookies_path = get_runtime_setting("FACEBOOK_COOKIES_PATH", settings.facebook_cookies_path)
    ydl_opts: dict[str, Any] = {
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
        "merge_output_format": "mp4",
        "outtmpl": str(work_dir / "source.%(ext)s"),
        "writesubtitles": False,
        "writeautomaticsub": False,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if platform == "facebook" and cookies_path and Path(cookies_path).exists():
        ydl_opts["cookiefile"] = cookies_path

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            if isinstance(info, dict) and "entries" in info and info["entries"]:
                info = info["entries"][0]
            if not isinstance(info, dict):
                raise RuntimeError("yt-dlp did not return video metadata.")

        # Best-effort subtitle fetch (never fail or stall on YouTube timedtext 429)
        sub_opts: dict[str, Any] = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["bn", "en"],
            "subtitlesformat": "json3",
            "outtmpl": str(work_dir / "subs.%(ext)s"),
            "noplaylist": True,
            "ignoreerrors": True,
            "retries": 0,
            "extractor_retries": 0,
            "socket_timeout": 8,
            "quiet": True,
            "no_warnings": True,
        }
        if platform == "facebook" and cookies_path and Path(cookies_path).exists():
            sub_opts["cookiefile"] = cookies_path
        try:
            with yt_dlp.YoutubeDL(sub_opts) as sub_ydl:
                sub_ydl.extract_info(clean_url, download=True)
        except Exception:
            pass

        mp4_candidates = sorted(work_dir.glob("source*.mp4")) + sorted(work_dir.glob("source*.mkv")) + sorted(work_dir.glob("source*.webm"))
        if not mp4_candidates:
            raise RuntimeError("Video file download succeeded but no playable video file was found.")
        video_path = mp4_candidates[0]
        duration_sec = float(info.get("duration") or 0.0) or _probe_duration(video_path)

        video_id = str(info.get("id") or f"{platform}_{ingest_id}")
        title = str(info.get("title") or "Untitled Video").strip()
        author = str(info.get("uploader") or info.get("channel") or "").strip()
        description = str(info.get("description") or "").strip()

        audio_wav = _extract_audio_wav(video_path, work_dir / "audio_16k.wav")

        # 1. Prefer native Bangla json3 subtitles; otherwise use M1 mlx-whisper before .en.json3
        transcript_text = ""
        segments: list[dict[str, Any]] = []
        json3_files = sorted(work_dir.glob("*.json3"))
        bn_subs = [sf for sf in json3_files if ".bn." in sf.name]
        preferred_subs = bn_subs if use_mlx_whisper else json3_files
        for sf in preferred_subs:
            t_txt, t_segs = _parse_json3_segments(sf.read_text(encoding="utf-8", errors="ignore"))
            if t_txt:
                transcript_text = t_txt
                segments = t_segs
                break

        # 2. Local mlx-whisper if audio exists and no native-language subtitles found
        if not transcript_text and audio_wav and use_mlx_whisper:
            transcript_text, segments = _transcribe_local_whisper(audio_wav)

        # 2b. Fallback to any available json3 subtitle if whisper produced nothing
        if not transcript_text:
            for sf in json3_files:
                t_txt, t_segs = _parse_json3_segments(sf.read_text(encoding="utf-8", errors="ignore"))
                if t_txt:
                    transcript_text = t_txt
                    segments = t_segs
                    break

        # 3. Gemini 3.5 Transcribe cloud fallback (only when audio exists)
        if not transcript_text and audio_wav and ai_router.has_gemini():
            try:
                transcript_text = ai_router.gemini_transcribe_audio(audio_wav, language_hint="bn")
            except Exception:
                transcript_text = ""

        # Filter non-speech noise/music placeholders from silent videos
        clean_speech = re.sub(r"\[[^\]]+\]", "", transcript_text).strip()
        has_voice = len(clean_speech) >= 15

        if not transcript_text and description:
            transcript_text = description[:4000]

        audio_peaks = _detect_audio_energy_peaks(audio_wav, duration_sec) if audio_wav else []
        scene_cuts = _detect_scene_cuts(video_path, duration_sec)
        analysis_meta = {
            "description": description[:2000],
            "audio_peaks": audio_peaks,
            "scene_cuts": scene_cuts,
            "has_audio_stream": audio_wav is not None,
            "has_voice": has_voice,
            "view_count": int(info.get("view_count") or 0),
            "like_count": int(info.get("like_count") or 0),
        }

        # Feed DuckDB subtitle corpus & word candidates
        if transcript_text:
            sub_id = analytics_db.insert_subtitle(
                video_id=f"{platform}:{video_id}",
                channel=author,
                title=title,
                language="bn" if any("\u0980" <= c <= "\u09ff" for c in transcript_text) else "en",
                transcript_text=transcript_text[:12000],
            )
            words = extract_word_candidates(f"{title} {transcript_text[:4000]}", source_subtitle_id=sub_id)
            if words:
                analytics_db.insert_word_candidates(words)

        sqlite_store.execute(
            """
            UPDATE source_ingests
            SET video_id = ?, title = ?, author = ?, duration_sec = ?,
                local_video_path = ?, local_audio_path = ?,
                transcript_text = ?, transcript_segments_json = ?,
                analysis_json = ?, status = 'ingested'
            WHERE id = ?
            """,
            (
                video_id[:120],
                title[:280],
                author[:140],
                duration_sec,
                str(video_path),
                str(audio_wav) if audio_wav else "",
                transcript_text[:20000],
                json.dumps(segments[:250], ensure_ascii=False),
                json.dumps(analysis_meta, ensure_ascii=False),
                ingest_id,
            ),
        )
        return sqlite_store.query_one("SELECT * FROM source_ingests WHERE id = ?", (ingest_id,)) or {}
    except Exception as exc:
        sqlite_store.execute(
            "UPDATE source_ingests SET status = 'failed', error_message = ? WHERE id = ?",
            (str(exc)[:1000], ingest_id),
        )
        raise


def ingest_local_video_file(
    video_path: Path,
    title: str = "",
    use_mlx_whisper: bool = False,
    ingest_id: int | None = None,
) -> dict[str, Any]:
    """Ingest a directly uploaded local MP4/MOV/MKV/WEBM file into source_ingests for Pro Editing."""
    if not video_path.exists():
        raise FileNotFoundError(f"Uploaded video not found: {video_path}")

    if ingest_id is None:
        ingest_id = sqlite_store.execute(
            """
            INSERT INTO source_ingests (source_url, platform, title, status, created_at)
            VALUES (?, 'upload', ?, 'processing', ?)
            """,
            (f"upload://{video_path.name}", title or video_path.stem, utcnow_iso()),
        )

    work_dir = settings.out_dir / "ingests" / f"ingest_{ingest_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    target_video = work_dir / f"source{video_path.suffix.lower() or '.mp4'}"
    if video_path.resolve() != target_video.resolve():
        import shutil

        shutil.move(str(video_path), str(target_video))

    try:
        duration_sec = _probe_duration(target_video)
        audio_wav = _extract_audio_wav(target_video, work_dir / "audio_16k.wav")
        transcript_text = ""
        segments: list[dict[str, Any]] = []
        if audio_wav and use_mlx_whisper:
            transcript_text, segments = _transcribe_local_whisper(audio_wav)
        if not transcript_text and audio_wav and ai_router.has_gemini():
            try:
                transcript_text = ai_router.gemini_transcribe_audio(audio_wav, language_hint="bn")
            except Exception:
                transcript_text = ""

        clean_speech = re.sub(r"\[[^\]]+\]", "", transcript_text).strip()
        has_voice = len(clean_speech) >= 15
        audio_peaks = _detect_audio_energy_peaks(audio_wav, duration_sec) if audio_wav else []
        scene_cuts = _detect_scene_cuts(target_video, duration_sec)
        analysis_meta = {
            "description": "",
            "audio_peaks": audio_peaks,
            "scene_cuts": scene_cuts,
            "has_audio_stream": audio_wav is not None,
            "has_voice": has_voice,
            "source_kind": "local_upload",
        }
        clean_title = (title or target_video.stem).strip()[:280]
        if transcript_text:
            sub_id = analytics_db.insert_subtitle(
                video_id=f"upload:{ingest_id}",
                channel="Local Upload",
                title=clean_title,
                language="bn" if any("\u0980" <= c <= "\u09ff" for c in transcript_text) else "en",
                transcript_text=transcript_text[:12000],
            )
            words = extract_word_candidates(f"{clean_title} {transcript_text[:4000]}", source_subtitle_id=sub_id)
            if words:
                analytics_db.insert_word_candidates(words)

        sqlite_store.execute(
            """
            UPDATE source_ingests
            SET video_id = ?, title = ?, author = 'Local Upload', duration_sec = ?,
                local_video_path = ?, local_audio_path = ?,
                transcript_text = ?, transcript_segments_json = ?,
                analysis_json = ?, status = 'ingested'
            WHERE id = ?
            """,
            (
                f"upload_{ingest_id}",
                clean_title,
                duration_sec,
                str(target_video),
                str(audio_wav) if audio_wav else "",
                transcript_text[:20000],
                json.dumps(segments[:250], ensure_ascii=False),
                json.dumps(analysis_meta, ensure_ascii=False),
                ingest_id,
            ),
        )
        return sqlite_store.query_one("SELECT * FROM source_ingests WHERE id = ?", (ingest_id,)) or {}
    except Exception as exc:
        sqlite_store.execute(
            "UPDATE source_ingests SET status = 'failed', error_message = ? WHERE id = ?",
            (str(exc)[:1000], ingest_id),
        )
        raise
