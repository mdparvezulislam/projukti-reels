# Projukti Reels — Master Architecture & Implementation Plan

> **Target Host:** Mac Mini (Apple Silicon M1, 8 GB Unified Memory, macOS 27.2.1 arm64)  
> **Primary Language:** Bangla (`bn-BD`) with per-reel English (`en-US`) toggle  
> **Target Platforms:** YouTube Shorts (`videos.insert`) & Facebook Page Reels (`Meta Graph API v27.0`)  
> **Default Safety:** Sandbox / Dry-Run publishing until live credentials are configured and enabled

---

## 1. Understanding Summary

- **Goal:** Build a 100% automated, copyright-safe vertical tech reel (`1080×1920`) pipeline with a local Next.js 16 studio dashboard for review, editing, QC, scheduling, and publishing.
- **Core Pipeline:** Trend & Subtitle Scraping → DuckDB Hook/Word Mining → Hybrid AI Topic Ranking → Strict JSON Script & Storyboard → TTS Audio & Word-Level Timestamps → Programmatic Tech UI Templates + Licensed B-Roll → FFmpeg `h264_videotoolbox` Render + Auto-Ducking BGM + Safe-Zone `.ass` Captions → Multimodal Gemini QC + pHash Copyright Guard + Auto-Fix Loop → Scheduled Shorts/Reels Publishing.
- **Key Hardware Constraint (8 GB M1):** Peak RAM must stay under ~5.5 GB by running heavy local models (`ollama qwen3.5:4b`, `mlx-whisper`, `Playwright + FFmpeg`) **sequentially** with explicit model unloading (`keep_alive: 0`) and avoiding 7B+ local LLMs or 12B local FLUX models.
- **Explicit Non-Goals (MVP):** Multi-tenant cloud SaaS hosting, celebrity voice cloning, third-party clip re-uploads, or mandatory Redis/Kubernetes clusters.

---

## 2. Design Approaches Considered

| Option | Architecture | Pros | Trade-offs | Verdict |
|---|---|---|---|---|
| **A (Chosen)** | **SQLite WAL (OLTP) + DuckDB (Analytics) + Python Async Worker + Playwright Motion Engine + Next.js 16** | Zero Redis daemon, zero DuckDB lock crashes, fits 8 GB M1 safely, 100% open-source Playwright Bangla rendering, fast M1 VideoToolbox encode | Sequential heavy jobs (1 active render at a time — ideal for 2–10 reels/day) | **Selected** |
| **B** | Redis + `arq` + Remotion + single DuckDB file | Native multi-worker Redis queue & React spring physics | Requires Redis service, Remotion commercial license rules, DuckDB single-writer lock conflicts | Rejected |
| **C** | Pure Cloud Managed Agents + Cloud Video/TTS | Zero local RAM pressure | High recurring API cost per reel; loses free local M1 VideoToolbox + Edge-TTS speed | Rejected |

---

## 3. Verified 2026 Tech Stack

