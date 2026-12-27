"""FFmpeg M1 VideoToolbox assembly: xfade transitions, videography HUD overlay, studio vocal EQ, BGM ducking & SFX."""

from __future__ import annotations

import concurrent.futures
import json
import shutil
import subprocess
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from core.ai_router import ai_router, get_runtime_setting, heavy_stage_lock
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from engine.captions import build_ass_subtitles, build_caption_overlay_concat
from engine.tts import probe_duration_sec, synthesize_script_audio
from engine.vfx_assets import ensure_mood_bgm_wav, ensure_sfx_wav

XFADE_SEC = 0.45
XFADE_TYPES = ["zoomin", "wiperight", "smoothup", "circleopen", "fadewhite", "smoothleft", "slidedown", "wipeleft"]

QUALITY_PRESETS: dict[str, dict[str, str]] = {
    "standard": {"clip": "5M", "concat": "5M", "final": "5M", "grade": ""},
    "high": {
        "clip": "6M",
        "concat": "6M",
        "final": "6M",
        "grade": "unsharp=3:3:0.25:3:3:0.0,eq=contrast=1.03:saturation=1.05,vignette=PI/7,",
    },
    "ultra": {
        "clip": "8M",
        "concat": "8M",
        "final": "8M",
        "grade": "unsharp=3:3:0.4:3:3:0.0,eq=contrast=1.05:saturation=1.08,vignette=PI/7,",
    },
}


def _zoompan_filter(motion: str, frames: int) -> str:
    """Return smooth 30fps 1080x1920 zoompan filter on upscaled 2160x3840 canvas."""
    if motion == "zoom_in_fast":
        expr = "min(zoom+0.0018,1.12)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_up":
        expr = "1.10"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = f"max(0,(ih-ih/zoom)*(1-on/{max(1, frames)}))"
    elif motion == "slide_left":
        expr = "1.09"
        x_expr = f"max(0,(iw-iw/zoom)*(1-on/{max(1, frames)}))"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "static_clean":
        expr = "1.0"
        x_expr = "0"
        y_expr = "0"
    else:  # zoom_in_slow / pulse_glow
        expr = "min(zoom+0.0011,1.10)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    return (
        f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
        f"zoompan=z='{expr}':x='{x_expr}':y='{y_expr}':d={frames}:s=1080x1920:fps=30,"
        f"format=yuv420p"
    )


def _lyria_bgm_enabled() -> bool:
    return get_runtime_setting(
        "ENABLE_LYRIA_BGM", "true" if settings.enable_lyria_bgm else "false"
    ).lower() in {"1", "true", "yes"}


def _lyria_bgm_track(bgm_dir: Path) -> Path | None:
    """Generate one Lyria 3.5 cinematic bed per day (cached) when ENABLE_LYRIA_BGM is on."""
    out_dir = bgm_dir / "generated"
    stamp = datetime.now(ZoneInfo(get_runtime_setting("TIMEZONE", settings.timezone) or "Asia/Dhaka")).strftime("%Y-%m-%d")
    cached = out_dir / f"lyria_bed_{stamp}.mp3"
    if cached.exists() and cached.stat().st_size > 0:
        return cached
    if not ai_router.has_gemini():
        return None
    try:
        ai_router.gemini_generate_music(
            prompt=(
                "Royalty-free loopable cinematic background music bed for a vertical short-form product reel: "
                "modern tech-house pulse, warm analog sub bass, soft analog pad, subtle risers, "
                "no vocals, no melody hooks that fight narration, 60 seconds, steady bed level"
            ),
            out_audio=cached,
        )
    except Exception:
        return None
    return cached if cached.exists() and cached.stat().st_size > 0 else None


def _select_bgm_track(visual_style: str = "cinematic_cards", visual_pack: str = "dev_blueprint") -> Path | None:
    """Pick a mood-matched background bed: Lyria 3.5 -> visual-pack BGM -> manifest -> auto-synthesized ambient."""
    bgm_dir = settings.assets_dir / "bgm"
    manifest = bgm_dir / "manifest.json"
    if _lyria_bgm_enabled():
        lyria = _lyria_bgm_track(bgm_dir)
        if lyria:
            return lyria
    mood_track = ensure_mood_bgm_wav(visual_pack=visual_pack, visual_style=visual_style)
    if mood_track and mood_track.exists():
        return mood_track
    if manifest.exists():
        try:
            items = json.loads(manifest.read_text(encoding="utf-8"))
            for item in items:
                p = Path(item["path"])
                if p.exists():
                    return p
        except Exception:
            pass
    wavs = sorted(bgm_dir.glob("*.wav")) + sorted(bgm_dir.glob("*.mp3"))
    return wavs[0] if wavs else None


def _run_ffmpeg(cmd: list[str], *, timeout_sec: float | None = None) -> None:
    """Run FFmpeg with a hard timeout and clean process kill so `-stream_loop -1` can never spin forever."""
    if timeout_sec is None:
        is_heavy = ("xfade" in " ".join(cmd)) or ("subtitles=" in " ".join(cmd)) or ("loudnorm" in " ".join(cmd))
        timeout_sec = 240.0 if is_heavy else 120.0
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        _out, err = proc.communicate(timeout=timeout_sec)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        try:
            proc.communicate(timeout=5.0)
        except Exception:
            pass
        raise RuntimeError(f"FFmpeg timed out after {int(timeout_sec)}s and was killed cleanly.") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({proc.returncode}):\n{(err or '')[-1500:]}")


