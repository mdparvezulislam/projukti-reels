"""Local M1 Apple Silicon Zero-Shot Bangladeshi Bangla Voice Cloner (Banglabox Chatterbox-Bangla)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.ai_router import get_runtime_setting, heavy_stage_lock
from core.config import settings
from core.db import sqlite_store

CLONER_ROOT = settings.root_dir / "models" / "banglabox_tts"
CLONER_VENV_PY = CLONER_ROOT / ".venv" / "bin" / "python"
CLONER_KIT_DIR = CLONER_ROOT / "kit"
CLONER_WORKER_SCRIPT = CLONER_ROOT / "batch_infer.py"

_WORKER_CODE = r'''#!/usr/bin/env python3
"""Isolated subprocess worker for Banglabox Chatterbox-Bangla TTS (frees 100% RAM on exit)."""
import json
import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: batch_infer.py <manifest.json>", file=sys.stderr)
        return 2
    manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    kit_dir = Path(manifest["kit_dir"])
    infer_dir = kit_dir / "inference"
    sys.path.insert(0, str(infer_dir))

    import numpy as np
    import perth
    import soundfile as sf
    import torch

    if getattr(perth, "PerthImplicitWatermarker", None) is None:
        class _NoopWatermarker:
            def apply_watermark(self, wav, sample_rate=24000):
                return wav
        perth.PerthImplicitWatermarker = _NoopWatermarker

    # Prefer Apple Silicon MPS when supported, fallback cleanly to CPU
    device = manifest.get("device", "auto")
    if device == "auto":
        device = "mps" if torch.backends.mps.is_available() else "cpu"

    from infer import GEN, BanglaTTS

    exag = float(manifest.get("exaggeration", 0.55))
    GEN["exaggeration"] = max(0.25, min(0.95, exag))

    # Build tts engine once, cache speaker conditionals once across all scenes
    tts = _load_tts(BanglaTTS, kit_dir, device)
    ref_wav = str(manifest["ref_wav"])
    tts.m.prepare_conditionals(ref_wav, exaggeration=GEN["exaggeration"])

    try:
        from bn_norm import for_tts as _stage2_norm
    except Exception:
        _stage2_norm = None

    import re
    results = []
    for item in manifest["items"]:
        out_path = Path(item["out_wav"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw_text = str(item["text"])
        # Split multi-sentence narrations at । / ? / ! so T3 never stops early after the first sentence
        parts = [p.strip() for p in re.split(r"(?<=[।!?])\s+", raw_text) if len(p.strip()) >= 2]
        if not parts:
            parts = [raw_text]
        chunks = []
        for idx_p, part in enumerate(parts):
            norm_text = _stage2_norm(part) if _stage2_norm else part
            prompt_text = norm_text if norm_text.strip().startswith("[bn]") else "[bn]" + norm_text.strip()
            try:
                with torch.inference_mode():
                    wav = tts.m.generate(text=prompt_text, audio_prompt_path=None, **GEN)
            except Exception as exc:
                if device == "mps":
                    device = "cpu"
                    tts = _load_tts(BanglaTTS, kit_dir, "cpu")
                    tts.m.prepare_conditionals(ref_wav, exaggeration=GEN["exaggeration"])
                    with torch.inference_mode():
                        wav = tts.m.generate(text=prompt_text, audio_prompt_path=None, **GEN)
                else:
                    raise exc
            if isinstance(wav, tuple):
                wav = wav[0]
            w_np = wav.squeeze().detach().cpu().numpy()
            if idx_p > 0:
                chunks.append(np.zeros(int(tts.sr * 0.16), dtype=np.float32))
            chunks.append(w_np)
        merged_np = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
        w_clean = tts._trim(merged_np)
        sf.write(str(out_path), np.asarray(w_clean, dtype=np.float32), int(tts.sr))
        results.append({"id": item.get("id"), "out_wav": str(out_path), "sr": int(tts.sr)})

    print(json.dumps({"ok": True, "device": device, "count": len(results)}))
    return 0


def _load_tts(BanglaTTSCls, kit_dir: Path, device: str):
    """Instantiate BanglaTTS with kit directory layout (checkpoint/adapter + pretrained_models)."""
    from peft import PeftModel
    from src.chatterbox_.models.t3.t3 import T3
    from src.chatterbox_.tts import ChatterboxTTS
    from src.model import resize_and_load_t3_weights

    mdir = kit_dir / "pretrained_models"
    adapter = kit_dir / "checkpoint" / "adapter"
    if not adapter.exists():
        adapter = kit_dir / "adapter"
    vocab_file = kit_dir / "checkpoint" / "NEW_VOCAB_SIZE.txt"
    if not vocab_file.exists():
        vocab_file = kit_dir / "inference" / "NEW_VOCAB_SIZE.txt"
    vocab = int(vocab_file.read_text(encoding="utf-8").strip())

    base = ChatterboxTTS.from_local(str(mdir), device="cpu")
    ps = base.t3.state_dict()
    cfg = base.t3.hp
    cfg.text_tokens_dict_size = vocab
    nt = T3(hp=cfg)
    nt = resize_and_load_t3_weights(nt, ps)
    base.t3 = nt
    base.t3 = PeftModel.from_pretrained(base.t3, str(adapter), is_trainable=False)
    inst = BanglaTTSCls.__new__(BanglaTTSCls)
    inst.root = str(kit_dir)
    inst.device = device
    inst._patch_graphemes(base.t3, str(mdir / "tokenizer.json"))
    base.t3.to(device).eval()
    base.s3gen.to(device).eval()
    base.ve.to(device).eval()
    base.device = device
    inst.m = base
    inst.sr = base.sr
    return inst


if __name__ == "__main__":
    raise SystemExit(main())
'''


def is_banglabox_available() -> bool:
    """Return True only when the isolated venv, inference code, and weights are all ready."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    weights_ok = (CLONER_KIT_DIR / "pretrained_models" / "t3_cfg.safetensors").exists() and (
        CLONER_KIT_DIR / "pretrained_models" / "s3gen.safetensors"
    ).exists()
    adapter_ok = (CLONER_KIT_DIR / "checkpoint" / "adapter" / "adapter_model.safetensors").exists() or (
        CLONER_KIT_DIR / "adapter" / "adapter_model.safetensors"
    ).exists()
    infer_ok = (CLONER_KIT_DIR / "inference" / "infer.py").exists()
    return CLONER_VENV_PY.exists() and weights_ok and adapter_ok and infer_ok