| Layer | Technology | Version / Model | Notes |
|---|---|---|---|
| **Runtime** | Python (`uv`) + Node.js (`pnpm`) | Python 3.14, Node 26, pnpm 11 | Native Apple Silicon `arm64` |
| **Local LLM** | Ollama (optional, auto-fallback) | `qwen3.5:4b` (~2.8 GB Q4) | Unloaded (`keep_alive: "0"`) before whisper/render; falls back to `gemini-3.5-flash-lite` |
| **Cloud AI** | `google-genai >= 3.8.0` (Interactions API) | `gemini-4-hydrogen` (scripts/storyboard/QC), `gemini-3.5-flash-lite` (ranking), `gemini-decision-1` (`v1beta` calibrated QC), `gemini-nano-banana-2.1` (optional B-roll) | Strict Pydantic JSON Schema via `response_format` |
| **Databases** | SQLite (WAL) + DuckDB | `db/projukti.db` + `db/analytics.duckdb` | SQLite for concurrent state/queue; DuckDB for 1M+ word/subtitle mining |
| **Scrapers** | `feedparser`, `httpx`, `yt-dlp`, `beautifulsoup4` | RSS + GitHub Trending + HackerNews + YT subtitles | Respectful rate limits & metadata-only inspiration |
| **TTS** | `edge-tts` (default free) + `gemini-3.8-flash-tts` (premium toggle) | `bn-BD-NabanitaNeural`, `bn-BD-PradeepNeural`, `en-US-GuyNeural` | Exact `ffprobe` audio duration measurement per scene |
| **STT / Captions** | `mlx-whisper` (M1 Metal GPU) + `edge-tts` WordBoundary | `whisper-large-v3-turbo` (4-bit/8-bit MLX) | Word-level timestamps exported to Reels-safe `.ass` subtitles |
| **Visuals** | Playwright Chromium + Pexels API + Gemini Nano Banana 2.1 | `1080×1920` @ 30fps | 70%+ programmatic HTML/CSS/SVG templates; 30% tracked stock/AI |
| **Video Engine** | `ffmpeg` 9.0.1 | `h264_videotoolbox`, `sidechaincompress`, `loudnorm`, `ass` | Hardware-accelerated M1 GPU encode |
| **Copyright Guard** | `imagehash` (pHash) + SQLite Asset Ledger + `gemini-decision-1` | Per-asset `license_type` & `source_url` | Blocks near-duplicate frames & watermarked footage |
| **Backend API** | FastAPI + Uvicorn (1 worker) + APScheduler | Async worker loop + SSE/polling status | Single-process safe DB writes |
| **Dashboard** | Next.js 16 + React 19 + Tailwind CSS v4 + `shadcn/ui` | App Router, CSS `@theme` tokens | Dark broadcast studio UI (`DESIGN.md`) |
| **Publishers** | YouTube Data API v3 + Meta Graph API `v27.0` | `videos.insert` + `/{page-id}/video_reels` | `< 60s` default Shorts rule; Sandbox mode by default |

---

## 4. System Architecture & Data Flow

```text
[1. Scrapers: RSS / HN / GitHub / YT Subtitles]
        │
        ├──▶ DuckDB (analytics.duckdb): subtitle_corpus, word_candidates (n-grams, hook scores)
        │
        ▼
[2. Ranker: Ollama qwen3.5:4b / Gemini 3.5 Flash-Lite]
        │  Scores viral potential + originality + copyright safety
        ▼
[3. Script & Storyboard: Gemini 4 Hydrogen (Interactions API + Pydantic JSON)]
        │  Outputs title, language (bn/en), hook, 4-8 scenes, template types, visual prompts
        ▼
[4. Audio & Captions: Edge-TTS / Gemini 3.8 Flash-TTS + ffprobe + mlx-whisper]
        │  Measures exact audio duration per scene -> updates scene.duration_sec -> builds .ass
        ▼
[5. Visual Engine: Playwright 1080x1920 Templates (70%) + Pexels/Nano Banana B-Roll (30%)]
        │  Tracks every asset in SQLite assets(license_type, source_url, copyright_safe)
        ▼
[6. FFmpeg M1 Assembly: scale/crop/zoompan + sidechaincompress BGM + .ass + h264_videotoolbox]
        │
        ▼
[7. QC & Copyright Guard: 3 Frame Samples + Transcript -> Gemini Decision 1 + pHash Check]
        │  Pass -> ready_to_publish | Fail -> write out/qc_fix/<id>/run-batch-render.sh & retry (max 2x)
        ▼
[8. Auto Publisher (APScheduler): YouTube Shorts API v3 + Facebook Reels Graph API v27.0]
```

---

## 5. Database Architecture (SQLite WAL + DuckDB)