def _concat_with_xfade(
    clips: list[Path],
    scene_durations: list[float],
    out_mp4: Path,
    bitrate: str = "10M",
    xfade_sec: float = XFADE_SEC,
    trans_override: str | None = None,
    transitions: list[str] | None = None,
) -> None:
    """Join scene clips with smooth xfade transitions while preserving exact audio timeline."""
    if len(clips) == 1:
        _run_ffmpeg(["ffmpeg", "-y", "-i", str(clips[0]), "-c", "copy", str(out_mp4)])
        return

    valid_trans = {
        "zoomin", "wiperight", "wipeleft", "smoothup", "smoothdown", "smoothleft",
        "smoothright", "circleopen", "fadewhite", "fadeblack", "fadefast", "dissolve",
        "slidedown", "slideup", "pixelize", "radial",
    }
    cmd: list[str] = ["ffmpeg", "-y"]
    for c in clips:
        cmd.extend(["-i", str(c)])

    filters: list[str] = []
    cum_dur = scene_durations[0]
    prev_label = "[0:v]"
    for idx in range(1, len(clips)):
        chosen = (
            trans_override
            or (transitions[idx] if transitions and idx < len(transitions) and transitions[idx] in valid_trans else "")
            or XFADE_TYPES[(idx - 1) % len(XFADE_TYPES)]
        )
        out_label = "[vout]" if idx == len(clips) - 1 else f"[vx{idx}]"
        offset = max(0.2, cum_dur - 0.0)
        filters.append(
            f"{prev_label}[{idx}:v]xfade=transition={chosen}:duration={xfade_sec:.2f}:offset={offset:.3f}{out_label}"
        )
        prev_label = out_label
        cum_dur += scene_durations[idx]

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[vout]",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            bitrate,
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ]
    )
    _run_ffmpeg(cmd)