def resolve_reference_wav(voice_override: str | None = None) -> Path:
    """Pick the cleanest local speaker reference WAV matching the user's selected persona."""
    custom_ref = get_runtime_setting("BANGLABOX_REFERENCE_WAV", "").strip()
    if custom_ref and Path(custom_ref).exists() and Path(custom_ref).stat().st_size > 4000:
        return Path(custom_ref)

    vid = (
        voice_override
        or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    ).strip()
    if vid:
        row = sqlite_store.query_one(
            "SELECT sample_audio_path FROM voice_profiles WHERE voice_id = ?", (vid,)
        )
        if row and row.get("sample_audio_path"):
            p = Path(str(row["sample_audio_path"]))
            if p.exists() and p.stat().st_size > 4000:
                return p
        prev = settings.out_dir / "voices" / f"{vid}_preview.wav"
        if prev.exists() and prev.stat().st_size > 4000:
            return prev

    # Check primary studio clone preview or bundled Banglabox reference clip
    primary_prev = settings.out_dir / "voices" / f"{settings.default_gemini_voice}_preview.wav"
    if primary_prev.exists() and primary_prev.stat().st_size > 4000:
        return primary_prev

    kit_ref = CLONER_KIT_DIR / "voices" / "reference_merged.wav"
    if kit_ref.exists() and kit_ref.stat().st_size > 4000:
        return kit_ref

    raise FileNotFoundError("No clean Bangla reference audio clip found for local voice cloning.")


def ensure_worker_script() -> Path:
    CLONER_WORKER_SCRIPT.parent.mkdir(parents=True, exist_ok=True)
    CLONER_WORKER_SCRIPT.write_text(_WORKER_CODE, encoding="utf-8")
    return CLONER_WORKER_SCRIPT