### 5.1 Operational State (`db/projukti.db` — SQLite WAL)
- `topics`: `id`, `source`, `title`, `url` (unique), `raw_text`, `viral_score`, `copyright_risk`, `status`, `created_at`
- `scripts`: `id`, `topic_id`, `title`, `language` (`bn`/`en`), `hook`, `body_json`, `scene_count`, `status` (`draft`/`approved`/`rendered`/`rejected`), `created_at`, `updated_at`
- `scenes`: `id`, `script_id`, `order_no`, `narration_text`, `visual_prompt`, `template_type`, `motion`, `duration_sec`, `audio_path`, `visual_path`
- `assets`: `id`, `scene_id`, `asset_type` (`image`/`video`/`bgm`/`sfx`), `path`, `license_type`, `source_url`, `copyright_safe`, `created_at`
- `renders`: `id`, `script_id`, `final_mp4`, `thumbnail_path`, `duration_sec`, `resolution`, `qc_score`, `qc_passed`, `llm_fix_notes`, `fix_script_path`, `phash_signature`, `status`, `created_at`
- `publications`: `id`, `render_id`, `platform` (`youtube`/`facebook`), `mode` (`sandbox`/`live`), `post_id`, `url`, `scheduled_for`, `posted_at`, `status`, `error_message`
- `jobs`: `id`, `job_type`, `payload_json`, `status` (`queued`/`running`/`completed`/`failed`), `attempts`, `logs`, `created_at`, `updated_at`
- `settings`: `key`, `value_encrypted_or_plain`, `is_secret`, `updated_at`

### 5.2 Analytical Corpus (`db/analytics.duckdb` — DuckDB)
- `subtitle_corpus`: `id`, `video_id`, `channel`, `title`, `language`, `transcript_text`, `fetched_at`
- `word_candidates`: `id`, `topic_id`, `phrase`, `ngram_size`, `frequency`, `hook_strength`, `timestamp_sec`, `source_subtitle_id`, `created_at`

---

## 6. Visual & Caption Safety Specifications

1. **Programmatic Templates (`engine/visual_templates/`):**
   - `hook_title_card`: Kinetic bold Bangla/English headline + topic badge + animated accent bar.
   - `news_headline_card`: Editorial source card + key takeaway bullets + date/metric pill.
   - `code_diff_card`: Syntax-highlighted terminal/editor snippet with animated line reveal.
   - `metric_counter_card`: Animated benchmark bar/number counter (`2.4x Faster`, `8 GB RAM`).
   - `comparison_split_card`: Top/bottom `Before vs After` or `Local vs Cloud` contrast frame.
   - `cta_outro_card`: Channel branding + "Subscribe / Follow for Tech Updates" end card.
2. **Reels / Shorts Safe Zones (`1080×1920`):**
   - Top margin: `220px`, Bottom margin: `360px` (above YouTube/FB captions & buttons), Right margin: `140px` (clear of like/comment/share stack).
   - `.ass` subtitles centered in the lower-middle safe zone (`MarginV=380`, crisp dark outline + subtle box shadow, Bangla `Noto Sans Bengali` font).
3. **Copyright Guard Rules:**
   - Every visual asset requires `copyright_safe=True` and non-empty `license_type` (`original_template`, `pexels_free`, `gemini_generated`, `yt_audio_library`).
   - Local royalty-free BGM tracks stored in `assets/bgm/` with manifest metadata.
   - Frame `pHash` Hamming distance `< 6` against existing `renders.phash_signature` blocks duplicate re-renders/uploads.

---

## 7. Error Handling, Edge Cases & Testing Strategy