def render_script_video(
    script_id: int,
    font_scale: float = 1.0,
    margin_v: int = 380,
    use_mlx_whisper: bool = False,
    quality: Literal["standard", "high", "ultra"] = "high",
    burn_captions: bool | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Assemble scenes, studio-mastered voice, BGM ducking, SFX, and optional captions."""
    preset = QUALITY_PRESETS.get(quality, QUALITY_PRESETS["high"])
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")

    if burn_captions is not None:
        effective_burn_captions = bool(burn_captions)
    elif script.get("burn_captions") is not None:
        effective_burn_captions = bool(int(script["burn_captions"]))
    else:
        effective_burn_captions = True

    clean_cinema = str(script.get("source_mode") or "") == "pro_video_edit"
    visual_style = str(
        script.get("visual_style")
        or get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style)
        or settings.default_visual_style
    )
    is_explainer = visual_style == "explainer_clone" and not clean_cinema
    is_blueprint = visual_style == "blueprint_workbench" and not clean_cinema
    is_deepdive = visual_style == "deep_dive_long" and not clean_cinema
    is_geomap = visual_style == "geo_map_story" and not clean_cinema
    is_protocol = visual_style == "protocol_blueprint" and not clean_cinema
    is_tier_compare = visual_style == "tier_compare" and not clean_cinema
    is_vox_editorial = visual_style == "vox_editorial" and not clean_cinema
    is_threejs_3d = visual_style == "threejs_3d" and not clean_cinema
    if is_geomap or is_protocol or is_tier_compare:
        # These templates render their own timed karaoke/comparison captions natively; skip duplicate overlay pass
        effective_burn_captions = False
    xfade_sec = 0.25 if (is_blueprint or is_geomap or is_protocol) else (0.34 if (is_vox_editorial or is_threejs_3d) else (0.38 if is_tier_compare else (0.30 if is_deepdive else (0.35 if is_explainer else XFADE_SEC))))

    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    if not scenes:
        raise ValueError(f"No scenes found for script {script_id}")

    # Auto-heal missing scene audio (skip scenes explicitly set to source_original if source WAV exists)
    missing_audio = [
        s
        for s in scenes
        if (
            s.get("audio_mix_mode") != "source_original"
            or not s.get("source_clip_path")
            or not Path(str(s["source_clip_path"])).with_suffix(".wav").exists()
        )
        and (
            not s.get("audio_path")
            or not Path(str(s["audio_path"])).exists()
            or Path(str(s["audio_path"])).stat().st_size < 1000
        )
    ]
    if missing_audio:
        synthesize_script_audio(script_id, only_missing=True)
        scenes = sqlite_store.query_all(
            "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
        )

    work_dir = settings.out_dir / "renders" / f"script_{script_id}"
    clips_dir = work_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    # Use proportional syllable-weighted captions unless explicit mlx-whisper alignment is requested
    effective_whisper = use_mlx_whisper

    ass_path_str = ""
    if effective_burn_captions:
        ass_path = build_ass_subtitles(
            script_id=script_id,
            out_ass=work_dir / "captions.ass",
            font_scale=font_scale,
            margin_v=margin_v,
            use_mlx_whisper=effective_whisper,
        )
        ass_path_str = str(ass_path)

    scene_specs: list[tuple[int, dict[str, Any], float, float, int]] = []
    scene_durations: list[float] = []
    scene_transitions: list[str] = []
    transition_offsets_ms: list[int] = []
    micro_cue_events: list[tuple[str, int]] = []
    detected_visual_pack = "dev_blueprint"
    total_duration = 0.0
    valid_cue_sfx = {
        "pop", "tick", "chime", "woosh", "whoosh", "boom", "riser", "glitch", "shutter",
        "ding", "sparkle", "drop", "thump", "ping", "level_up", "whip", "error", "click",
        "typing", "coin_drop", "space_whoosh", "data_beep", "heartbeat", "electric_spark",
        "bell_soft", "camera_flash", "page_flip", "crowd_cheer",
    }

    for idx, scene in enumerate(scenes):
        dur = float(scene["duration_sec"])
        scene_durations.append(dur)
        scene_trans = ""
        if idx > 0:
            transition_offsets_ms.append(int(round(total_duration * 1000)))
        if (is_threejs_3d or is_vox_editorial or is_explainer or is_blueprint or is_deepdive) and scene.get("stage_data_json"):
            try:
                st = json.loads(str(scene["stage_data_json"]))
                scene_trans = str(st.get("transition_fx") or "")
                if idx == 0 and st.get("visual_pack"):
                    detected_visual_pack = str(st["visual_pack"])
                for cue in st.get("sub_cues") or []:
                    sfx_k = str(cue.get("sfx") or "")
                    if sfx_k in valid_cue_sfx and float(cue.get("t", 0)) >= 0.0:
                        micro_cue_events.append((sfx_k, int(round((total_duration + float(cue["t"])) * 1000))))
                # Add whisper-subtle premium SFX right at each calm 3D icon cross-dissolve transition
                beat_sfx_cycle = ("woosh", "pop", "sparkle")
                for b_idx, ov in enumerate(st.get("cue_overlays") or []):
                    b_st = float(ov.get("start") or 0.0)
                    if b_idx >= 1 and b_st >= 0.4:
                        micro_cue_events.append((beat_sfx_cycle[b_idx % len(beat_sfx_cycle)], int(round((total_duration + b_st) * 1000))))
            except Exception:
                pass
        scene_transitions.append(scene_trans)
        total_duration += dur
        clip_dur = dur + (xfade_sec if idx < len(scenes) - 1 else 0.0)
        frames = max(30, int(round(clip_dur * 30)))
        scene_specs.append((idx, scene, dur, clip_dur, frames))

    def _encode_scene_pair(spec: tuple[int, dict[str, Any], float, float, int]) -> tuple[int, Path, Path]:
        idx, scene, dur, clip_dur, frames = spec
        order_no = int(scene["order_no"])
        visual_src = Path(scene["visual_path"]) if scene.get("visual_path") else None
        hud_png = settings.out_dir / "visuals" / f"script_{script_id}" / f"scene_{order_no:02d}.png"
        if not visual_src or not visual_src.exists():
            visual_src = hud_png
        if not visual_src.exists():
            raise FileNotFoundError(f"Visual missing for scene {order_no}: {visual_src}")

        clip_mp4 = clips_dir / f"scene_{order_no:02d}.mp4"
        is_source_clip = bool(scene.get("source_clip_path"))
        safe_dur = max(1.0, clip_dur)
        stage_meta: dict[str, Any] = {}
        if scene.get("stage_data_json"):
            try:
                loaded_st = json.loads(str(scene["stage_data_json"]))
                if isinstance(loaded_st, dict):
                    stage_meta = loaded_st
            except Exception:
                stage_meta = {}
        use_punch = bool(stage_meta.get("punch_zoom"))
        emoji_gif_path = Path(str(stage_meta.get("hero_emoji_gif") or "")) if stage_meta.get("hero_emoji_gif") else None
        has_anim_emoji = bool(emoji_gif_path and emoji_gif_path.exists() and emoji_gif_path.suffix.lower() == ".gif")
        emoji_x = 68 if str(stage_meta.get("host_side") or "right") == "right" else 894
        host_x = 44 if str(stage_meta.get("host_side") or "right") == "left" else 858
        host_talk_png = settings.out_dir / "visuals" / f"script_{script_id}" / f"host_talk_{order_no:02d}.png"
        has_talk_sprite = bool(host_talk_png.exists() and stage_meta.get("show_host_pip") and not is_source_clip)

        if use_punch and not is_source_clip:
            # Beat-hit kinetic punch-zoom (1.0 -> 1.11 -> 1.04) for energetic live-video feel
            ae_motion = (
                "scale=w='1080+118*abs(sin(t*0.72))':h='1920+210*abs(sin(t*0.72))'"
                ":eval=frame,crop=1080:1920:(iw-1080)/2:(ih-1920)/2,vignette=PI/6.0"
            )
        elif idx % 2 == 0:
            ae_motion = (
                f"scale=w='1080+88*min(1\\,t/{safe_dur:.2f})':h='1920+156*min(1\\,t/{safe_dur:.2f})'"
                f":eval=frame,crop=1080:1920:(iw-1080)/2:(ih-1920)/2,vignette=PI/6.2"
            )
        else:
            ae_motion = (
                f"scale=w='1080+88*(1-min(1\\,t/{safe_dur:.2f}))':h='1920+156*(1-min(1\\,t/{safe_dur:.2f}))'"
                f":eval=frame,crop=1080:1920:(iw-1080)/2:(ih-1920)/2,vignette=PI/6.2"
            )

        if is_threejs_3d and visual_src.suffix.lower() == ".mp4" and not is_source_clip:
            # Finished full-bleed Three.js WebGL2 MP4 clip — pass through 1:1 with zero double HUD/vignette!
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-stream_loop", "-1",
                    "-i", str(visual_src),
                    "-t", f"{clip_dur:.3f}",
                    "-vf", "scale=1080:1920,setsar=1,fps=30,format=yuv420p",
                    "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                    str(clip_mp4),
                ]
            )
        elif visual_src.suffix.lower() in {".mp4", ".mov"} and hud_png.exists():
            bg_chain = (
                f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
                f"{ae_motion},fps=30"
                if is_source_clip
                else (
                    f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
                    f"{ae_motion},fps=30,"
                    + (
                        "eq=brightness=-0.02:contrast=1.08:saturation=1.04,"
                        if is_deepdive
                        else "eq=brightness=0.00:contrast=1.08:saturation=1.10,"
                    )
                    + "noise=alls=4:allf=t+u"
                )
            )
            if clean_cinema and order_no == 1:
                fade_out_st = max(1.2, min(2.6, clip_dur - 0.5))
                hud_chain = (
                    f"[1:v]format=rgba,"
                    f"fade=t=in:st=0.05:d=0.25:alpha=1,"
                    f"fade=t=out:st={fade_out_st:.2f}:d=0.35:alpha=1[hud]"
                )
            else:
                hud_chain = "[1:v]format=rgba[hud]"
            cue_ovs = [
                ov for ov in (stage_meta.get("cue_overlays") or [])
                if isinstance(ov, dict) and ov.get("path") and Path(str(ov["path"])).exists()
            ]
            if len(cue_ovs) >= 2:
                ff_cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(visual_src)]
                f_parts = [f"[0:v]{bg_chain}[bg]"]
                last_lbl = "[bg]"
                next_idx = 1
                xf_ov = 0.34
                for ci, ov in enumerate(cue_ovs):
                    ff_cmd.extend(["-loop", "1", "-i", str(ov["path"])])
                    st_t = max(0.0, float(ov.get("start") or 0.0))
                    en_t = max(st_t + 0.5, float(ov.get("end") or clip_dur + 1.0))
                    is_first = ci == 0
                    is_last = ci == len(cue_ovs) - 1
                    ov_lbl = f"[ov{ci}]"
                    out_lbl = f"[bov{ci}]"
                    fade_parts = ["format=rgba"]
                    win_st = 0.0 if is_first else max(0.0, st_t - xf_ov * 0.5)
                    win_en = (clip_dur + 0.5) if is_last else (en_t + xf_ov * 0.5)
                    if not is_first:
                        fade_parts.append(f"fade=t=in:st={win_st:.2f}:d={xf_ov:.2f}:alpha=1")
                    if not is_last:
                        fade_parts.append(f"fade=t=out:st={max(win_st + 0.2, win_en - xf_ov):.2f}:d={xf_ov:.2f}:alpha=1")
                    f_parts.append(f"[{next_idx}:v]{','.join(fade_parts)}{ov_lbl}")
                    f_parts.append(
                        f"{last_lbl}{ov_lbl}overlay=0:0:shortest=1:enable='between(t,{win_st:.2f},{win_en:.2f})'{out_lbl}"
                    )
                    last_lbl = out_lbl
                    next_idx += 1
            else:
                ff_cmd = [
                    "ffmpeg", "-y",
                    "-stream_loop", "-1", "-i", str(visual_src),
                    "-loop", "1", "-i", str(hud_png),
                ]
                f_parts = [f"[0:v]{bg_chain}[bg]", hud_chain, "[bg][hud]overlay=0:0:shortest=1[bh]"]
                last_lbl = "[bh]"
                next_idx = 2
            if has_anim_emoji and emoji_gif_path is not None and not is_deepdive and not stage_meta.get("icons_3d"):
                ff_cmd.extend(["-ignore_loop", "0", "-i", str(emoji_gif_path)])
                f_parts.append(
                    f"[{next_idx}:v]fps=30,scale=118:118:force_original_aspect_ratio=decrease,format=rgba[emo]"
                )
                f_parts.append(f"{last_lbl}[emo]overlay={emoji_x}:444:shortest=1[bhe]")
                last_lbl = "[bhe]"
                next_idx += 1
            if has_talk_sprite and not is_explainer:
                ff_cmd.extend(["-loop", "1", "-i", str(host_talk_png)])
                f_parts.append(f"[{next_idx}:v]format=rgba[talk]")
                f_parts.append(
                    f"{last_lbl}[talk]overlay={host_x}:1690:shortest=1:enable='gt(sin(t*13.5),0.12)'[bht]"
                )
                last_lbl = "[bht]"
                next_idx += 1
            # Real-time voice-synced audio waveform VFX over live HD stock video scenes
            sc_audio_p = Path(scene["audio_path"]) if scene.get("audio_path") else None
            if (is_deepdive or is_explainer) and not is_source_clip and sc_audio_p and sc_audio_p.exists():
                wave_hex = str(stage_meta.get("accent_hex") or "#EF4444").lstrip("#")
                wave_y = 1838 if (is_deepdive or is_explainer) else 1810
                ff_cmd.extend(["-i", str(sc_audio_p)])
                f_parts.append(
                    f"[{next_idx}:a]aresample=44100,volume=1.35,showwaves=s=560x64:mode=p2p:rate=30:scale=cbrt:draw=full:colors=0x{wave_hex}@0.92,format=rgba[wavfx]"
                )
                f_parts.append(f"{last_lbl}[wavfx]overlay=(W-w)/2:{wave_y}:shortest=0[bhw]")
                last_lbl = "[bhw]"
                next_idx += 1
            f_parts.append(f"{last_lbl}format=yuv420p[vout]")
            f_cx = ";".join(f_parts)
            ff_cmd.extend(
                [
                    "-t", f"{clip_dur:.3f}",
                    "-filter_complex", f_cx,
                    "-map", "[vout]", "-an",
                    "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                    str(clip_mp4),
                ]
            )
            _run_ffmpeg(ff_cmd)
        elif visual_src.suffix.lower() in {".mp4", ".mov", ".webm"}:
            is_webm = visual_src.suffix.lower() == ".webm"
            if (is_vox_editorial or is_explainer or is_blueprint or is_deepdive or is_tier_compare or is_geomap or is_protocol) and is_webm and not is_source_clip:
                # Play Playwright-rendered stage WebM 1:1 from near-zero (never seek +1.25s or vignette/zoom-crop!)
                _run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-stream_loop", "-1",
                        "-ss", "0.04", "-i", str(visual_src),
                        "-t", f"{clip_dur:.3f}",
                        "-vf", "scale=1080:1920,setsar=1,fps=30,format=yuv420p",
                        "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                        str(clip_mp4),
                    ]
                )
            elif (order_no == 1 and clip_dur >= 5.2) or clip_dur >= 7.2:
                first_dur = 3.0 if order_no == 1 else clip_dur * 0.50
                sub_durs = [first_dur, max(1.8, clip_dur - first_dur)]
                sub_clips: list[Path] = []
                for s_i, s_dur in enumerate(sub_durs):
                    sub_pad = s_dur + (XFADE_SEC if s_i == 0 else 0.0)
                    sub_mp4 = clips_dir / f"scene_{order_no:02d}_sub{s_i+1}.mp4"
                    seek_sec = (1.25 if s_i == 0 else 4.60) if is_webm else (s_i * 1.6) % 3.2
                    if s_i == 0:
                        cam = (
                            f"scale=w='1080+76*min(1\\,t/{max(0.8, sub_pad):.2f})':"
                            f"h='1920+136*min(1\\,t/{max(0.8, sub_pad):.2f})':eval=frame,"
                            f"crop=1080:1920:(iw-1080)/2:(ih-1920)/2,vignette=PI/6.5"
                        )
                    else:
                        cam = (
                            f"scale=w='1080+90*(1-min(1\\,t/{max(0.8, sub_pad):.2f}))':"
                            f"h='1920+160*(1-min(1\\,t/{max(0.8, sub_pad):.2f}))':eval=frame,"
                            f"crop=1080:1920:(iw-1080)/3:(ih-1920)/2,eq=contrast=1.04:saturation=1.08,vignette=PI/6.5"
                        )
                    _run_ffmpeg(
                        [
                            "ffmpeg", "-y", "-stream_loop", "-1",
                            "-ss", f"{seek_sec:.2f}", "-i", str(visual_src),
                            "-t", f"{sub_pad:.3f}",
                            "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,{cam},fps=30,format=yuv420p",
                            "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                            str(sub_mp4),
                        ]
                    )
                    sub_clips.append(sub_mp4)
                _concat_with_xfade(sub_clips, sub_durs, clip_mp4, bitrate=preset["clip"])
            else:
                vf_body = (
                    f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
                    f"{ae_motion},fps=30,format=yuv420p"
                )
                seek_single = 1.25 if is_webm else 0.0
                _run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-stream_loop", "-1",
                        "-ss", f"{seek_single:.2f}", "-i", str(visual_src),
                        "-t", f"{clip_dur:.3f}",
                        "-vf", vf_body,
                        "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                        str(clip_mp4),
                    ]
                )
        else:
            vf = _zoompan_filter(str(scene.get("motion") or "zoom_in_slow"), frames)
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(visual_src),
                    "-t", f"{clip_dur:.3f}",
                    "-vf", vf,
                    "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                    str(clip_mp4),
                ]
            )

        poster_png = settings.out_dir / "visuals" / f"script_{script_id}" / f"poster_{script_id}.png"
        if order_no == 1 and not (is_threejs_3d or is_vox_editorial or is_explainer or is_blueprint or is_deepdive or is_tier_compare or is_geomap or is_protocol) and poster_png.exists():
            poster_clip = clips_dir / "poster_intro.mp4"
            clip_with_poster = clips_dir / "scene_01_poster_mix.mp4"
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(poster_png),
                    "-t", "0.420",
                    "-vf", (
                        "scale=w='1080+36*min(1\\,t/0.42)':h='1920+64*min(1\\,t/0.42)':eval=frame,"
                        "crop=1080:1920:(iw-1080)/2:(ih-1920)/2,fps=30,format=yuv420p"
                    ),
                    "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                    str(poster_clip),
                ]
            )
            body_trimmed = clips_dir / "scene_01_body_trim.mp4"
            body_dur = max(0.8, clip_dur - 0.14)
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(clip_mp4),
                    "-t", f"{body_dur:.3f}",
                    "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                    str(body_trimmed),
                ]
            )
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(poster_clip), "-i", str(body_trimmed),
                    "-filter_complex", "[0:v][1:v]xfade=transition=dissolve:duration=0.28:offset=0.14,fps=30,format=yuv420p[vout]",
                    "-map", "[vout]", "-an", "-c:v", "h264_videotoolbox", "-b:v", preset["clip"],
                    str(clip_with_poster),
                ]
            )
            shutil.move(str(clip_with_poster), str(clip_mp4))

        audio_src = Path(scene["audio_path"]) if scene.get("audio_path") else None
        source_clip = Path(scene["source_clip_path"]) if scene.get("source_clip_path") else None
        source_wav = source_clip.with_suffix(".wav") if source_clip else None
        audio_mix_mode = str(scene.get("audio_mix_mode") or "tts_only")
        voice_wav = clips_dir / f"voice_{order_no:02d}.wav"

        has_tts = bool(audio_src and audio_src.exists())
        has_src_wav = bool(source_wav and source_wav.exists())

        if audio_mix_mode == "source_original" and has_src_wav:
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(source_wav),
                    "-af", f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},aresample=44100",
                    "-ac", "2", "-c:a", "pcm_s16le",
                    str(voice_wav),
                ]
            )
        elif audio_mix_mode == "voiceover_over_ducked_source" and has_tts and has_src_wav:
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(audio_src), "-i", str(source_wav),
                    "-filter_complex",
                    (
                        f"[0:a]apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},aresample=44100,asplit=2[t1][t2];"
                        f"[1:a]apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},aresample=44100,volume=0.35[src];"
                        f"[src][t2]sidechaincompress=threshold=0.02:ratio=6:attack=35:release=300[sduck];"
                        f"[t1][sduck]amix=inputs=2:duration=first:normalize=0[outa]"
                    ),
                    "-map", "[outa]", "-ac", "2", "-c:a", "pcm_s16le",
                    str(voice_wav),
                ]
            )
        elif has_tts:
            fade_out_st = max(0.05, dur - 0.015)
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(audio_src),
                    "-af", (
                        f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},"
                        f"afade=t=in:st=0:d=0.012,afade=t=out:st={fade_out_st:.3f}:d=0.015,"
                        "aresample=44100"
                    ),
                    "-ac", "2", "-c:a", "pcm_s16le",
                    str(voice_wav),
                ]
            )
        else:
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", f"{dur:.3f}", "-c:a", "pcm_s16le",
                    str(voice_wav),
                ]
            )
        return idx, clip_mp4, voice_wav

    scene_clips_map: dict[int, Path] = {}
    voice_clips_map: dict[int, Path] = {}
    with heavy_stage_lock:
        completed_clips = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(3, max(1, len(scene_specs)))) as clip_pool:
            clip_futs = [clip_pool.submit(_encode_scene_pair, sp) for sp in scene_specs]
            for fut in concurrent.futures.as_completed(clip_futs):
                s_idx, c_mp4, v_wav = fut.result()
                scene_clips_map[s_idx] = c_mp4
                voice_clips_map[s_idx] = v_wav
                completed_clips += 1
                if progress_cb:
                    pct = 74 + int(round((completed_clips / max(1, len(scenes))) * 12))
                    progress_cb(pct, f"FFmpeg clip {completed_clips}/{len(scenes)}")

        scene_clips = [scene_clips_map[i] for i in range(len(scenes))]
        voice_clips = [voice_clips_map[i] for i in range(len(scenes))]

        if progress_cb:
            progress_cb(88, "Joining scene transitions & audio")
        # Join scene clips with smooth xfade transitions
        raw_video = work_dir / "video_raw.mp4"
        _concat_with_xfade(
            scene_clips,
            scene_durations,
            raw_video,
            bitrate=preset["concat"],
            xfade_sec=xfade_sec,
            trans_override=None,
            transitions=scene_transitions,
        )

        # Concat voice clips cleanly; avoid double-compressing native Gemini studio voices
        a_list = work_dir / "voice_concat.txt"
        a_list.write_text("\n".join(f"file '{a.resolve()}'" for a in voice_clips), encoding="utf-8")
        voice_mix = work_dir / "voice_full.wav"
        # Surgical 12 kHz double-notch + 4-stage lowpass (-48 dB/oct brick wall) physically kills
        # Gemini 24 kHz TTS Nyquist ringing spikes (12.0 kHz) by >100 dB while preserving crisp speech.
        vocal_af = (
            "highpass=f=72,"
            "bandreject=f=12000:t=h:w=1400,bandreject=f=12000:t=h:w=1400,"
            "lowpass=f=8200,lowpass=f=8200,lowpass=f=7800,lowpass=f=7800,"
            "aresample=44100"
        )
        _run_ffmpeg(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(a_list),
                "-af", vocal_af,
                "-c:a", "pcm_s16le",
                str(voice_mix),
            ]
        )

        # Build audio master: voice + sidechain-ducked mood-matched BGM + auto-synthesized transition SFX + loudnorm
        bgm_track = _select_bgm_track(
            visual_style="threejs_3d"
            if is_threejs_3d
            else (
                "vox_editorial"
                if is_vox_editorial
                else (
                    "blueprint_workbench"
                    if is_blueprint
                    else (
                        "protocol_blueprint"
                        if is_protocol
                        else (
                            "geo_map_story"
                            if is_geomap
                            else (
                                "tier_compare"
                                if is_tier_compare
                                else ("deep_dive_long" if is_deepdive else ("explainer_clone" if is_explainer else "cinematic_cards"))
                            )
                        )
                    )
                )
            ),
            visual_pack=detected_visual_pack,
        )
        sfx_key = "space_whoosh" if is_threejs_3d else ("page_flip" if is_vox_editorial else ("pop" if (is_blueprint or is_tier_compare) else ("click" if is_protocol else ("whoosh" if is_geomap else ("woosh" if (is_explainer or is_deepdive) else "whoosh")))))
        whoosh_sfx, _ = ensure_sfx_wav(sfx_key)
        if whoosh_sfx is None:
            whoosh_sfx, _ = ensure_sfx_wav("whoosh")
        bgm_vol = "0.055" if (is_blueprint or is_vox_editorial or is_threejs_3d or is_deepdive) else ("0.060" if (is_protocol or is_tier_compare or is_geomap or is_explainer) else "0.10")
        sfx_vol = "0.065" if (is_vox_editorial or is_threejs_3d or is_deepdive or is_explainer) else ("0.080" if (is_blueprint or is_tier_compare or is_protocol or is_geomap) else "0.14")
        # Voice-first broadcast Reels loudness: keeps narration crisp & punchy (-13.5 LUFS, peak ~ -1.2 dBFS)
        loudnorm_af = "loudnorm=I=-13.2:LRA=6:TP=-1.0,alimiter=limit=0.92:attack=5:release=60"
        mixed_audio = work_dir / "audio_master.wav"

        audio_cmd = ["ffmpeg", "-y", "-i", str(voice_mix)]
        filter_parts: list[str] = ["[0:a]aresample=44100,volume=1.18,asplit=2[v1][v2]"]
        mix_inputs = ["[v1]"]
        next_in = 1

        if bgm_track and bgm_track.exists():
            audio_cmd.extend(["-stream_loop", "-1", "-i", str(bgm_track)])
            # Carve out bass rumble & vocal presence range so BGM stays silky, quiet, and never drones/pumps
            filter_parts.append(
                f"[{next_in}:a]aresample=44100,highpass=f=120,lowpass=f=1800,volume={bgm_vol}[bgm];"
                f"[bgm][v2]sidechaincompress=threshold=0.015:ratio=5:attack=60:release=550[ducked]"
            )
            mix_inputs.append("[ducked]")
            next_in += 1

        if whoosh_sfx.exists() and transition_offsets_ms:
            for s_idx, delay_ms in enumerate(transition_offsets_ms):
                audio_cmd.extend(["-i", str(whoosh_sfx)])
                filter_parts.append(
                    f"[{next_in}:a]aresample=44100,volume={sfx_vol},adelay={delay_ms}|{delay_ms}[sfx{s_idx}]"
                )
                mix_inputs.append(f"[sfx{s_idx}]")
                next_in += 1

        # Only allow subtle, non-fatiguing studio cues (BAN harsh typing/electric_spark/boom/data_beep/coin_drop over speech!)
        subtle_allowed_sfx = {"pop", "page_flip", "woosh", "whoosh", "sparkle", "bell_soft"}
        filtered_cues: list[tuple[str, int]] = []
        last_sfx_ms = -2500
        for sfx_k, delay_ms in sorted(micro_cue_events, key=lambda x: x[1]):
            if sfx_k not in subtle_allowed_sfx:
                continue
            if delay_ms - last_sfx_ms < 4500:
                continue
            filtered_cues.append((sfx_k, delay_ms))
            last_sfx_ms = delay_ms

        if (is_threejs_3d or is_vox_editorial or is_explainer or is_blueprint or is_deepdive) and filtered_cues:
            for c_idx, (sfx_k, delay_ms) in enumerate(filtered_cues[:10]):
                sfx_file, s_vol_f = ensure_sfx_wav(sfx_k)
                if sfx_file and sfx_file.exists():
                    # Whisper-subtle studio accent (max 0.045 so narration always stays 100% dominant!)
                    low_vol = min(float(s_vol_f), 0.045)
                    audio_cmd.extend(["-i", str(sfx_file)])
                    filter_parts.append(
                        f"[{next_in}:a]aresample=44100,volume={low_vol:.3f},adelay={delay_ms}|{delay_ms}[csfx{c_idx}]"
                    )
                    mix_inputs.append(f"[csfx{c_idx}]")
                    next_in += 1

        audio_cmd.extend(["-t", f"{total_duration:.3f}"])
        if len(mix_inputs) > 1:
            filter_parts.append(
                f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0,"
                f"{loudnorm_af},aresample=44100[outa]"
            )
            audio_cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[outa]"])
        else:
            audio_cmd.extend(["-af", f"{loudnorm_af},aresample=44100"])

        audio_cmd.extend(["-c:a", "pcm_s16le", str(mixed_audio)])
        _run_ffmpeg(audio_cmd)

        if progress_cb:
            progress_cb(91, "Encoding VideoToolbox H.264 MP4")
        render_uid = uuid.uuid4().hex[:6]
        final_mp4 = work_dir / f"projukti_reel_{script_id}_{render_uid}.mp4"
        if effective_burn_captions:
            # Build Chromium-shaped RGBA PNG caption overlay track
            cap_concat = build_caption_overlay_concat(
                script_id=script_id,
                out_dir=work_dir,
                total_duration=total_duration,
                font_scale=font_scale,
                use_mlx_whisper=effective_whisper,
                style_mode=(
                    "threejs_3d_cinema_bottom"
                    if is_threejs_3d
                    else (
                        "vox_editorial_bottom"
                        if is_vox_editorial
                        else (
                            "crimson_deepdive_bottom"
                            if (is_deepdive or is_explainer)
                            else "classic_bottom"
                        )
                    )
                ),
            )
            overlay_y = (
                1485
                if (is_vox_editorial or is_threejs_3d)
                else (
                    1425
                    if is_deepdive
                    else (1480 if is_explainer else (1420 if is_blueprint else max(1260, 1920 - margin_v - 210)))
                )
            )
            post_grade = (
                "unsharp=3:3:0.18:3:3:0.0,eq=contrast=1.02:saturation=1.03,"
                if (is_threejs_3d or is_vox_editorial or is_explainer or is_blueprint or is_deepdive)
                else preset["grade"]
            )
            _run_ffmpeg(
                [
                    "ffmpeg", "-y",
                    "-i", str(raw_video),
                    "-f", "concat", "-safe", "0", "-i", str(cap_concat),
                    "-i", str(mixed_audio),
                    "-filter_complex",
                    f"[1:v]fps=30,format=rgba[cap];[0:v][cap]overlay=0:{overlay_y}:eof_action=pass,{post_grade}format=yuv420p[vout]",
                    "-map", "[vout]", "-map", "2:a:0",
                    "-c:v", "h264_videotoolbox", "-b:v", preset["final"], "-pix_fmt", "yuv420p",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                    "-g", "30", "-keyint_min", "30",
                    "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart",
                    "-shortest",
                    str(final_mp4),
                ]
            )
        else:
            # Clean cinema export without duplicate caption overlay
            _run_ffmpeg(
                [
                    "ffmpeg", "-y",
                    "-i", str(raw_video),
                    "-i", str(mixed_audio),
                    "-vf", f"{preset['grade']}format=yuv420p",
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "h264_videotoolbox", "-b:v", preset["final"], "-pix_fmt", "yuv420p",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                    "-g", "30", "-keyint_min", "30",
                    "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart",
                    "-shortest",
                    str(final_mp4),
                ]
            )

        # High-CTR cover thumbnail matching video title (poster cover or frame 0)
        thumb_jpg = work_dir / f"thumb_{script_id}_{render_uid}.jpg"
        poster_png = settings.out_dir / "visuals" / f"script_{script_id}" / f"poster_{script_id}.png"
        if poster_png.exists():
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(poster_png),
                    "-frames:v", "1", "-q:v", "2", "-update", "1",
                    str(thumb_jpg),
                ]
            )
        else:
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-ss", "0.0", "-i", str(final_mp4),
                    "-frames:v", "1", "-q:v", "2", "-update", "1",
                    str(thumb_jpg),
                ]
            )

    final_dur = probe_duration_sec(final_mp4)
    # Automatically reclaim heavy intermediate clips/raw tracks while keeping final MP4, thumb & scene media intact
    for tmp_dir_name in ("clips", "caption_frames"):
        shutil.rmtree(work_dir / tmp_dir_name, ignore_errors=True)
    for tmp_file_name in (
        "video_raw.mp4",
        "voice_full.wav",
        "audio_master.wav",
        "voice_concat.txt",
        "captions.txt",
        "captions_concat.txt",
    ):
        (work_dir / tmp_file_name).unlink(missing_ok=True)
    # Reclaim disposable per-script HTML/PNG visual intermediates while keeping global 3D/emoji/brand/SFX caches
    try:
        from engine.vfx_assets import cleanup_script_temp_assets

        cleanup_script_temp_assets(script_id, remove_html=True, remove_previews=True)
    except Exception:
        pass
    render_id = sqlite_store.execute(
        """
        INSERT INTO renders (
            script_id, final_mp4, thumbnail_path, captions_ass_path,
            duration_sec, resolution, status, created_at
        ) VALUES (?, ?, ?, ?, ?, '1080x1920', 'rendered', ?)
        """,
        (script_id, str(final_mp4), str(thumb_jpg), ass_path_str, final_dur, utcnow_iso()),
    )
    sqlite_store.execute(
        "UPDATE scripts SET status = 'rendered', updated_at = ? WHERE id = ?",
        (utcnow_iso(), script_id),
    )

    # Keep out/renders lean automatically: prune older duplicate MP4s for this script & any orphans
    from core.storage import cleanup_orphaned_script_dirs, prune_duplicate_renders

    prune_duplicate_renders(script_id, keep_latest=1)
    cleanup_orphaned_script_dirs()

    return {
        "render_id": render_id,
        "script_id": script_id,
        "final_mp4": str(final_mp4),
        "thumbnail_path": str(thumb_jpg),
        "captions_ass_path": ass_path_str,
        "duration_sec": final_dur,
        "resolution": "1080x1920",
    }
