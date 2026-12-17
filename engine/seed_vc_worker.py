"""Isolated batch Seed-VC neural voice conversion worker (executed by vendor/seed-vc/.venv/bin/python)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from pathlib import Path
from typing import Any


def _run_batch(job_json_path: Path, seed_vc_dir: Path) -> None:
    warnings.simplefilter("ignore")
    payload: dict[str, Any] = json.loads(job_json_path.resolve().read_text(encoding="utf-8"))
    target_path = Path(payload["target_wav"]).resolve()
    items: list[dict[str, str]] = [
        {
            "source_wav": str(Path(it["source_wav"]).resolve()),
            "out_wav": str(Path(it["out_wav"]).resolve()),
        }
        for it in payload["items"]
    ]
    diffusion_steps = int(payload.get("diffusion_steps", 20))
    cfg_rate = float(payload.get("inference_cfg_rate", 0.72))
    length_adjust = float(payload.get("length_adjust", 1.0))

    os.chdir(seed_vc_dir.resolve())
    os.environ.setdefault("HF_HUB_CACHE", str(seed_vc_dir.resolve() / "checkpoints" / "hf_cache"))
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    sys.path.insert(0, str(seed_vc_dir.resolve()))

    import librosa
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio
    import yaml
    from hf_utils import load_custom_model_from_hf
    from huggingface_hub import hf_hub_download
    from modules.audio import mel_spectrogram
    from modules.campplus.DTDNN import CAMPPlus
    from modules.commons import build_model, load_checkpoint, recursive_munch

    if torch.cuda.is_available():
        device = torch.device("cuda")
    elif torch.backends.mps.is_available():
        device = torch.device("mps")
    else:
        device = torch.device("cpu")

    # Auto-prefer 44.1 kHz F0-Conditioned Seed-VC + RMVPE when all weights are cached locally
    use_44k_f0 = False
    try:
        ckpt_cache = str(seed_vc_dir / "checkpoints")
        hf_hub_download(
            "Plachta/Seed-VC",
            "DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth",
            cache_dir=ckpt_cache,
            local_files_only=True,
        )
        hf_hub_download(
            "lj1995/VoiceConversionWebUI",
            "rmvpe.pt",
            cache_dir=ckpt_cache,
            local_files_only=True,
        )
        hf_hub_download("nvidia/bigvgan_v2_44khz_128band_512x", "bigvgan_generator.pt", local_files_only=True)
        use_44k_f0 = True
    except Exception:
        use_44k_f0 = False

    if use_44k_f0:
        dit_ckpt, dit_cfg = load_custom_model_from_hf(
            "Plachta/Seed-VC",
            "DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth",
            "config_dit_mel_seed_uvit_whisper_base_f0_44k.yml",
        )
        from modules.rmvpe import RMVPE

        rmvpe_path = load_custom_model_from_hf("lj1995/VoiceConversionWebUI", "rmvpe.pt", None)
        f0_extractor = RMVPE(rmvpe_path, is_half=False, device=device)
        f0_fn = f0_extractor.infer_from_audio
    else:
        dit_ckpt, dit_cfg = load_custom_model_from_hf(
            "Plachta/Seed-VC",
            "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
            "config_dit_mel_seed_uvit_whisper_small_wavenet.yml",
        )
        f0_fn = None

    config = yaml.safe_load(Path(dit_cfg).read_text(encoding="utf-8"))
    model_params = recursive_munch(config["model_params"])
    model_params.dit_type = "DiT"
    model = build_model(model_params, stage="DiT")
    model, _, _, _ = load_checkpoint(
        model, None, dit_ckpt, load_only_params=True, ignore_modules=[], is_distributed=False
    )
    for key in model:
        model[key].eval()
        model[key].to(device)
    model.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=8192)

    camp_ckpt = load_custom_model_from_hf("funasr/campplus", "campplus_cn_common.bin", config_filename=None)
    campplus = CAMPPlus(feat_dim=80, embedding_size=192)
    campplus.load_state_dict(torch.load(camp_ckpt, map_location="cpu"))
    campplus.eval().to(device)

    from modules.bigvgan import bigvgan

    vocoder = bigvgan.BigVGAN.from_pretrained(model_params.vocoder.name, use_cuda_kernel=False)
    vocoder.remove_weight_norm()
    vocoder = vocoder.eval().to(device)

    from transformers import AutoFeatureExtractor, WhisperModel

    w_name = model_params.speech_tokenizer.name
    whisper_model = WhisperModel.from_pretrained(w_name, torch_dtype=torch.float16).to(device)
    del whisper_model.decoder
    w_fe = AutoFeatureExtractor.from_pretrained(w_name)

    def semantic_fn(waves_16k: torch.Tensor) -> torch.Tensor:
        inputs = w_fe([waves_16k.squeeze(0).cpu().numpy()], return_tensors="pt", return_attention_mask=True, sampling_rate=16000)
        feat = whisper_model._mask_input_features(inputs.input_features, attention_mask=inputs.attention_mask).to(device)
        with torch.no_grad():
            out = whisper_model.encoder(feat.to(whisper_model.encoder.dtype), output_attentions=False, output_hidden_states=False, return_dict=True)
        return out.last_hidden_state.to(torch.float32)[:, : waves_16k.size(-1) // 320 + 1]

    spec_p = config["preprocess_params"]["spect_params"]
    sr = int(config["preprocess_params"]["sr"])
    mel_args = {
        "n_fft": spec_p["n_fft"],
        "win_size": spec_p["win_length"],
        "hop_size": spec_p["hop_length"],
        "num_mels": spec_p["n_mels"],
        "sampling_rate": sr,
        "fmin": spec_p.get("fmin", 0),
        "fmax": None if spec_p.get("fmax", "None") == "None" else 8000,
        "center": False,
    }
    to_mel = lambda x: mel_spectrogram(x, **mel_args)  # noqa: E731

    ref_np, _ = librosa.load(str(target_path), sr=sr)
    # 18s reference inside a 36s context window lets up to 18s scenes synthesize in a single pass
    ref_t = torch.tensor(ref_np[: sr * 18]).unsqueeze(0).float().to(device)
    ref_16k = torchaudio.functional.resample(ref_t, sr, 16000)
    with torch.no_grad():
        s_ori = semantic_fn(ref_16k)
        mel2 = to_mel(ref_t.float())
        target2_len = torch.LongTensor([mel2.size(2)]).to(device)
        fbank2 = torchaudio.compliance.kaldi.fbank(ref_16k, num_mel_bins=80, dither=0, sample_frequency=16000)
        fbank2 = fbank2 - fbank2.mean(dim=0, keepdim=True)
        style2 = campplus(fbank2.unsqueeze(0))
        if use_44k_f0 and f0_fn is not None:
            f0_ori = torch.from_numpy(f0_fn(ref_16k[0], thred=0.03)).float().to(device)[None]
            voiced_log_f0_ori = torch.log(f0_ori[f0_ori > 1] + 1e-5)
            median_log_f0_ori = torch.median(voiced_log_f0_ori) if voiced_log_f0_ori.numel() > 0 else None
            std_log_f0_ori = torch.std(voiced_log_f0_ori) if voiced_log_f0_ori.numel() > 2 else None
        else:
            f0_ori = None
            median_log_f0_ori = None
            std_log_f0_ori = None
        prompt_cond, _, _, _, _ = model.length_regulator(s_ori, ylens=target2_len, n_quantizers=3, f0=f0_ori)

    hop_len = int(spec_p["hop_length"])
    max_ctx = sr // hop_len * 36
    overlap_frames = 16
    overlap_wave = overlap_frames * hop_len
    max_src_win = max_ctx - mel2.size(2)

    def crossfade(c1: np.ndarray, c2: np.ndarray, ov: int) -> np.ndarray:
        fo = np.cos(np.linspace(0, np.pi / 2, ov)) ** 2
        fi = np.cos(np.linspace(np.pi / 2, 0, ov)) ** 2
        if len(c2) < ov:
            c2[: len(c2)] = c2[: len(c2)] * fi[: len(c2)] + (c1[-ov:] * fo)[: len(c2)]
        else:
            c2[:ov] = c2[:ov] * fi + c1[-ov:] * fo
        return c2

    for item in items:
        src_p = Path(item["source_wav"])
        out_p = Path(item["out_wav"])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        src_np, _ = librosa.load(str(src_p), sr=sr)
        src_t = torch.tensor(src_np).unsqueeze(0).float().to(device)
        src_16k = torchaudio.functional.resample(src_t, sr, 16000)

        with torch.no_grad():
            s_alt = semantic_fn(src_16k[:, : 16000 * 30])
            mel = to_mel(src_t.float())
            t_lens = torch.LongTensor([int(mel.size(2) * length_adjust)]).to(device)
            if use_44k_f0 and f0_fn is not None and median_log_f0_ori is not None:
                f0_alt = torch.from_numpy(f0_fn(src_16k[0], thred=0.03)).float().to(device)[None]
                voiced_mask = f0_alt > 1
                if int(voiced_mask.sum().item()) > 2:
                    log_f0_alt = torch.log(f0_alt + 1e-5)
                    voiced_alt = log_f0_alt[voiced_mask]
                    med_alt = torch.median(voiced_alt)
                    std_alt = torch.clamp(torch.std(voiced_alt), min=0.05)
                    dyn_scale = float(torch.clamp(std_log_f0_ori / std_alt, min=0.95, max=1.35)) if std_log_f0_ori is not None else 1.0
                    shifted_log = log_f0_alt.clone()
                    shifted_log[voiced_mask] = ((voiced_alt - med_alt) * dyn_scale) + median_log_f0_ori
                    shifted_f0 = torch.exp(shifted_log)
                else:
                    shifted_f0 = f0_alt
            else:
                shifted_f0 = None

            cond, _, _, _, _ = model.length_regulator(s_alt, ylens=t_lens, n_quantizers=3, f0=shifted_f0)

            proc = 0
            chunks: list[np.ndarray] = []
            prev_c: torch.Tensor | None = None
            while proc < cond.size(1):
                c_cond = cond[:, proc : proc + max_src_win]
                is_last = proc + max_src_win >= cond.size(1)
                cat_c = torch.cat([prompt_cond, c_cond], dim=1)
                vc_tgt = model.cfm.inference(
                    cat_c,
                    torch.LongTensor([cat_c.size(1)]).to(device),
                    mel2,
                    style2,
                    None,
                    diffusion_steps,
                    inference_cfg_rate=cfg_rate,
                )
                vc_tgt = vc_tgt[:, :, mel2.size(-1) :]
                vc_w = vocoder(vc_tgt.float()).squeeze().reshape(1, -1)
                if proc == 0:
                    if is_last:
                        chunks.append(vc_w[0].cpu().numpy())
                        break
                    chunks.append(vc_w[0, :-overlap_wave].cpu().numpy())
                    prev_c = vc_w[0, -overlap_wave:]
                elif is_last:
                    assert prev_c is not None
                    chunks.append(crossfade(prev_c.cpu().numpy(), vc_w[0].cpu().numpy(), overlap_wave))
                    break
                else:
                    assert prev_c is not None
                    chunks.append(crossfade(prev_c.cpu().numpy(), vc_w[0, :-overlap_wave].cpu().numpy(), overlap_wave))
                    prev_c = vc_w[0, -overlap_wave:]
                proc += vc_tgt.size(2) - overlap_frames

        wave_np = np.concatenate(chunks).astype(np.float32)
        sf.write(str(out_p), wave_np, sr, subtype="PCM_16")
        print(f"Cloned: {out_p.name} ({len(wave_np)/sr:.2f}s)", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    parser.add_argument("--seed-vc-dir", required=True)
    args = parser.parse_args()
    _run_batch(Path(args.job), Path(args.seed_vc_dir))
