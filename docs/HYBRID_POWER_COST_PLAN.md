# Hybrid Local M1 + Gemini API Power & Cost Optimization Plan

This plan minimizes **local Mac Mini M1 (8 GB Unified Memory) power/RAM load** while keeping **Gemini API costs near zero** by routing each pipeline stage to the lightest, cheapest, highest-quality execution target.

---

## 1. Stage-by-Stage Hybrid Routing Matrix

| Pipeline Stage | Best Target | Exact Model / Tool | Why (Power + Cost) |
|---|---|---|---|
| **Topic Ranking & Filtering** | **Gemini Cloud** | `gemini-3.5-flash-lite` (fallback: local `qwen3.5:4b`) | Offloads 4 GB RAM Ollama load; `flash-lite` costs fractions of a cent per batch. |
| **Script Generation & Story Arc** | **Gemini Cloud** | `gemini-3.5-flash-lite` (primary) / `gemini-4-hydrogen` (upgrade) | Fast structured JSON output without heating M1 or triggering swap. |
| **Scene Art Direction** | **Gemini Cloud** | `gemini-3.5-flash-lite` | Single structured JSON call per reel; zero local LLM memory needed. |
| **Audio Transcription (STT)** | **Gemini Cloud** | `gemini-3.5-transcribe` (`v1beta`) → `gemini-3.5-flash-lite` | Replaces `mlx-whisper` (`1.6 GB` Metal GPU weights) by default; keeps `use_mlx_whisper=False` unless offline. |
| **Voiceover (TTS)** | **Gemini Cloud → Local Free** | `gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` → `edge-tts` | Zero local GPU/RAM; `edge-tts` handles free fallback on rate-limit. |
| **Visual Motion & VFX** | **Local M1 (Reused Browser)** | Playwright HTML5/SVG/CSS-3D (`explainer_stage`, `blueprint_stage`) | Deterministic, crisp `1080×1920` vector/HUD frames at **$0 API cost** (vs expensive `gemini-omni` / `nano-banana`). |
| **Video Encoding & Audio Mix** | **Local M1 Media Engine** | FFmpeg `h264_videotoolbox` | Uses dedicated Apple Silicon hardware encoder (<5W power, faster than realtime, $0 cloud cost). |
| **Multimodal QC** | **Gemini Cloud** | `gemini-decision-1` + `gemini-4-hydrogen` (sampled keyframes) | Sends 3–4 lightweight JPEGs instead of raw video; fast & cheap. |
| **Offline / Rate-Limit Fallback** | **Local M1** | Ollama `qwen3.5:4b` (`keep_alive=0`) | Only invoked when `GEMINI_API_KEY` is missing or quota is exhausted; unloads immediately. |

---

## 2. Concrete Power-Saving Rules Enforced in Code

1. **Default `use_mlx_whisper = False` across API & Worker**:
   - Cloud transcription via `gemini-3.5-transcribe` (`v1beta`) with automatic fallback to `gemini-3.5-flash-lite` avoids loading 1.6 GB Whisper weights into 8 GB Unified Memory.
   - `mlx-whisper` remains available as an explicit opt-in (`use_mlx_whisper=True`) for offline word-level alignment.
2. **Keep `ENABLE_GEMINI_IMAGE=false`, `ENABLE_GEMINI_OMNI=false`, `ENABLE_LYRIA_BGM=false` by default**:
   - Uses local seeded BGM/SFX (`assets/bgm/`, `assets/sfx/`), Wikimedia/Openverse stock, and Playwright procedural SVG/3D stages instead of costly generative media calls.
3. **Sequential `heavy_stage_lock` + Immediate Cache Pruning**:
   - Playwright, FFmpeg, and optional Ollama never contend for the 8 GB RAM pool simultaneously.
   - Intermediate `clips/` and `video_raw.mp4` are pruned right after final MP4 export.
4. **Ollama `keep_alive=0` + `num_ctx=4096`**:
   - Ensures local LLM memory is freed immediately if used as a fallback.