- **Ollama Unavailable / Memory Guard:** Health-check `http://127.0.0.1:11434`; if unavailable, seamlessly route to `gemini-3.5-flash-lite`. Always send `keep_alive: 0` after Ollama calls.
- **Bangla Unicode & Font Rendering:** Bundle `Noto Sans Bengali` + `Hind Siliguri` + `Inter` + `JetBrains Mono` in `assets/fonts/` and verify Playwright/libass shaping renders conjuncts (যুক্তবর্ণ) without missing-glyph tofu boxes.
- **API Rate Limits / Missing Keys:** Exponential backoff retries for Gemini/Pexels/YouTube/Meta; if `GEMINI_API_KEY` or platform OAuth tokens are missing, fail gracefully with actionable dashboard warnings and keep Sandbox mode safe.
- **Audio/Video Drift:** Re-measure each TTS clip with `ffprobe`, clamp scene video length to exact audio duration (`+ 0.25s` pad), and verify final muxed duration `< 60s` by default.
- **Testing Matrix:**
  - `pytest` unit + integration tests (DB concurrency, JSON schema validation, pHash duplicate blocking, FFmpeg filter graph builder, Sandbox publisher, FastAPI endpoints).
  - Real end-to-end local render test producing a playable `1080×1920` MP4 reel verified with `ffprobe`.
  - Next.js `pnpm build`, `pnpm lint`, `tsc --noEmit`, plus **Playwright MCP** visual & console verification across `375px` mobile and `1440px` desktop viewports.

---

## 8. Decision Log

| # | Decision | Alternatives Considered | Rationale |
|---|---|---|---|
| 1 | `qwen3.5:4b` + `gemini-4-hydrogen` / `3.5-flash-lite` | `qwen2.5:7b` + `gemini-2.5-*` | 8 GB M1 RAM cannot hold 7B + render engines cleanly; `gemini-2.5-*` is deprecated in 2026 |
| 2 | Playwright HTML templates + Pexels + `gemini-nano-banana-2.1` | Local 12B `mflux` FLUX.1-schnell, Remotion | 12B FLUX (~9.5 GB) swaps/crashes on 8 GB M1; Playwright is 100% open-source with native Bangla font shaping |
| 3 | SQLite WAL + DuckDB split + Python async worker | Redis + `arq` + single DuckDB file | Zero Redis daemon overhead; eliminates DuckDB multi-process write-lock errors while keeping DuckDB analytics |
| 4 | `mlx-whisper` + `edge-tts` WordBoundary | `faster-whisper` CPU only | `mlx-whisper` runs natively on M1 Metal GPU |
| 5 | `edge-tts` (`bn-BD`) default + `gemini-3.8-flash-tts` optional | Paid TTS only | Free high-volume default with expressive cloud upgrade path |
| 6 | Next.js 16 + React 19 + Tailwind v4 + `shadcn/ui` | Next.js 15 / Tailwind v3 | Latest 2026 stack with native CSS `@theme` tokens and Turbopack |

---

## 9. Step-by-Step Implementation Roadmap

