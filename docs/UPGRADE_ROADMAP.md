# Projukti Reels — Updated Features & Future Upgrade Guide

This document summarizes all **Voice Cloning**, **Dynamic Explainer Clone Visuals (`explainer_clone`)**, and **Dashboard / Pipeline** features now active in the codebase, plus step-by-step instructions to unlock future quality upgrades.

---

## 1. What Was Upgraded & Now Active by Default

### A. Curated 2-Voice Native Bangla Studio Stack (`voice_s96wfse3hn7k` Primary + `voice_78doznkty8sp` Alternate)
| File | Role |
|---|---|
| `core/config.py`, `core/runtime.py` | `DEFAULT_TTS_PROVIDER = "auto"`, `DEFAULT_GEMINI_VOICE = "voice_s96wfse3hn7k"` (defaults cleanly to the YouTube-matched creator persona without Seed-VC or Piper overhead) |
| `agent/voice_stylist.py` | Curated 2-voice roster: **1. `voice_s96wfse3hn7k`** (`YT Tech Creator (MOpqSI81al8 Primary)` — mid-20s Dhaka male ~152 Hz condenser baritone, fluent ~4.5 syl/sec conversational cadence matched to `MOpqSI81al8`), **2. `voice_78doznkty8sp`** (`BD Calm Explainer (Reel Clone Default)` — warm calm authority). Includes `analyze_video_delivery_style()` & `design_voice_from_style()` for future YouTube/Facebook style profiling. |
| `engine/tts.py`, `core/ai_router.py` | Native bilingual Gemini TTS cascade (`gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` per-model cooldown → `gemini-3.1-flash-tts-preview` → `gemini-4-live` → `Edge-TTS` backup), natural conversational prompting (`style=""` on neutral to preserve human inflection, normalized multipliers/percentages/symbols), and single-pass warm studio broadcast mastering (`+1.2 dB @ 165 Hz` chest warmth without double compression). |

### B. Dynamic Real-Video Multi-Scene Motion Stage (`explainer_clone`)
| Component | Details |
|---|---|
| **Dynamic Scene Director** (`agent/scene_director.py`) | Eliminates static milestone card templates completely; assigns distinct consecutive layouts across **9 full-frame archetypes** (`hook_question`, `emblem_reveal`, `code_terminal`, `metric_surge`, `character_compare`, `step_checklist`, `numbered_circles`, `shield_summary`, `follow_cta`) and **6 atmospheric palettes** (`plum_gold`, `emerald_gold`, `bronze_gold`, `cobalt_cyan`, `violet_neon`, `crimson_ember`), plus `extract_speech_mouth_frames()` and `build_explainer_cue_timeline()`. |
| **Full-Frame Cinema Stage** (`engine/templates/explainer_stage.html`) | Removes `.tracker-card` (`শুরু/মূল নিয়ম/...`) completely in favor of a subtle `6px` top edge hairline, clean brand/topic chip (`y=34`), unobstructed karaoke band (`y=112..402`), and a spacious full-height `1260px` motion stage (`y=430..1690`) blending full-bleed Ken Burns dual-shot photography (`shot-a -> shot-b`), live typing IDE terminals, animated radial metric rings & bar races, split VS wipes, and selective expressive actor spotlights. |
| **Fast Multi-Shot Stock & Editorial Cuts** (`engine/stock.py`, `engine/visuals.py`, `engine/render.py`) | Fast Wikimedia Commons 1200px thumb search + capped Openverse fallback (`4.5s` timeout) supplies distinct real photography per scene, while `render.py` cycles editorial FFmpeg `xfade` transitions (`smoothleft`, `dissolve`, `fadefast`, `smoothright`, `smoothup`). |
| **Top Karaoke Captions** (`engine/captions.py`) | `style_mode="explainer_top"` renders 3–6 word clause-split Bangla phrases with crisp spoken white (`#F8FAFC`), active luminous gold (`#F6C851`), upcoming muted translucent pearl, and RMS energy pause-aware alignment (`_align_words_energy_aware`). |
### C. Phase 9: Automated Viral Gadget/Tech News Discovery & `40–80s` Full-Detail Automation
| Component | Details |
|---|---|
| **8 Verified Feeds + Full-Body Extraction** (`agent/scraper.py`) | Expands `DEFAULT_RSS_FEEDS` to `gsmarena`, `9to5mac`, `androidauthority`, `theverge`, `techcrunch`, `arstechnica`, `engadget`, and `hackernews`, capturing RSS `content:encoded` plus `fetch_full_article_context()` / `enrich_topic_with_article()` (`1,500–4,500` chars of verified specs, prices & benchmarks). |
| **Gadget & Comment-Magnet Ranker** (`agent/ranker.py`) | Boosts consumer gadgets, smartphones, chip/battery breakthroughs, AI releases, and security alerts while downranking cryptic single-word or B2B noise. |
| **40–80s Complete-Detail Reels** (`core/config.py`, `core/models.py`, `agent/script_gen.py`, `agent/qc_agent.py`) | Sets `MAX_REEL_SECONDS=78`, up to `10` scenes (`~45–75s`, `125–185` spoken words) covering hook, announcement, features/specs, numbers/pricing, honest pros/cons contrast, practical impact, and a comment-inviting debate CTA; QC validates cleanly up to `82s`. |
| **One-Click & Scheduled Auto-Production** (`scripts/run_pipeline.py`, `api/main.py`, `api/worker.py`, `dashboard/src/app/queue/page.tsx`) | Adds `auto_produce_latest_reel()`, `--auto` CLI flag, `POST /api/pipeline/auto-produce`, `auto_scrape` freshness inside Queue `Auto Reel`, and optional `AUTO_PRODUCE_INTERVAL_HOURS` scheduler. |