def _prepare_bangla_cloner_text(raw_text: str) -> str:
    """Convert English acronyms/tech specs cleanly to Bangla script so Chatterbox-Bangla speaks naturally."""
    from engine.tts import _humanize_gemini_text, transliterate_bn_for_edge_tts

    cleaned = _humanize_gemini_text(raw_text, language="bn")
    cleaned = transliterate_bn_for_edge_tts(cleaned)
    # Normalize common English tech nouns remaining after transliteration so pure-Bangla tokenizer never stumbles
    extra_en_map = {
        "gadget": "গ্যাজেট",
        "gadgets": "গ্যাজেট",
        "smartphone": "স্মার্টফোন",
        "phone": "ফোন",
        "camera": "ক্যামেরা",
        "battery": "ব্যাটারি",
        "display": "ডিসপ্লে",
        "screen": "স্ক্রিন",
        "chip": "চিপ",
        "chipset": "চিপসেট",
        "processor": "প্রসেসর",
        "update": "আপডেট",
        "feature": "ফিচার",
        "features": "ফিচার",
        "system": "সিস্টেম",
        "software": "সফটওয়্যার",
        "hardware": "হার্ডওয়্যার",
        "internet": "ইন্টারনেট",
        "tech": "টেক",
        "technology": "টেকনোলজি",
        "robot": "রোবট",
        "space": "স্পেস",
        "device": "ডিভাইস",
        "sensor": "সেন্সর",
        "model": "মডেল",
        "data": "ডাটা",
        "app": "অ্যাপ",
        "apps": "অ্যাপস",
        "security": "সিকিউরিটি",
        "hack": "হ্যাক",
        "virus": "ভাইরাস",
        "android": "অ্যান্ড্রয়েড",
        "iphone": "আইফোন",
        "samsung": "স্যামসাং",
        "apple": "অ্যাপল",
        "google": "গুগল",
        "microsoft": "মাইক্রোসফট",
        "openai": "ওপেনএআই",
        "nvidia": "এনভিডিয়া",
        "room": "রুম",
        "temperature": "টেম্পারেচার",
        "lab": "ল্যাব",
        "scientist": "সাইন্টিস্ট",
        "scientists": "সাইন্টিস্টরা",
    }

    def _sub_word(m: re.Match[str]) -> str:
        w = m.group(0)
        return extra_en_map.get(w.lower(), w)

    cleaned = re.sub(r"\b[A-Za-z]{2,}\b", _sub_word, cleaned)
    if cleaned and cleaned[-1] not in {"।", "!", "?"}:
        cleaned = f"{cleaned}।"
    return cleaned


def synthesize_banglabox_batch(
    items: list[dict[str, Any]],
    work_dir: Path,
    voice_override: str | None = None,
    exaggeration: float | None = None,
) -> list[Path]:
    """Synthesize 1 or more Bangla clips in ONE isolated subprocess call using Banglabox local cloning."""
    if not items:
        return []
    if not is_banglabox_available():
        raise RuntimeError("Banglabox local voice cloner is not installed yet.")

    ref_wav = resolve_reference_wav(voice_override=voice_override)
    script_py = ensure_worker_script()
    exag_val = (
        exaggeration
        if exaggeration is not None
        else float(get_runtime_setting("BANGLABOX_EXAGGERATION", "0.55") or "0.55")
    )

    prep_items = []
    out_paths: list[Path] = []
    for item in items:
        out_wav = Path(item["out_wav"])
        out_paths.append(out_wav)
        prep_items.append(
            {
                "id": item.get("id"),
                "text": _prepare_bangla_cloner_text(str(item["text"])),
                "out_wav": str(out_wav),
            }
        )

    manifest_path = work_dir / "_banglabox_manifest.json"
    work_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "kit_dir": str(CLONER_KIT_DIR),
                "ref_wav": str(ref_wav),
                "exaggeration": exag_val,
                "device": "auto",
                "items": prep_items,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    env = os.environ.copy()
    env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
    with heavy_stage_lock:
        try:
            proc = subprocess.run(
                [str(CLONER_VENV_PY), str(script_py), str(manifest_path)],
                capture_output=True,
                text=True,
                timeout=max(240, 110 * len(prep_items)),
                env=env,
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"Banglabox inference failed ({proc.returncode}): {proc.stderr[-300:] or proc.stdout[-300:]}"
                )
        finally:
            manifest_path.unlink(missing_ok=True)

    for p in out_paths:
        if not p.exists() or p.stat().st_size < 2000:
            raise RuntimeError(f"Banglabox produced missing or empty audio: {p}")
    return out_paths


def save_custom_reference_wav(src_audio: Path, dest_name: str = "user_desi_reference.wav") -> Path:
    """Convert any user-uploaded voice sample into clean mono 24kHz reference WAV for zero-shot cloning."""
    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    dest = voices_dir / dest_name
    tmp = dest.with_suffix(".tmp.wav")
    res = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src_audio),
            "-t", "18",
            "-ac", "1", "-ar", "24000",
            "-af", "highpass=f=80,loudnorm=I=-18:TP=-1.5",
            "-c:a", "pcm_s16le",
            str(tmp),
        ],
        capture_output=True,
    )
    if res.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 4000:
        tmp.unlink(missing_ok=True)
        shutil.copy2(src_audio, dest)
    else:
        os.replace(tmp, dest)
    sqlite_store.set_setting("BANGLABOX_REFERENCE_WAV", str(dest), is_secret=False)
    return dest
