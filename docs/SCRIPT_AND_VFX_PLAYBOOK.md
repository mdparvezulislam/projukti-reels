# Projukti Reels — Researched Scriptwriting, Bilingual Keywords & VFX Playbook

This playbook consolidates verified open-source tools, creator retention frameworks, and local M1 (8 GB) rendering practices integrated into Projukti Reels.

## 1. High-Retention Scriptwriting Architecture
Synthesized from **`Spotlight-Revenue/short-form-video-script-writer`**, Alex Hormozi, MrBeast, and Ali Abdaal tutorials:

| Beat | Timing | Purpose | Rule in `agent/script_gen.py` |
|---|---|---|---|
| **Pattern-Interrupt Hook** | `0–3s` | Stop the scroll immediately | Provocative question, bold contrast, or specific mistake — zero slow intros (`"চলুন জেনে নেওয়া যাক"` banned) |
| **Open Loop (Zeigarnik)** | `3–5s` | Prevent early swipe-off | Promise the biggest payoff later (`"৩ নম্বর কমান্ডটা বেশিরভাগ মানুষ ভুল করে!"`) |
| **Micro Re-Hooks & Value** | `5–7s` cadence | Hold APV through the middle | Short active sentences, **Contrast Pairs** (*সাধারণ বনাম স্মার্ট*), **Rule of Three**, concrete BD everyday scenarios (*অফিস ছুটির মেইল, কেক ব্যবসা, ইউটিউব চ্যানেল*) |
| **Show, Don't Tell** | Every tip | Instant practical utility | Always provide an exact copy-paste `/command`, flag, or prompt formula |
| **Reward + Choice CTA** | Final `5–8s` | Drive saves & comments | Specific choice question (`"কোনটা আজই ট্রাই করবে — /truth নাকি /human?"`) |

## 2. Bilingual Command & Keyword Highlighting (`engine/captions.py` + `deep_dive_stage.html`)
- **Rule**: Keep `/commands` (`/truth`, `/human`, `/redteam`, `/eli10`, `/futureyou`), CLI flags (`--flag`), tool names (`ChatGPT`, `Gemini`, `API`, `Python`, `ESP32`), and specs (`120Hz`, `$30`, `5000mAh`) in **exact literal English Latin letters**.
- **Phonetic Recovery**: `normalize_spoken_commands_in_text()` automatically converts spoken Bangla phonetics (`স্ল্যাশ ট্রুথ`, `স্ল্যাশ হিউম্যান`, `স্ল্যাশ রেডটিম`, `স্ল্যাশ ইএলআইটেন`, `স্ল্যাশ ফিউচারইউ`) back into literal `/command` badges inside rendered captions.
- **Visual Styles**:
  - `.cmd-chip` / `.inline-cmd`: Glowing monospace pill badge (crimson/amber) for slash commands & CLI flags.
  - `.en-kw` / `.inline-en`: Electric cyan bold badge for English technical keywords & specs inside Bangla text.

## 3. Videography, Animated Emojis & VFX Stack ($0 Local M1 8 GB)
- **Scene Direction**: `gemini-3.7-flash` (`direct_deep_dive_long_scenes`) maps every spoken line 1:1 to a unique `stage_mode`, `secret_chip`, `visual_query`, animated emoji, and non-repeating SFX cue.
- **Animated Emojis**: Google **Noto Emoji Animation** (`fonts.gstatic.com/s/e/notoemoji/latest/{cp}/512.gif`) cached locally in `assets/vfx/emoji/` via `engine/vfx_assets.py`.
- **Motion & VFX**:
  - Topic-matched HD stock video via Pixabay (`medium` preferred) + NASA public-domain B-ROLL (corporate logo bumpers filtered out).
  - Strict wall-clock HTTP deadline (`_download_bytes_with_deadline`) prevents throttled CloudFront stalls.
  - 6 Canvas 2D shaders (`radar_scan`, `hud_telemetry`, `shockwave_pulse`, `light_leak`, `confetti_burst`, `embers`) + cinema HUD corner brackets.
- **Studio Audio**: 28 auto-synthesized FFmpeg stereo WAV SFX cues (`engine/vfx_assets.py`) + sidechain-ducked mood BGM + `-15.5 LUFS` loudness normalization.

## 4. Multi-Page Publish & Auto-Cleanup Safety (`agent/publisher.py`)
- Never pass empty `final_mp4=""` into `Path("")` (which resolves to `.` and raises `[Errno 21] Is a directory: '.'`).
- `run_autopilot_rule()` groups enabled destinations per `render_id` and executes `publish_render(..., auto_cleanup=False)` before running `_cleanup_render_if_complete()` — local MP4 is purged **only after** all batch destinations and default targets publish successfully.
## 5. Permanent Visual-First House Standard (ALL Videos, ALL Agents)
- **Bottom Captions Only**: `explainer_clone` (`y=1480`) and `deep_dive_long` (`y=1425`) use bold glowing word-synced bottom captions (`crimson_deepdive_bottom` style) with `/command` & `[English]` badges. Talking host PiP sits cleanly **above** captions (`bottom: 472px`), live `showwaves` audio waveform dances **underneath** (`y=1838`).
- **Giant 3D Animated Icons on Every Scene**: `engine/fluent_3d_icons.py` (`ensure_scene_3d_icons()`) guarantees every scene displays **1–2 large animated Microsoft Fluent 3D PNG icons** (cached in `assets/vfx/3d_icons/`, MIT licensed) matching spoken Bangla/English concepts (`discipline`, `workout`, `ai`, `coding`, `security`, `money`, `trophy`, etc.) with procedural 3D SVG fallback (`$0`, offline-safe).
- **Minimal Text Rule**: `on_screen_headline` **2–4 words MAX**, `on_screen_subtext` **<= 44 chars** (never repeat narration sentences or duplicate pills). `Scene Sync Verifier` auto-injects missing 3D icons and flags wordy headlines (`> 7 words`).
- **Unique Opening Hook Footage**: `engine/stock.py` tracks `_recent_hooks.json` (last 20 Scene 1 clips) so consecutive Reels never open with the same image/clip.
- **Daily Resource Bank & Auto Cleanup**: `agent/resource_harvester.py` appends verified links, hooks, and missing 3D icon ideas to `docs/DAILY_RESOURCE_BANK.md`; `engine/render.py` runs `cleanup_script_temp_assets()` automatically after export (`0` leftover HTML temp files).