### D. Phase 10: Story Cohesion Engine, Topic-Dynamic Art Direction & Crisp Voice Polish
| Component | Details |
|---|---|
| **Narrative Story Arcs & Language Parity** (`agent/script_gen.py`) | `_select_story_arc()` tailors every script dynamically across `flagship_hardware`, `incident_drama`, `science_breakthrough`, `ai_dev_release`, and `human_story_guide` with causal scene-to-scene bridges, strict 100% Bangla card titles/pills when `language="bn"`, and unit/brand hygiene. |
| **5 Visual-Pack Worlds & Dynamic Compositions** (`agent/scene_director.py`, `engine/templates/explainer_stage.html`, `engine/visuals.py`, `engine/stock.py`) | `_select_visual_pack()` adapts surface framing, palette cycles, localized kickers, and composition rhythm per topic (`keynote_editorial`, `breaking_incident`, `science_magazine`, `dev_blueprint`, `cinema_story`) plus 3 non-boxed layouts (`cinema_fullbleed`, `spec_bento`, `story_timeline`), code/PHP stock screenshot filtering, and full-bleed motion photography coverage. |
| **Anti-Stretch Crisp Voice + Auto Cache Pruning** (`engine/tts.py`, `agent/voice_stylist.py`, `engine/render.py`) | Removes `<sigh>` & `...` vowel drawl, enforces same-voice duplicate-take retry, caps dead pauses (`>0.22s`) via FFmpeg `silenceremove`, gently normalizes slow single takes (`atempo <= 1.12`), and auto-prunes heavy intermediate render `clips/` & `video_raw.mp4` caches after every MP4 export. |

### E. Dashboard & CLI
- Queue Custom Video + Automated Viral News Generation + Settings (`DEFAULT_VISUAL_STYLE` / `DEFAULT_TTS_PROVIDER` / `DEFAULT_GEMINI_VOICE` / `MAX_REEL_SECONDS` / `AUTO_PRODUCE_INTERVAL_HOURS`), plus `--auto` / `--style` flags in `scripts/run_pipeline.py`.

---

## 2. How to Add Further Upgrades Later

### Upgrade 1 — Paid Cloud Instant Voice Replication (Fastest Inference, Zero Local GPU Load)
If upgrading either API tier later:
- **ElevenLabs IVC / PVC**: Upload a clean 20s speaker sample, add an `ELEVENLABS_API_KEY` field to `core/runtime.py` + adapter in `engine/tts.py`.
- **Gemini Paid Tier-1**: Once `GEMINI_API_KEY` is on Paid Tier 1+, `/api/voices` replication (`client.voices.create(type="replicated")`) works directly in `agent/voice_stylist.py` without hitting HTTP `403` or the 10 req/day Free Tier limit.

### Upgrade 2 — Domain-Specific Character Pose & Prop Library Extensions
Add new character themes, multi-actor dialogue layouts, or custom SVG holographic props (laptop coding, mobile app preview, animated chart bars) inside `render_explainer_emblem_svg()` (`agent/scene_director.py`) and `character_svg()` (`engine/templates/explainer_stage.html`).

### Upgrade 3 — Local M1 Whisper Word Alignment (`whisper-large-v3-turbo`)
Toggle `use_mlx_whisper=True` in Queue settings whenever on fast Wi-Fi (~1.6 GB one-time MLX weights download) for hyper-accurate Whisper word timestamps on imported/non-Edge audio sources.

---

## 3. Phase 11 — Automation Reliability & Safety Upgrade (implemented 2026-12-25)

| Area | What changed |
|---|---|
| Idempotent queue | `jobs.dedupe_key` + partial unique index for active jobs; repeated scheduler ticks / restart re-checks cannot enqueue the same occurrence twice. |
| Missed autopilot slots | Exact-minute matching replaced by a 15-minute catch-up window; fired marker is written only after the job insert succeeds. |
| Scheduled publishing | Atomic claim, attempt counter, bounded transient auto-retry (1m → 4m, max 3), permanent-error fast fail, original mode honored, placeholder removed only after success. |
| Crash recovery | Interrupted running jobs are failed; queued publication placeholders are reconciled. Uncertain live uploads go to manual verification instead of an automatic duplicate post. |
| Data retention | Any render with publication/group-share history or an active job is protected from automatic pruning (prevents cascade loss + FK publish failures). |
| DB performance | Added indexes for queue status, scheduled publications, render/scene lookups and topic category. |
| CI hardening | Actions pinned to full commit SHAs, `contents: read`, concurrency, 30-minute timeouts, pnpm 11.17.0 parity. |
| Verification | 9 new tests; full suite **94 passed**, ruff passed; dashboard lint/tsc remained clean. |

Read the complete Bangla-friendly report with evidence, rollout checklist, KPIs and P0–P3 next steps: [AUTOMATION_RELIABILITY_UPGRADE.md](AUTOMATION_RELIABILITY_UPGRADE.md).
