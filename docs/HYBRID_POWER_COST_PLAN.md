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
| **Voiceover (TTS)** | **Hybrid Studio Voice v2** (`VOICE_REALISM_TIER`) | **Batch Unified `gemini-3.8-flash-tts`** (`batch_unified` 1 call/reel) + Voice Remixing + optional **ElevenLabs `eleven_v3` / Sarvam Bulbul v3** → `edge-tts` | Synthesizing a whole Reel in 1 unified call cuts Free Tier quota burn by ~7× (**20 Reels/day**), preserves vocal tone across all scenes, adds SM7B broadcast EQ, and keeps optional ElevenLabs/Sarvam plug-and-play. |
| **Visual Motion & VFX** | **Hybrid Cinema Hook + HD Stock** (`VIDEO_REALISM_TIER`) | `gemini-omni-1.2-flash` (`720p` 9:16 hook/climax when `ENABLE_GEMINI_OMNI=true`) + **Free Pexels/Pixabay/Wikimedia HD Stock** + Playwright HTML5/SVG HUD | Cinema-grade realism on Scene 1 hook & turning points with **$0 local M1 load** and zero-cost HD B-roll fallback across body scenes. |
| **Video Encoding & Audio Mix** | **Local M1 Media Engine** | FFmpeg `h264_videotoolbox` | Uses dedicated Apple Silicon hardware encoder (<5W power, faster than realtime, $0 cloud cost). |
| **Multimodal QC** | **Gemini Cloud** | `gemini-decision-1` + `gemini-4-hydrogen` (sampled keyframes) | Sends 3–4 lightweight JPEGs instead of raw video; fast & cheap. |
| **Offline / Rate-Limit Fallback** | **Local M1** | Ollama `qwen3.5:4b` (`keep_alive=0`) | Only invoked when `GEMINI_API_KEY` is missing or quota is exhausted; unloads immediately. |

---

## 2. Concrete Power-Saving Rules Enforced in Code

1. **Default `use_mlx_whisper = False` across API & Worker**:
   - Cloud transcription via `gemini-3.5-transcribe` (`v1beta`) with automatic fallback to `gemini-3.5-flash-lite` avoids loading 1.6 GB Whisper weights into 8 GB Unified Memory.
   - `mlx-whisper` remains available as an explicit opt-in (`use_mlx_whisper=True`) for offline word-level alignment.
2. **Option 2 Hybrid Video Realism (`hybrid_cinema_hook`) + Graceful Fallback**:
   - `VIDEO_REALISM_TIER` defaults to `"hybrid_cinema_hook"` (`stock_free` | `hybrid_cinema_hook` | `full_omni_ai`).
   - When `ENABLE_GEMINI_OMNI=true`, only critical hook/climax scenes (`order_no == 1` & climax beat) call `gemini-omni-1.2-flash` (`720p`, `9:16`, unbroken continuous shot), while body scenes stream free vertical HD footage from **Pexels -> Pixabay -> Wikimedia Commons -> Openverse** normalized to `1080×1920@30fps` without audio (`-an`). If Omni hits quota/billing limits, it transparently falls back to HD Stock Video so no job ever fails.
3. **Sequential `heavy_stage_lock` + Immediate Cache Pruning**:
   - Playwright, FFmpeg, and optional Ollama never contend for the 8 GB RAM pool simultaneously.
   - Intermediate `clips/` and `video_raw.mp4` are pruned right after final MP4 export.
4. **Ollama `keep_alive=0` + `num_ctx=4096`**:
   - Ensures local LLM memory is freed immediately if used as a fallback.
