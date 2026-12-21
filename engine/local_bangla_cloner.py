"""Local M1 Apple Silicon Zero-Shot Bangladeshi Bangla Voice Cloner (Banglabox Chatterbox-Bangla)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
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
"""Isolated subprocess worker for Banglabox Chatterbox-Bangla TTS (M1 8GB fp16-MPS + CPU S3Gen)."""
import gc
import json
import os
import re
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

    import librosa
    import numpy as np
    import perth
    import soundfile as sf
    import torch
    import torch.nn.functional as F

    if getattr(perth, "PerthImplicitWatermarker", None) is None:
        class _NoopWatermarker:
            def apply_watermark(self, wav, sample_rate=24000):
                return wav
        perth.PerthImplicitWatermarker = _NoopWatermarker

    req_dev = manifest.get("device", "auto")
    use_mps = (req_dev == "auto" and torch.backends.mps.is_available()) or req_dev == "mps"
    t3_device = "mps" if use_mps else "cpu"
    t3_dtype = torch.float16 if use_mps else torch.float32

    from infer import GEN, BanglaTTS
    from src.chatterbox_.models.s3gen import S3GEN_SR
    from src.chatterbox_.models.s3tokenizer import S3_SR, drop_invalid_tokens
    from src.chatterbox_.models.t3.modules.cond_enc import T3Cond
    from src.chatterbox_.tts import Conditionals, punc_norm

    exag = float(manifest.get("exaggeration", 0.55))
    GEN["exaggeration"] = max(0.25, min(0.95, exag))

    # Load T3 in fp16 on MPS (~1.0 GB) + S3Gen/VE in fp32 on CPU (~0.5 GB) to prevent 8GB M1 swap thrashing
    tts = _load_tts_hybrid(BanglaTTS, kit_dir, t3_device=t3_device, t3_dtype=t3_dtype)
    ref_wav = str(manifest["ref_wav"])

    s3_wav, _ = librosa.load(ref_wav, sr=S3GEN_SR)
    s3_wav = s3_wav.astype(np.float32)
    r16 = librosa.resample(s3_wav, orig_sr=S3GEN_SR, target_sr=S3_SR).astype(np.float32)
    s3_dict = tts.m.s3gen.embed_ref(s3_wav[: tts.m.DEC_COND_LEN], S3GEN_SR, device="cpu")
    t3_tok, _ = tts.m.s3gen.tokenizer.forward(
        [r16[: tts.m.ENC_COND_LEN]], max_len=tts.m.t3.hp.speech_cond_prompt_len
    )
    t3_tok = torch.atleast_2d(t3_tok).to(t3_device)
    ve_emb = (
        torch.from_numpy(tts.m.ve.embeds_from_wavs([r16], sample_rate=S3_SR))
        .float()
        .mean(axis=0, keepdim=True)
        .to(device=t3_device, dtype=t3_dtype)
    )
    emo_adv = GEN["exaggeration"] * torch.ones(1, 1, 1, device=t3_device, dtype=t3_dtype)
    tts.m.conds = Conditionals(
        T3Cond(speaker_emb=ve_emb, cond_prompt_speech_tokens=t3_tok, emotion_adv=emo_adv),
        s3_dict,
    )

    try:
        from bn_norm import for_tts as _stage2_norm
    except Exception:
        _stage2_norm = None

    items = manifest["items"]
    total_items = len(items)
    results = []
    for idx_item, item in enumerate(items, start=1):
        out_path = Path(item["out_wav"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw_text = str(item["text"])
        # Only split unusually long multi-sentence narrations (>195 chars); keep normal 1-2 sentence scenes single-pass
        if len(raw_text) > 195:
            parts = [p.strip() for p in re.split(r"(?<=[।!?])\s+", raw_text) if len(p.strip()) >= 2]
            if not parts:
                parts = [raw_text]
        else:
            parts = [raw_text]

        chunks = []
        for idx_p, part in enumerate(parts):
            norm_text = _stage2_norm(part) if _stage2_norm else part
            prompt_text = norm_text if norm_text.strip().startswith("[bn]") else "[bn]" + norm_text.strip()
            txt = punc_norm(prompt_text)
            toks = tts.m.tokenizer.text_to_tokens(txt).to(t3_device)
            if GEN.get("cfg_weight", 0.5) > 0.0:
                toks = torch.cat([toks, toks], dim=0)
            toks = F.pad(toks, (1, 0), value=tts.m.t3.hp.start_text_token)
            toks = F.pad(toks, (0, 1), value=tts.m.t3.hp.stop_text_token)
            dyn_max_toks = min(520, max(200, len(txt) * 4))
            try:
                with torch.inference_mode():
                    sp = tts.m.t3.inference(
                        t3_cond=tts.m.conds.t3,
                        text_tokens=toks,
                        max_new_tokens=dyn_max_toks,
                        temperature=GEN["temperature"],
                        cfg_weight=GEN["cfg_weight"],
                        repetition_penalty=GEN["repetition_penalty"],
                        min_p=GEN["min_p"],
                        top_p=1.0,
                    )
                    sp = drop_invalid_tokens(sp[0])
                    sp = sp[sp < 6561].to("cpu")
                    wav, _ = tts.m.s3gen.inference(speech_tokens=sp, ref_dict=tts.m.conds.gen)
            except Exception as exc:
                if t3_device == "mps":
                    t3_device = "cpu"
                    t3_dtype = torch.float32
                    tts.m.t3.to(device="cpu", dtype=torch.float32)
                    tts.m.conds.t3.speaker_emb = tts.m.conds.t3.speaker_emb.to(device="cpu", dtype=torch.float32)
                    if tts.m.conds.t3.cond_prompt_speech_tokens is not None:
                        tts.m.conds.t3.cond_prompt_speech_tokens = tts.m.conds.t3.cond_prompt_speech_tokens.to("cpu")
                    tts.m.conds.t3.emotion_adv = tts.m.conds.t3.emotion_adv.to(device="cpu", dtype=torch.float32)
                    toks_cpu = toks.to("cpu")
                    with torch.inference_mode():
                        sp = tts.m.t3.inference(
                            t3_cond=tts.m.conds.t3,
                            text_tokens=toks_cpu,
                            max_new_tokens=dyn_max_toks,
                            temperature=GEN["temperature"],
                            cfg_weight=GEN["cfg_weight"],
                            repetition_penalty=GEN["repetition_penalty"],
                            min_p=GEN["min_p"],
                            top_p=1.0,
                        )
                        sp = drop_invalid_tokens(sp[0])
                        sp = sp[sp < 6561].to("cpu")
                        wav, _ = tts.m.s3gen.inference(speech_tokens=sp, ref_dict=tts.m.conds.gen)
                else:
                    raise exc
            w_np = wav.squeeze().detach().cpu().numpy()
            if idx_p > 0:
                chunks.append(np.zeros(int(tts.sr * 0.14), dtype=np.float32))
            chunks.append(w_np)
        merged_np = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
        w_clean = tts._trim(merged_np)
        sf.write(str(out_path), np.asarray(w_clean, dtype=np.float32), int(tts.sr))
        results.append({"id": item.get("id"), "out_wav": str(out_path), "sr": int(tts.sr)})
        print(
            json.dumps({"type": "progress", "done": idx_item, "total": total_items, "id": item.get("id")}),
            flush=True,
        )

    print(json.dumps({"ok": True, "device": t3_device, "count": len(results)}), flush=True)
    return 0


def _load_tts_hybrid(BanglaTTSCls, kit_dir: Path, t3_device: str, t3_dtype):
    """Load merged fp16 T3 cache if present (~4s), else merge LoRA & cache cleanly for fast future startups."""
    import torch
    from peft import PeftModel
    from safetensors.torch import load_file, save_file
    from tokenizers import Tokenizer
    from src.chatterbox_.models.s3gen import S3Gen
    from src.chatterbox_.models.t3.t3 import T3
    from src.chatterbox_.models.tokenizers import EnTokenizer
    from src.chatterbox_.models.voice_encoder import VoiceEncoder
    from src.chatterbox_.tts import ChatterboxTTS
    from src.model import resize_and_load_t3_weights

    mdir = kit_dir / "pretrained_models"
    fp16_cache = mdir / "t3_bangla_fp16.safetensors"
    vocab_file = kit_dir / "checkpoint" / "NEW_VOCAB_SIZE.txt"
    if not vocab_file.exists():
        vocab_file = kit_dir / "inference" / "NEW_VOCAB_SIZE.txt"
    vocab = int(vocab_file.read_text(encoding="utf-8").strip())

    if fp16_cache.exists() and fp16_cache.stat().st_size > 100_000_000:
        ve = VoiceEncoder()
        ve.load_state_dict(load_file(mdir / "ve.safetensors"))
        ve.to("cpu").eval()

        s3gen = S3Gen()
        s3gen.load_state_dict(load_file(mdir / "s3gen.safetensors"), strict=False)
        s3gen.to("cpu").eval()

        tokenizer = EnTokenizer(str(mdir / "tokenizer.json"))
        nt = T3()
        cfg = nt.hp
        cfg.text_tokens_dict_size = vocab
        t3 = T3(hp=cfg)
        t3.load_state_dict(load_file(str(fp16_cache)), strict=True)
        t3.to(device=t3_device, dtype=t3_dtype).eval()
        base = ChatterboxTTS(t3, s3gen, ve, tokenizer, "cpu", conds=None)
    else:
        adapter = kit_dir / "checkpoint" / "adapter"
        if not adapter.exists():
            adapter = kit_dir / "adapter"
        base = ChatterboxTTS.from_local(str(mdir), device="cpu")
        ps = base.t3.state_dict()
        cfg = base.t3.hp
        cfg.text_tokens_dict_size = vocab
        nt = T3(hp=cfg)
        nt = resize_and_load_t3_weights(nt, ps)
        del ps
        base.t3 = nt
        base.t3 = PeftModel.from_pretrained(base.t3, str(adapter), is_trainable=False).merge_and_unload()
        tok_vocab = Tokenizer.from_file(str(mdir / "tokenizer.json")).get_vocab()
        for n, p in base.t3.named_parameters():
            if ("text_emb" in n or "text_head" in n) and p.dim() == 2:
                for b_ch, d_ch in {"ঢ": "ধ", "খ": "ক"}.items():
                    if b_ch in tok_vocab and d_ch in tok_vocab and p.shape[0] > max(tok_vocab[b_ch], tok_vocab[d_ch]):
                        with torch.no_grad():
                            p[tok_vocab[b_ch]] = p[tok_vocab[d_ch]]
        try:
            tmp_cache = fp16_cache.with_suffix(".tmp.safetensors")
            save_file({k: v.half().contiguous() for k, v in base.t3.state_dict().items()}, str(tmp_cache))
            os.replace(tmp_cache, fp16_cache)
        except Exception:
            pass
        base.t3.to(device=t3_device, dtype=t3_dtype).eval()
        base.s3gen.to("cpu", dtype=torch.float32).eval()
        base.ve.to("cpu", dtype=torch.float32).eval()
        base.device = "cpu"

    gc.collect()
    if t3_device == "mps":
        torch.mps.empty_cache()

    inst = BanglaTTSCls.__new__(BanglaTTSCls)
    inst.root = str(kit_dir)
    inst.device = t3_device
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
    progress_cb: Callable[[int, int, str], None] | None = None,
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
    timeout_sec = max(180, 75 * len(prep_items))
    tail_logs: list[str] = []
    timed_out = False
    with heavy_stage_lock:
        try:
            proc = subprocess.Popen(
                [str(CLONER_VENV_PY), str(script_py), str(manifest_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
            )

            def _kill_on_timeout() -> None:
                nonlocal timed_out
                timed_out = True
                try:
                    proc.kill()
                except Exception:
                    pass

            timer = threading.Timer(timeout_sec, _kill_on_timeout)
            timer.daemon = True
            timer.start()
            try:
                if proc.stdout is not None:
                    for raw_line in proc.stdout:
                        line = raw_line.strip()
                        if not line:
                            continue
                        tail_logs.append(line)
                        if len(tail_logs) > 25:
                            tail_logs = tail_logs[-25:]
                        if line.startswith("{"):
                            try:
                                evt = json.loads(line)
                                if evt.get("type") == "progress" and progress_cb:
                                    done_n = int(evt.get("done") or 0)
                                    tot_n = max(1, int(evt.get("total") or len(prep_items)))
                                    progress_cb(done_n, tot_n, f"Voice {done_n}/{tot_n} (BanglaBox M1)")
                            except Exception:
                                pass
                rc = proc.wait()
            finally:
                timer.cancel()
            if timed_out:
                raise RuntimeError(f"Banglabox inference timed out after {timeout_sec}s")
            if rc != 0:
                raise RuntimeError(f"Banglabox inference failed ({rc}): {' | '.join(tail_logs[-6:])[-300:]}")
        finally:
            manifest_path.unlink(missing_ok=True)
            time.sleep(0.05)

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