- **Phase 0 — Project Foundation & Environment:** `pyproject.toml` (`uv`), `.env.example`, `.gitignore`, folder layout, bundled Bangla/UI fonts, sample royalty-free BGM generator/assets, SQLite WAL + DuckDB schema & migrations, FFmpeg VideoToolbox smoke check.
- **Phase 1 — Scraper, Analytics & AI Pipeline:** `scraper.py` (RSS/HN/GitHub/YT subtitles), DuckDB word-candidate analyzer, `ranker.py` (Ollama `qwen3.5:4b` + Gemini 3.5 Flash-Lite), `script_gen.py` (`gemini-4-hydrogen` structured JSON).
- **Phase 2 — Audio, Captions & Visual Engine:** `tts.py` (`edge-tts` + optional `gemini-3.8-flash-tts` + `ffprobe`), `captions.py` (`mlx-whisper` + WordBoundary -> `.ass`), `visual_templates/` (6 animated Playwright `1080×1920` templates + Pexels/Nano Banana fetcher).
- **Phase 3 — FFmpeg Render & QC Guard:** `render.py` (`h264_videotoolbox`, `sidechaincompress`, `loudnorm`), `qc_agent.py` (`gemini-decision-1` + `gemini-4-hydrogen` frame check + `pHash` guard + `out/qc_fix/run-batch-render.sh`).
- **Phase 4 — FastAPI Backend & Async Worker:** REST + SSE API, SQLite job queue runner, APScheduler cron slots, `publisher.py` (YouTube Data API v3 + Meta Graph API v27.0 + Sandbox mode).
- **Phase 5 — Next.js 16 Studio Dashboard:** `DESIGN.md`, Next.js 16 + Tailwind v4 + `shadcn/ui`, all routes (`/queue`, `/studio/[id]`, `/renders`, `/publish`, `/analytics`, `/settings`), responsive 320px–1920px.
- **Phase 6 — End-to-End Verification & Polish:** `pytest` suite, live end-to-end sample Bangla tech reel render + `ffprobe` check, `pnpm build`/`lint`/`tsc`, Playwright MCP real-browser QA across mobile & desktop.
- **Phase 7 — Studio Hardening Upgrades (complete):**
  - `core/model_registry.py` — single alias registry (`get_model('script'|'image'|'tts'|'music'|...)`) with an ordered fallback chain, so upstream Gemini/Ollama renames are a one-line change instead of a repo-wide hunt.
  - `core/shop.py` — commerce brand (name, domain, CTA keyword, hashtags) generalized out of Unique Store BD/DAM into SQLite settings + `.env`, so any store can run the same pipeline.
  - Same-script pHash duplicate bypass — re-renders of one script are no longer blocked as "duplicates" while cross-script guards stay strict.
  - `api/worker.py` multi-track worker pool — non-RAM-bound jobs (publish, sync, QC) run in parallel while render/TTS stay serialized under `heavy_stage_lock`.
  - `POST /api/render/batch` — queue many QC-passed scripts in one call.
  - `core/events.py` + `/api/jobs/stream` SSE — dashboard live-jobs bar updates without polling.
  - DuckDB A/B hook variant tracking — `reach_metrics.hook_variant` + `ingest_group` columns, `by_variant` breakout in `/api/analytics` and the Analytics page, so competing hooks for the same source video compare on reach.
  - `ENABLE_LYRIA_BGM` — now functional: a Lyria 3.5 cinematic bed is generated once per day into `assets/bgm/generated/` and preferred for render mixing.
  - Dead code removed (`fetch_scene_broll`, `_fetch_open_stock_broll`, unused `AUTO_PUBLISH_ENABLED` / `TARGET_RESOLUTION` knobs).
  - `start.sh --prod/--check` — production run path plus a ruff + pytest + eslint + tsc pre-flight gate.
- **Phase 8 — Dynamic Real-Video Multi-Scene Engine & Natural 2-Voice Bangla Studio (complete):**
  - Default style `DEFAULT_VISUAL_STYLE = "explainer_clone"` upgraded cleanly (`agent/scene_director.py`, `engine/templates/explainer_stage.html`, `engine/visuals.py`, `engine/stock.py`, `engine/render.py`, `agent/script_gen.py`): removed the repetitive `.tracker-card` step-grid HUD box completely and expanded to **9 distinct full-frame animated layouts** (`hook_question`, `emblem_reveal`, `code_terminal`, `metric_surge`, `character_compare`, `step_checklist`, `numbered_circles`, `shield_summary`, `follow_cta`) across **6 color worlds** paired with fast dual-shot Wikimedia/Openverse photography (`Shot A -> Shot B` Ken Burns cuts) and varied FFmpeg `xfade` transitions.
  - Top word-by-word karaoke (`overlay=0:112`, `explainer_top` mode in `engine/captions.py` with spoken white / active gold `#F6C851` / upcoming translucent pearl) plus unobtrusive `6px` edge progress hairline (`y=0`) and spacious `1260px` motion stage (`y=430..1690`).
  - Curated 2-Voice Native Bangla Stack (`agent/voice_stylist.py`, `engine/tts.py`, `core/ai_router.py`): primary default **`voice_s96wfse3hn7k`** (`YT Tech Creator (MOpqSI81al8 Primary)`, matched to YouTube reference `MOpqSI81al8`) and secondary **`voice_78doznkty8sp`** (`BD Calm Explainer (Reel Clone Default)`), cascading seamlessly across `gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` (per-model quota tracking) → `gemini-3.1-flash-tts-preview` → `gemini-4-live` → Edge backup, with natural casual cadence (`style=""` on neutral turns, normalized numeric multipliers/percentages) and single-pass warm studio broadcast mastering.
  - Roadmap & future upgrade path (ElevenLabs IVC, Gemini Paid Tier-1 replication, custom prop packs, MLX Whisper alignment): documented in [UPGRADE_ROADMAP.md](docs/UPGRADE_ROADMAP.md).
