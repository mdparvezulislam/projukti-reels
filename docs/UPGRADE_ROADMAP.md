# Projukti Reels — Updated Features & Future Upgrade Guide

This document summarizes all **Voice Cloning**, **Dynamic Explainer Clone Visuals (`explainer_clone`)**, and **Dashboard / Pipeline** features now active in the codebase, plus step-by-step instructions to unlock future quality upgrades.

---

## 1. What Was Upgraded & Now Active by Default

### A. Neural Voice Cloning (`seed_vc_ref_clone`)
| File | Role |
|---|---|
| `assets/voices/ref_clone_clean.wav` | Denoised dry 24s vocal anchor extracted from the reference Facebook Reel speaker |
| `vendor/seed-vc/.venv` + `engine/seed_vc_worker.py` | Isolated PyTorch Apple Silicon (`MPS`) batch Seed-VC worker (loads `DiT_seed_v2` + `CAMPPlus` + `BigVGAN` + `Whisper-Small` once per script) |
| `engine/voice_clone.py` | Batch bridge `clone_scenes_with_seed_vc()` + broadcast clarity EQ (`+2.4 dB @ 1850 Hz`, `85 Hz` highpass) |
| `engine/tts.py` | Synthesizes native Dhaka-Bangla speech + WordBoundary timing via `bn-BD-PradeepNeural` (`rate=-2%, pitch=+5Hz`), then batch-converts all scenes to the cloned voice |
| `core/config.py`, `core/runtime.py` | `DEFAULT_GEMINI_VOICE = "seed_vc_ref_clone"` (fallback safe if `vendor/seed-vc` is absent) |
| `agent/voice_stylist.py` | Adds `seed_vc_ref_clone` to Voice Studio + Facebook Reel URL support in `analyze_video_delivery_style()` |

### B. 4-Zone Dynamic Explainer Clone Visual Engine (`explainer_clone`)
| Component | Details |
|---|---|
| **Director & Cues** (`agent/scene_director.py`) | `direct_explainer_clone_scenes()` plans topic badge, 4–5 milestone tiles, `0% → 100%` progression, 7 stage archetypes (`hook_question`, `emblem_reveal`, `character_compare`, `step_checklist`, `numbered_circles`, `shield_summary`, `follow_cta`), and `build_explainer_cue_timeline()` locks sub-beats onto spoken word timestamps. Also sanitizes accidental LLM Cyrillic mixups (`_clean_stage_text`). |
| **Animated Stage Template** (`engine/templates/explainer_stage.html`) | Top studio watermark (`y=44`), unobstructed caption glow band (`y=115..405`), persistent Progress Card (`y=432`), multi-pose articulated SVG actor (`walk_enter`, `point_up`, `explain_gesture`, `present_right`, `point_compare`, `focus_lean`, `celebrate`) with blinking eyes, 3D perspective animated emerald grid floor (`y=1598`), volumetric spotlights, rising sparks, crowd silhouettes, sequential emerald checkmarks, and dual gold→emerald circle beams. |
| **Top Karaoke Captions** (`engine/captions.py`) | `style_mode="explainer_top"` renders 3–6 word clause-split Bangla phrases with crisp spoken white (`#F8FAFC`), active luminous gold (`#F6C851`), muted upcoming white (`rgba(248,250,252,0.44)`), plus RMS energy pause-aware alignment (`_align_words_energy_aware`). |
| **Exact Synced Renderer** (`engine/visuals.py`, `engine/render.py`) | Captures Chromium WebM per exact `scene.duration_sec`, preserves anchored HUD (`0.35s` pure `dissolve`, no camera crop on HUD), mixes calm procedural ambient BGM (`assets/bgm/explainer_calm_ambient.wav` at ducked `0.14`) and word-synced micro-SFX pops (`pop_reveal.wav`). |
| **Dashboard & CLI** | Queue Custom Video + Topic Generation + Settings (`DEFAULT_VISUAL_STYLE` / `DEFAULT_TTS_PROVIDER`), plus `--style` flag in `scripts/run_pipeline.py`. |

---

## 2. How to Add Further Upgrades Later

### Upgrade 1 — Higher-Bandwidth 44.1 kHz F0-Conditioned Seed-VC (When Ready to Finish Download)
Currently the studio uses the cached 22 kHz speech Seed-VC checkpoint (`DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth`) so voice generation works fast with zero extra download.
When on fast internet (~1.5 GB model download once), you can upgrade `engine/seed_vc_worker.py` to:
- Load `Plachta/Seed-VC` -> `DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth` + `lj1995/VoiceConversionWebUI` (`rmvpe.pt`) + `nvidia/bigvgan_v2_44khz_128band_512x`
- Pass RMVPE `F0` pitch extraction with `--auto-f0-adjust True` (`shifted_log_f0_alt` matching the exact 44.1 kHz vocal pitch contour and higher harmonic brilliance of any uploaded reference reel).

### Upgrade 2 — Paid Cloud Instant Voice Replication (Fastest Inference, Zero Local GPU Load)
If upgrading either API tier later:
- **ElevenLabs IVC / PVC**: Upload `assets/voices/ref_clone_clean.wav`, add an `ELEVENLABS_API_KEY` field to `core/runtime.py` + adapter in `engine/tts.py`.
- **Gemini Paid Tier-1**: Once `GEMINI_API_KEY` is on Paid Tier 1+, `/api/voices` replication (`client.voices.create(type="replicated")`) works directly in `agent/voice_stylist.py` without hitting HTTP `403` or the 10 req/day Free Tier limit.

### Upgrade 3 — Custom Character Animation Pose Pack & Scene Morphs
Add new `<g>` pose keyframe states or props (laptop typing, smartphone mockup, rising bar graph) in `engine/templates/explainer_stage.html` and map keyword triggers inside `build_explainer_cue_timeline()` (`agent/scene_director.py`).

### Upgrade 4 — Local M1 Whisper Word Alignment (`whisper-large-v3-turbo`)
Toggle `use_mlx_whisper=True` in Queue settings whenever on fast Wi-Fi (~1.6 GB one-time MLX weights download) for hyper-accurate Whisper word timestamps on non-Edge audio sources.
