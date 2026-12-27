# AI Agent Quality & Self-Healing Playbook (`Projukti Reels`)

> **Permanent Standard for ALL Future Reels & AI Agents.** Every agent, script, visual renderer, audio master, and QC gate MUST obey these non-negotiable rules automatically.

## 1. Six Mandatory Quality Invariants
1. **Zero `12 kHz` Ultrasonic Ringing / "Chin-Chin" Sound**
   - Gemini TTS (`24 kHz` mono PCM, Nyquist = `12 kHz`) can emit pure `12,000 Hz` ringing spikes up to `160×` louder than speech.
   - **Enforcement**:
     - [engine/tts.py](file:///Users/parvez/CODE/projukti_reels/engine/tts.py): surgical double-notch (`bandreject=f=12000:t=h:w=1400` × 2) + 4-stage brick-wall `lowpass` (`-48 dB/oct`).
     - [engine/render.py](file:///Users/parvez/CODE/projukti_reels/engine/render.py): same surgical chain on `vocal_af`.
     - [agent/qc_agent.py](file:///Users/parvez/CODE/projukti_reels/agent/qc_agent.py): `_auto_heal_12k_chirp()` measures `11.5–12.5 kHz` FFT on EVERY finished MP4. If `12k_max > 5.0`, it **automatically scrubs the MP4 losslessly (`-c:v copy`)**, re-verifies FFT, and logs `AUDIO_12K_AUTO_HEALED`.
2. **Zero Repeating Scenes or Static Templates**
   - Every reel mixes **6 distinct visual archetypes** (`cinema_live_bleed`, `doc_vector_stage`, `split_editorial`, `data_spotlight`, `threejs_hero_world`, `kinetic_quote`, `cta_cinema_outro`).
   - Consecutive scenes must **never** share the same `visual_mode`, `camera_rig`, or Premiere `xfade` transition.
   - Hook (`Scene 1`) starts with live full-bleed HD footage (`cinema_live_bleed`), never a plastic template card.
   - [agent/qc_agent.py](file:///Users/parvez/CODE/projukti_reels/agent/qc_agent.py) runs `_audit_scene_diversity()` and logs `SCENE_DIVERSITY_REPEAT` if any regression slips through.
3. **Content-Matched Realistic Stock Video & Accurate Category Routing**
   - Title + narration keywords ALWAYS override stale `topics.category` tags in `resolve_three_world_key()` (e.g., James Webb → `science_space`, hacking/$400M → `cyber_security`).
   - Stock videos fetched via Pixabay Video API MUST reject:
     - Chroma-key / neon green-screen clips (`_is_chroma_green_video()` and `chroma_green_ratio() > 0.22` in both `vox_director.py`, `visual_qa_agent.py`, and `qc_agent.py`).
     - Off-topic tags (`love`, `couple`, `bridge`, `wedding`, `river`, `boat`, etc. for tech/cyber/finance queries).
4. **Rich Bespoke Per-Scene SVG Art (No Toy 1-Shape Icons)**
   - Every scene's `rich_svg` is sanitized strictly (`sanitize_rich_svg()`) — zero `<script>`, zero `on*`, zero external URLs — AND requires `>= 6` geometric primitives with gradients/depth. Sparse icons auto-upgrade to layered category vector illustrations (`build_rich_fallback_svg()`).
   - `threejs_hero_world` scenes stay uncluttered (`photo_uri = ""`), and orbiting companion 3D props are forced behind any foreground card (`z <= -1.2`) so nothing ever clips in front of content or text.
5. **Natural Spoken Bangla, Box-Free Captions & Clean Bullets**
   - Captions stay **box-free floating white text** with crisp outline and animated active-word color pop (no black rectangular background pill).
   - Voice uses `DEFAULT_GEMINI_VOICE = voice_s96wfse3hn7k` with loanword phonetic bridge (`BN_TTS_LOANWORD_FIXES`) ONLY for audio while captions preserve natural Bangla spelling.
   - `_extract_concise_points()` forbids duplicating the scene headline or ending mid-phrase on dangling Bangla tokens (`আজ তাক`, `ও`, `আর`, `এর`).
   - Light/editorial (`is_light=True`) scenes enforce high-contrast top/bottom scrims (`rgba(244,239,230,0.95)`) so dark headlines always meet WCAG readability.
6. **Automated Escalation & Self-Report Logging**
   - Whenever any agent detects a defect, auto-heals audio, rejects a green-screen clip, or flags a diversity repeat, it appends a structured JSONL record to:
     - `out/logs/agent_quality_alerts.jsonl`
   - Fields: `ts`, `render_id`, `script_id`, `severity` (`info`/`warn`/`error`), `code`, `detail`, `auto_fixed`.
   - Whenever the user asks *"check problems"*, inspect `out/logs/agent_quality_alerts.jsonl` and `renders.llm_fix_notes` FIRST to diagnose and permanently harden the root cause.

## 2. Operational Checklist After Code Changes
1. Always run `./stop.sh && ./start.sh` after editing any backend Python file so `api.serve` loads fresh code into memory.
2. Run `.venv/bin/ruff check` and `.venv/bin/pytest tests/test_threejs_3d.py tests/test_vox_editorial.py tests/test_qc_self_heal.py tests/test_three_live_and_beatlock.py`.
3. Never auto-publish a reel that has `qc_passed = 0` or an unresolved `error` entry in `out/logs/agent_quality_alerts.jsonl`.

## 3. Integrated Open-Source 3D & Timing Stack (M1 8 GB Optimized)
- **Google `three-live-cli` (`v2.0.1`, Apache 2.0)** — local binary at `bin/three-live-cli` (gitignored, 14 MB macOS arm64).
  - Re-install on another Mac: `mkdir -p bin && curl -sfL https://github.com/google/three-live/releases/download/v2.0.1/three-live-cli-macos-arm64 -o bin/three-live-cli && chmod +x bin/three-live-cli`
  - Wrapped by [engine/three_live_bridge.py](file:///Users/parvez/CODE/projukti_reels/engine/three_live_bridge.py) for zero-GPU sandboxed spatial/WCAG lint (`TL100–TL606`), `.glb` export, and orthographic contact sheets.
  - Also exposes stdio MCP server (`./bin/three-live-cli mcp`) if an AI agent needs closed-loop 3D scene inspection.
- **SciPy STFT Vocal Beat-Lock** ([engine/beatlock.py](file:///Users/parvez/CODE/projukti_reels/engine/beatlock.py)) — zero extra dependencies; snaps visual reveals and micro-SFX directly to speech/syllable onset beats inside `250–4000 Hz`.
- **Skipped deliberately (RAM/API bloat)**: Remotion + R3F duplicate Chromium stacks (`webturtles18/ai-video-generator`) and paid-API video cloning (`Marcus990/ThirteenLabs`).