- **Phase 9 — Automated Viral Tech/Gadget Discovery, Full-Article Enrichment & 40–80s Full-Detail Reels (complete):**
  - Expanded `agent/scraper.py` to 8 verified consumer tech/gadget RSS feeds (`gsmarena`, `9to5mac`, `androidauthority`, `theverge`, `techcrunch`, `arstechnica`, `engadget`, `hackernews`) + `fetch_full_article_context()` / `enrich_topic_with_article()` extracting up to `4,500` chars of specs, prices & benchmarks.
  - Upgraded `agent/ranker.py` for viral consumer gadgets/AI/updates, expanded `MAX_REEL_SECONDS=78` / QC `<= 82s` / `10` scenes max for meaningful `40–80s` complete coverage (`agent/script_gen.py`, `agent/scene_director.py`), and wired `auto_produce_latest_reel()` (`POST /api/pipeline/auto-produce`, `--auto`, `AUTO_PRODUCE_INTERVAL_HOURS`).
- **Phase 10 — Narrative Continuity, Topic-Dynamic Art Direction, Anti-Stretch Voice & Auto-Cleanup (complete):**
  - `agent/script_gen.py`: Topic-matched story arcs (`flagship_hardware`, `incident_drama`, `science_breakthrough`, `ai_dev_release`, `human_story_guide`) with causal continuity bridges and strict Bangla card parity.
  - `agent/scene_director.py` & `engine/templates/explainer_stage.html`: Topic-adaptive `VisualPackKey` art direction (`keynote_editorial`, `breaking_incident`, `science_magazine`, `dev_blueprint`, `cinema_story`) + 3 new non-boxed layouts (`cinema_fullbleed`, `spec_bento`, `story_timeline`), localized kickers, verified-stat metric gating, and code-screenshot stock blocking in `engine/stock.py`.
  - `engine/tts.py`, `agent/voice_stylist.py`, `engine/render.py`: Crisp anti-stretch normalization (`...` -> `,`, pause cap at `0.22s`, same-voice duplicate retry, `<=1.12x` slow-take tempo guard) + automatic intermediate clip cache pruning after export.
- **Phase 11 — Automation Reliability, Crash Recovery & CI Hardening (complete, 2026-12-25):**
  - Added active-job dedupe keys + partial unique index, atomic `scheduled -> queued` publication claims, bounded transient retries (1m → 4m, max 3) and permanent-error fast fail in `api/worker.py` / `core/db.py`.
  - Added restart reconciliation that removes confirmed duplicate placeholders, safely re-schedules never-started claims, and marks uncertain in-flight uploads for manual verification instead of auto double-posting; added 15-minute autopilot catch-up grace + dedupe.
  - Protected publication/group-share/active-job renders from duplicate-render pruning, added queue indexes and an active-job retry guard, pinned CI actions to commit SHAs, and added 9 reliability regression tests (94 total).
  - Full report, evidence, rollout checklist and next priorities: [AUTOMATION_RELIABILITY_UPGRADE.md](AUTOMATION_RELIABILITY_UPGRADE.md).
