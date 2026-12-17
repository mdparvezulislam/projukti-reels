# Projukti Reels — Updated Features & Future Upgrade Guide

This document summarizes all **Voice Cloning**, **Dynamic Explainer Clone Visuals (`explainer_clone`)**, and **Dashboard / Pipeline** features now active in the codebase, plus step-by-step instructions to unlock future quality upgrades.

---

## 1. What Was Upgraded & Now Active by Default

### A. 44.1 kHz F0-Conditioned Neural Voice Cloning (`seed_vc_ref_clone`)
| File | Role |
|---|---|
| `assets/voices/ref_clone_clean.wav` | Denoised dry 24s 44.1 kHz vocal anchor extracted from the reference Facebook Reel speaker (`18s` active window inside a `36s` single-shot context) |
| `vendor/seed-vc/.venv` + `engine/seed_vc_worker.py` | Isolated PyTorch Apple Silicon (`MPS`) batch Seed-VC worker running `DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth` + `RMVPE` F0 contour alignment (`dyn_scale` clamped `0.95..1.35`) + `BigVGAN v2 44kHz 128-band` + `CAMPPlus` (`float32` MPS safe, single model load per batch, automatic 22 kHz fallback if offline) |
| `engine/voice_clone.py` | Batch bridge `clone_scenes_with_seed_vc()` with path normalization, dynamic batch timeout (`120 + 90s * items`), and headroom-safe 44.1 kHz studio EQ (`-2.5 dB` pre-gain, `75 Hz` highpass, `+1.8 dB @ 210 Hz` chest warmth, `+1.2 dB @ 1600 Hz` presence, `-1.5 dB @ 5200 Hz` de-ess, compressor + `0.95` limiter) |
| `engine/tts.py` | Maps per-scene emotions (`warm`, `excited`, `suspense`, `sad`, `angry`, `loud`) onto expressive Dhaka-Bangla `bn-BD-PradeepNeural` prosody contours (`—` pause shaping), then batch-converts all scenes to the 44.1 kHz cloned voice |
| `core/config.py`, `core/runtime.py` | `DEFAULT_GEMINI_VOICE = "seed_vc_ref_clone"` (fallback safe if `vendor/seed-vc` is absent) |
| `agent/voice_stylist.py` | Adds `seed_vc_ref_clone` to Voice Studio + Facebook Reel URL support in `analyze_video_delivery_style()` |

### B. 4-Zone Dynamic Explainer Clone VFX & Actor Rig 2.0 (`explainer_clone`)
| Component | Details |
|---|---|
| **Director & Cues** (`agent/scene_director.py`) | `direct_explainer_clone_scenes()` plans topic badge, 4–5 milestone tiles, `0% → 100%` progression, 7 stage archetypes (`hook_question`, `emblem_reveal`, `character_compare`, `step_checklist`, `numbered_circles`, `shield_summary`, `follow_cta`), animated SVGs across all 8 emblems (`<animate>` / `<animateTransform>`), `extract_speech_mouth_frames()` (12fps WAV RMS envelope), and `build_explainer_cue_timeline()` driving intra-scene `holo_morph`, `shockwave`, `camera_scale` / `camera_pan_x`, and `pop`/`chime`/`woosh` SFX triggers. Also sanitizes accidental LLM Cyrillic mixups (`_clean_stage_text`). |
| **Actor Rig 2.0 Stage** (`engine/templates/explainer_stage.html`) | Top studio watermark (`y=44`), unobstructed caption glow band (`y=115..405`), persistent Progress Card (`y=432`), nested pose/idle-motion SVG actor (`walk_enter`, `point_up`, `think_question`, `explain_gesture`, `present_right`, `point_compare`, `focus_lean`, `celebrate`) with 2-segment articulated right arm, expressive eyebrows, blinking eyes, chest breathing, 12fps WAV-driven lip-sync mouth (`#hero-actor_mouth`), intra-scene `#holo-morph-panel`, diagonal volumetric God-ray, rising golden sparks, concentric `#shockwave-ring`, dashed laser energy connector, and 3D perspective animated emerald grid floor (`y=1598`). |
| **Top Karaoke Captions** (`engine/captions.py`) | `style_mode="explainer_top"` renders 3–6 word clause-split Bangla phrases with crisp spoken white (`#F8FAFC`), active luminous gold (`#F6C851`), muted upcoming white (`rgba(248,250,252,0.44)`), plus RMS energy pause-aware alignment (`_align_words_energy_aware`). |
| **Exact Synced Renderer** (`engine/visuals.py`, `engine/render.py`) | Captures Chromium WebM per exact `scene.duration_sec` with `mouth_frames`, preserves anchored HUD (`0.35s` pure `dissolve`, no camera crop on HUD), mixes calm procedural ambient BGM (`assets/bgm/explainer_calm_ambient.wav` at ducked `0.14`) and multi-SFX timeline (`pop_reveal.wav`, `chime_milestone.wav`, `woosh_soft.wav`). |
| **Dashboard & CLI** | Queue Custom Video + Topic Generation + Settings (`DEFAULT_VISUAL_STYLE` / `DEFAULT_TTS_PROVIDER` / `seed_vc`), plus `--style` flag in `scripts/run_pipeline.py`. |

---

## 2. How to Add Further Upgrades Later

### Upgrade 1 — Paid Cloud Instant Voice Replication (Fastest Inference, Zero Local GPU Load)
If upgrading either API tier later:
- **ElevenLabs IVC / PVC**: Upload `assets/voices/ref_clone_clean.wav`, add an `ELEVENLABS_API_KEY` field to `core/runtime.py` + adapter in `engine/tts.py`.
- **Gemini Paid Tier-1**: Once `GEMINI_API_KEY` is on Paid Tier 1+, `/api/voices` replication (`client.voices.create(type="replicated")`) works directly in `agent/voice_stylist.py` without hitting HTTP `403` or the 10 req/day Free Tier limit.

### Upgrade 2 — Domain-Specific Character Pose & Prop Library Extensions
Add new character themes, multi-actor dialogue layouts, or custom SVG holographic props (laptop coding, mobile app preview, animated chart bars) inside `render_explainer_emblem_svg()` (`agent/scene_director.py`) and `character_svg()` (`engine/templates/explainer_stage.html`).

### Upgrade 3 — Local M1 Whisper Word Alignment (`whisper-large-v3-turbo`)
Toggle `use_mlx_whisper=True` in Queue settings whenever on fast Wi-Fi (~1.6 GB one-time MLX weights download) for hyper-accurate Whisper word timestamps on imported/non-Edge audio sources.
