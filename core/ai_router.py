"""Hybrid AI Router: Local Ollama (qwen3.5:4b) + Google Gemini 4 / 3.5 / 3.8 TTS / Decision 1 / Nano Banana."""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import json
import os
import threading
import time
import wave
from pathlib import Path
from typing import Any, TypeVar

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel

from core.config import settings
from core.model_registry import get_model, get_model_chain, ollama_base_url
from core.runtime import get_runtime_setting

T = TypeVar("T", bound=BaseModel)

# Ensures heavy local memory stages (Ollama, mlx-whisper, Playwright+FFmpeg) run sequentially on 8GB M1.
heavy_stage_lock = threading.Lock()


class AIRouter:
    """Routes lightweight tasks to local Ollama (when available) and heavy/multimodal tasks to Gemini."""

    def __init__(self) -> None:
        self._client_lock = threading.Lock()
        self._clients: dict[tuple[str, str, str], genai.Client] = {}
        self._tts_cooldown_until: float = 0.0
        self._tts_model_cooldowns: dict[str, float] = {}
        self._tts31_cooldown_until: float = 0.0
        self._image_cooldown_until: float = 0.0
        self._structured_cooldowns: dict[str, float] = {}

    def is_tts_rate_limited(self) -> bool:
        now = time.monotonic()
        if now < self._tts_cooldown_until:
            return True
        chain = get_model_chain("tts")
        return bool(chain) and all(now < self._tts_model_cooldowns.get(m, 0.0) for m in chain)

    def is_tts31_rate_limited(self) -> bool:
        return time.monotonic() < self._tts31_cooldown_until

    def clear_tts_cooldown(self) -> None:
        self._tts_cooldown_until = 0.0
        self._tts_model_cooldowns.clear()
        self._tts31_cooldown_until = 0.0

    def gemini_api_key(self) -> str:
        return get_runtime_setting("GEMINI_API_KEY", settings.gemini_api_key)

    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key().strip())

    def _get_client(
        self, api_version: str = "v1", timeout_ms: int = 60_000, fast_fail: bool = False
    ) -> genai.Client:
        key = self.gemini_api_key().strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        cache_key = (key, api_version, f"{timeout_ms}:{int(fast_fail)}")
        with self._client_lock:
            client = self._clients.get(cache_key)
            if client is None:
                opts: dict[str, Any] = {"timeout": timeout_ms}
                if api_version != "v1":
                    opts["api_version"] = api_version
                if fast_fail:
                    opts["retry_options"] = {"attempts": 1}
                client = genai.Client(api_key=key, http_options=opts)
                self._clients[cache_key] = client
            return client

    def _gemini_v1(self) -> genai.Client:
        return self._get_client("v1", timeout_ms=45_000, fast_fail=True)

    def _gemini_v1beta(self, timeout_ms: int = 60_000) -> genai.Client:
        return self._get_client("v1beta", timeout_ms=timeout_ms)

    def ollama_status(self) -> dict[str, Any]:
        base = ollama_base_url().rstrip("/")
        model = get_model("ollama")
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{base}/api/tags")
                resp.raise_for_status()
                models = [m.get("name", "") for m in resp.json().get("models", [])]
                return {
                    "running": True,
                    "base_url": base,
                    "configured_model": model,
                    "model_pulled": any(
                        model in m or m.startswith(model.split(":")[0]) for m in models
                    ),
                    "available_models": models,
                }
        except Exception as exc:
            return {
                "running": False,
                "base_url": base,
                "configured_model": model,
                "model_pulled": False,
                "error": str(exc),
            }

    def _ollama_keep_alive(self) -> int | str:
        """Default to 0 on 8 GB Apple M1 so the 4.2 GB model unloads before Chromium/FFmpeg run."""
        raw = str(get_runtime_setting("OLLAMA_KEEP_ALIVE", "0")).strip()
        if not raw:
            return 0
        if raw.lstrip("-").isdigit():
            return int(raw)
        return raw

    def unload_ollama(self, *, force: bool = False) -> None:
        """Unload Ollama model only when forced or when OLLAMA_KEEP_ALIVE=0."""
        if not force and self._ollama_keep_alive() != 0:
            return
        base = ollama_base_url().rstrip("/")
        model = get_model("ollama")
        try:
            with httpx.Client(timeout=2.0) as client:
                client.post(f"{base}/api/generate", json={"model": model, "keep_alive": 0})
        except Exception:
            pass

    def ollama_generate_json(
        self,
        prompt: str,
        system: str = "",
        *,
        json_schema: dict[str, Any] | None = None,
        timeout: float = 45.0,
        temperature: float = 0.3,
    ) -> dict[str, Any] | None:
        """Run a lightweight JSON task on local Ollama (stays warm while project runs by default)."""
        status = self.ollama_status()
        if not status["running"] or not status["model_pulled"]:
            return None

        base = status["base_url"]
        model = status["configured_model"]
        fmt_val: Any = json_schema if isinstance(json_schema, dict) else "json"
        keep_alive = self._ollama_keep_alive()
        with heavy_stage_lock:
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(
                        f"{base}/api/generate",
                        json={
                            "model": model,
                            "system": system,
                            "prompt": prompt,
                            "format": fmt_val,
                            "stream": False,
                            "think": False,
                            "keep_alive": keep_alive,
                            "options": {"num_ctx": 4096, "temperature": temperature},
                        },
                    )
                    resp.raise_for_status()
                    raw = resp.json().get("response", "{}")
                    parsed = json.loads(raw)
                    return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None
            finally:
                self.unload_ollama()

    def gemini_structured(
        self,
        prompt: str,
        schema_cls: type[T],
        model: str | None = None,
        system_instruction: str | None = None,
    ) -> T:
        """Call Gemini Interactions API with strict Pydantic JSON schema + smart quota-aware cooldown."""
        client = self._get_client(api_version="v1", timeout_ms=28_000, fast_fail=True)
        primary = model or get_model("script")
        raw_candidates: list[str] = [primary]
        for fb in get_model_chain("script"):
            if fb and fb not in raw_candidates:
                raw_candidates.append(fb)
        now = time.monotonic()
        candidates = [m for m in raw_candidates if now >= self._structured_cooldowns.get(m, 0.0)]
        if not candidates:
            candidates = raw_candidates
        candidates = candidates[:3]

        base_kwargs: dict[str, Any] = {
            "input": prompt,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            "store": False,
        }
        if system_instruction:
            base_kwargs["system_instruction"] = system_instruction

        last_exc: Exception | None = None
        for model_name in candidates:
            kwargs = {**base_kwargs, "model": model_name}
            for attempt in range(2):
                try:
                    interaction = client.interactions.create(**kwargs)
                    raw_txt = (interaction.output_text or "").strip()
                    if not raw_txt:
                        raise RuntimeError(f"Empty structured response from {model_name}")
                    if raw_txt.startswith("```"):
                        raw_txt = raw_txt.strip("` \n")
                        if raw_txt.lower().startswith("json"):
                            raw_txt = raw_txt[4:].strip()
                    return schema_cls.model_validate_json(raw_txt)
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc).lower()
                    # Daily quota/billing 429 -> cool down 1 hour (stop wasting round-trips on exhausted models!)
                    if "429" in msg and ("quota" in msg or "billing" in msg):
                        self._structured_cooldowns[model_name] = time.monotonic() + 3600.0
                        break
                    if any(tok in msg for tok in ("404", "not found")):
                        self._structured_cooldowns[model_name] = time.monotonic() + 3600.0
                        break
                    # Transient 503/502/timeout -> short 45s cooldown (never lock out working primary for 5 min!)
                    if any(tok in msg for tok in ("503", "502", "500", "429", "unavailable", "high demand", "timeout", "deadline")):
                        self._structured_cooldowns[model_name] = time.monotonic() + 45.0
                        break
                    # Rare empty/schema glitch on primary model -> retry once cleanly (~1s) before falling back to 65s Ollama!
                    if attempt == 0 and any(tok in msg for tok in ("empty structured", "validationerror", "json")):
                        continue
                    raise
        assert last_exc is not None
        raise last_exc

    def gemini_multimodal_structured(
        self,
        prompt: str,
        image_paths: list[Path],
        schema_cls: type[T],
        model: str | None = None,
    ) -> T:
        """Evaluate images + text prompt with Gemini Interactions API structured output."""
        client = self._gemini_v1()
        model_name = model or get_model("script")
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for img_path in image_paths:
            if img_path.exists():
                b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                content.append({"type": "image", "mime_type": mime, "data": b64})

        interaction = client.interactions.create(
            model=model_name,
            input=[{"type": "user_input", "content": content}],
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            store=False,
        )
        if not interaction.output_text:
            raise RuntimeError("Empty multimodal QC response from Gemini.")
        return schema_cls.model_validate_json(interaction.output_text)

    def gemini_decision_check(
        self,
        text_context: str,
        image_paths: list[Path],
        questions: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """Run calibrated QC/copyright checks using gemini-decision-1 on v1beta."""
        client = self._gemini_v1beta()
        parts: list[dict[str, Any]] = [{"type": "text", "text": text_context}]
        for img_path in image_paths:
            if img_path.exists():
                b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                parts.append({"type": "image", "mime_type": mime, "data": b64})

        result = client.decisions.create(
            model=get_model("decision"),
            input=parts,
            questions=questions,
        )
        parsed: dict[str, Any] = {}
        for key, ans in (result.answers or {}).items():
            parsed[key] = ans.model_dump() if hasattr(ans, "model_dump") else dict(ans)
        return parsed

    def gemini_tts(
        self, text: str, out_wav: Path, voice: str = "bn-in-podcaster-1", style: str = ""
    ) -> Path:
        """Synthesize expressive TTS audio via direct fail-fast REST (no infinite SDK 429 retries)."""
        if self.is_tts_rate_limited():
            raise RuntimeError("Gemini TTS daily/rate quota cooldown active; using fast fallback.")
        key = self.gemini_api_key().strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        ann: list[dict[str, Any]] = []
        if style:
            ann.append({"type": "speech_metadata", "style": style})
        text_block: dict[str, Any] = {"type": "text", "text": text}
        if ann:
            text_block["annotations"] = ann

        candidates = [m for m in get_model_chain("tts") if time.monotonic() >= self._tts_model_cooldowns.get(m, 0.0)]
        if not candidates:
            raise RuntimeError("Gemini TTS daily/rate quota cooldown active; using fast fallback.")

        resp: httpx.Response | None = None
        last_err = ""
        for tts_model in candidates:
            resp = None
            for attempt in range(2):
                try:
                    resp = httpx.post(
                        "https://generativelanguage.googleapis.com/v1beta/interactions",
                        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                        json={
                            "model": tts_model,
                            "input": [{"type": "user_input", "content": [text_block]}],
                            "response_format": {"type": "audio"},
                            "generation_config": {"speech_config": [{"voice": voice}]},
                            "store": False,
                        },
                        timeout=28.0,
                    )
                    if resp.status_code < 500 or attempt == 1:
                        break
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 1:
                        raise
                time.sleep(0.5)
            assert resp is not None
            if resp.status_code == 429:
                self._tts_model_cooldowns[tts_model] = time.monotonic() + 600.0
                last_err = f"Gemini TTS rate limit (429) on {tts_model}: {resp.text[:160]}"
                continue
            if resp.status_code >= 400:
                last_err = f"Gemini TTS HTTP {resp.status_code} ({tts_model}): {resp.text[:200]}"
                if tts_model == candidates[-1]:
                    raise RuntimeError(last_err)
                continue
            break
        else:
            if candidates:
                self._tts_cooldown_until = min(self._tts_model_cooldowns.get(m, 0.0) for m in candidates)
            raise RuntimeError(last_err or "Gemini TTS rate limit (429): all TTS models cooled down.")

        assert resp is not None
        if resp.status_code >= 400:
            raise RuntimeError(last_err or f"Gemini TTS HTTP {resp.status_code}: {resp.text[:200]}")

        payload = resp.json()
        audio_b64 = ""
        for step in reversed(payload.get("steps") or []):
            if step.get("type") == "model_output":
                for part in reversed(step.get("content") or []):
                    if part.get("type") == "audio" and part.get("data"):
                        audio_b64 = str(part["data"])
                        break
            if audio_b64:
                break
        if not audio_b64:
            out_audio = payload.get("output_audio") or {}
            audio_b64 = str(out_audio.get("data") or "")
        if not audio_b64:
            raise RuntimeError("Gemini TTS returned empty audio payload.")

        raw_bytes = base64.b64decode(audio_b64)
        if len(raw_bytes) < 1200:
            raise RuntimeError("Gemini TTS returned truncated audio payload.")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tmp_wav = out_wav.with_suffix(".wav.tmp")
        tmp_wav.write_bytes(raw_bytes)
        os.replace(tmp_wav, out_wav)
        return out_wav

    def gemini_tts_segments(
        self,
        segments: list[tuple[str, str]],
        out_wav: Path,
        voice: str = "voice_s96wfse3hn7k",
    ) -> Path:
        """Synthesize an entire Reel's narration segments in ONE unified Gemini 3.8 TTS request for vocal continuity & 7x quota efficiency."""
        if not segments:
            raise ValueError("segments cannot be empty")
        if self.is_tts_rate_limited():
            raise RuntimeError("Gemini TTS daily/rate quota cooldown active; using fast fallback.")
        key = self.gemini_api_key().strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        content_blocks: list[dict[str, Any]] = []
        last_idx = len(segments) - 1
        for i, (seg_text, seg_style) in enumerate(segments):
            txt = seg_text.strip()
            if i < last_idx and "<long pause>" not in txt:
                txt = f"{txt} <long pause>"
            blk: dict[str, Any] = {"type": "text", "text": txt}
            if seg_style.strip():
                blk["annotations"] = [{"type": "speech_metadata", "style": seg_style.strip()}]
            content_blocks.append(blk)

        candidates = [
            m for m in get_model_chain("tts") if time.monotonic() >= self._tts_model_cooldowns.get(m, 0.0)
        ]
        if not candidates:
            raise RuntimeError("Gemini TTS daily/rate quota cooldown active; using fast fallback.")

        resp: httpx.Response | None = None
        last_err = ""
        for tts_model in candidates:
            resp = None
            for attempt in range(2):
                try:
                    resp = httpx.post(
                        "https://generativelanguage.googleapis.com/v1beta/interactions",
                        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                        json={
                            "model": tts_model,
                            "input": [{"type": "user_input", "content": content_blocks}],
                            "response_format": {"type": "audio"},
                            "generation_config": {"speech_config": [{"voice": voice}]},
                            "store": False,
                        },
                        timeout=45.0,
                    )
                    if resp.status_code < 500 or attempt == 1:
                        break
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 1:
                        raise
                time.sleep(0.5)
            assert resp is not None
            if resp.status_code == 429:
                self._tts_model_cooldowns[tts_model] = time.monotonic() + 600.0
                last_err = f"Gemini TTS rate limit (429) on {tts_model}: {resp.text[:160]}"
                continue
            if resp.status_code >= 400:
                last_err = f"Gemini TTS HTTP {resp.status_code} ({tts_model}): {resp.text[:200]}"
                if tts_model == candidates[-1]:
                    raise RuntimeError(last_err)
                continue
            break
        else:
            if candidates:
                self._tts_model_cooldowns = dict(self._tts_model_cooldowns)
                self._tts_cooldown_until = min(self._tts_model_cooldowns.get(m, 0.0) for m in candidates)
            raise RuntimeError(last_err or "Gemini TTS batch rate limit (429).")

        assert resp is not None
        if resp.status_code >= 400:
            raise RuntimeError(last_err or f"Gemini TTS HTTP {resp.status_code}: {resp.text[:200]}")

        payload = resp.json()
        audio_b64 = ""
        for step in reversed(payload.get("steps") or []):
            if step.get("type") == "model_output":
                for part in reversed(step.get("content") or []):
                    if part.get("type") == "audio" and part.get("data"):
                        audio_b64 = str(part["data"])
                        break
            if audio_b64:
                break
        if not audio_b64:
            out_audio = payload.get("output_audio") or {}
            audio_b64 = str(out_audio.get("data") or "")
        if not audio_b64:
            raise RuntimeError("Gemini TTS batch returned empty audio payload.")

        raw_bytes = base64.b64decode(audio_b64)
        if len(raw_bytes) < 2000:
            raise RuntimeError("Gemini TTS batch returned truncated audio payload.")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tmp_wav = out_wav.with_suffix(".wav.tmp")
        tmp_wav.write_bytes(raw_bytes)
        os.replace(tmp_wav, out_wav)
        return out_wav

    def gemini_tts_31(
        self,
        text: str,
        out_wav: Path,
        voice: str = "Puck",
        style: str = "lively, warm, conversational",
        gender: str = "male",
        language: str = "bn",
    ) -> Path:
        """High-emotion studio voice via gemini-3.1-flash-tts-preview (24kHz PCM WAV)."""
        if self.is_tts31_rate_limited():
            raise RuntimeError("Gemini 3.1 TTS quota cooldown active; using fast fallback.")
        client = self._gemini_v1beta(timeout_ms=35_000)
        lang_hint = "natural Bangladeshi Bengali" if language == "bn" else "natural American English"
        prompt = f"Speak as a {gender} narrator in a {style} voice in {lang_hint}: {text}"
        try:
            resp = client.models.generate_content(
                model=get_model("tts31"),
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                        )
                    ),
                ),
            )
        except Exception as exc:
            err_s = str(exc)
            if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s:
                self._tts31_cooldown_until = time.monotonic() + 600.0
            raise

        pcm_data = b""
        candidates = getattr(resp, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            for part in candidates[0].content.parts or []:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    pcm_data = inline.data
                    break
        if len(pcm_data) < 2000:
            raise RuntimeError("Gemini 3.1 Flash TTS returned empty audio payload.")

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tmp_wav = out_wav.with_suffix(".wav.tmp")
        try:
            with wave.open(str(tmp_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(pcm_data)
            os.replace(tmp_wav, out_wav)
        except BaseException:
            tmp_wav.unlink(missing_ok=True)
            raise
        return out_wav

    def gemini_live_tts(
        self,
        text: str,
        out_wav: Path,
        voice_name: str = "Puck",
        system_instruction: str = "",
    ) -> Path:
        """Real-time studio human voice synthesis via Gemini 4 Live Audio WebSocket (24kHz PCM WAV)."""
        key = self.gemini_api_key().strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        sys_text = system_instruction.strip() or (
            "তুমি একজন বাংলাদেশি বাংলা ভয়েস আর্টিস্ট। ব্যবহারকারী যে বাক্যটি দেবে, সেটি হুবহু একবার বাংলা ভাষায় আবেগ ও স্বাভাবিক উচ্চারণে পড়বে। কোনো অনুবাদ বা অতিরিক্ত কথা বলবে না।"
        )

        async def _synth() -> bytes:
            live_client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
            cfg = types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                    )
                ),
                system_instruction=types.Content(parts=[types.Part(text=sys_text)]),
            )
            pcm = bytearray()
            async with live_client.aio.live.connect(model=get_model("tts_live"), config=cfg) as session:
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=text)]),
                    turn_complete=True,
                )
                async for resp in session.receive():
                    sc = resp.server_content
                    if sc and sc.model_turn:
                        for part in sc.model_turn.parts:
                            if part.inline_data and part.inline_data.data:
                                pcm.extend(part.inline_data.data)
                    if sc and sc.turn_complete:
                        break
            return bytes(pcm)

        def _run_in_new_loop() -> bytes:
            return asyncio.run(asyncio.wait_for(_synth(), timeout=20.0))

        try:
            asyncio.get_running_loop()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pcm_data = pool.submit(_run_in_new_loop).result()
        except RuntimeError:
            pcm_data = _run_in_new_loop()

        if len(pcm_data) < 4000:
            raise RuntimeError(f"Gemini 4 Live returned insufficient audio ({len(pcm_data)} bytes).")

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tmp_wav = out_wav.with_suffix(".wav.tmp")
        try:
            with wave.open(str(tmp_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(pcm_data)
            os.replace(tmp_wav, out_wav)
        except BaseException:
            tmp_wav.unlink(missing_ok=True)
            raise
        return out_wav

    def gemini_generate_image(
        self, prompt: str, out_path: Path, aspect_ratio: str = "9:16"
    ) -> Path:
        """Generate vertical B-roll illustration via v1beta REST with strict timeout & cooldown."""
        if time.monotonic() < self._image_cooldown_until:
            raise RuntimeError("Gemini image generation cooldown active; using fast stock fallback.")
        key = self.gemini_api_key().strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        try:
            resp = httpx.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json={
                    "model": get_model("image"),
                    "input": prompt,
                    "response_modalities": ["image"],
                    "response_format": {"type": "image", "aspect_ratio": aspect_ratio},
                    "store": False,
                },
                timeout=12.0,
            )
            if resp.status_code >= 400:
                self._image_cooldown_until = time.monotonic() + 600.0
                raise RuntimeError(f"Gemini image HTTP {resp.status_code}: {resp.text[:160]}")
            payload = resp.json()
        except Exception:
            self._image_cooldown_until = time.monotonic() + 600.0
            raise
        img_b64 = ""
        for step in reversed(payload.get("steps") or []):
            if step.get("type") == "model_output":
                for part in reversed(step.get("content") or []):
                    if part.get("type") == "image" and part.get("data"):
                        img_b64 = str(part["data"])
                        break
            if img_b64:
                break
        if not img_b64:
            img_b64 = str((payload.get("output_image") or {}).get("data") or "")
        if not img_b64:
            self._image_cooldown_until = time.monotonic() + 300.0
            raise RuntimeError("Gemini image generation returned empty output.")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(base64.b64decode(img_b64))
        return out_path

    def _upload_and_wait(self, client: genai.Client, file_path: Path, mime_type: str | None = None) -> Any:
        """Upload media file to Gemini Files API and poll until ACTIVE."""
        uploaded = client.files.upload(
            file=str(file_path),
            config={"mime_type": mime_type} if mime_type else None,
        )
        deadline = time.monotonic() + 120.0
        while time.monotonic() < deadline:
            info = client.files.get(name=uploaded.name)
            state_str = str(getattr(info.state, "name", info.state) or "").upper()
            if "ACTIVE" in state_str:
                return info
            if "FAILED" in state_str:
                raise RuntimeError(f"Gemini file processing failed for {file_path.name}")
            time.sleep(1.5)
        return uploaded

    def gemini_analyze_media_structured(
        self,
        prompt: str,
        schema_cls: type[T],
        video_path: Path | None = None,
        audio_path: Path | None = None,
        image_paths: list[Path] | None = None,
        model: str | None = None,
        fast_fail: bool = True,
    ) -> T:
        """Analyze video/audio/frames with Gemini and return strict Pydantic JSON."""
        client = self._get_client("v1", timeout_ms=45_000, fast_fail=fast_fail)
        model_name = model or get_model("vision")
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        uploaded_names: list[str] = []
        try:
            if video_path and video_path.exists():
                up = self._upload_and_wait(client, video_path, mime_type="video/mp4")
                uploaded_names.append(up.name)
                content.append(
                    {
                        "type": "video",
                        "uri": up.uri,
                        "mime_type": "video/mp4",
                        "processing": "agentic",
                    }
                )
            if audio_path and audio_path.exists():
                size_mb = audio_path.stat().st_size / (1024 * 1024)
                mime = "audio/wav" if audio_path.suffix.lower() == ".wav" else "audio/mp3"
                if size_mb <= 8.0:
                    b64 = base64.b64encode(audio_path.read_bytes()).decode("utf-8")
                    content.append({"type": "audio", "mime_type": mime, "data": b64})
                else:
                    up_a = self._upload_and_wait(client, audio_path, mime_type=mime)
                    uploaded_names.append(up_a.name)
                    content.append({"type": "audio", "uri": up_a.uri, "mime_type": mime})

            for img_path in image_paths or []:
                if img_path.exists():
                    b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
                    mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                    content.append({"type": "image", "mime_type": mime, "data": b64})

            interaction = client.interactions.create(
                model=model_name,
                input=[{"type": "user_input", "content": content}],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema_cls.model_json_schema(),
                },
                store=False,
            )
            if not interaction.output_text:
                raise RuntimeError(f"Empty multimodal analysis from {model_name}")
            return schema_cls.model_validate_json(interaction.output_text)
        finally:
            for name in uploaded_names:
                try:
                    client.files.delete(name=name)
                except Exception:
                    pass

    def gemini_transcribe_audio(self, audio_path: Path, language_hint: str = "bn") -> str:
        """Transcribe speech via Gemini v1beta transcribe model, falling back to ultra-cheap flash-lite."""
        mime = "audio/wav" if audio_path.suffix.lower() == ".wav" else "audio/mp3"
        raw_bytes = audio_path.read_bytes()
        size_mb = len(raw_bytes) / (1024 * 1024)
        prompt_text = (
            f"Transcribe this audio accurately (language hint: {language_hint}). "
            "Preserve natural Bangla, Banglish, or English words verbatim."
        )

        candidates: list[tuple[str, str]] = [
            ("v1beta", get_model("transcribe")),
            ("v1beta", get_model("fast")),
        ]
        last_err: Exception | None = None
        for api_ver, model_name in candidates:
            client = self._get_client(api_ver, timeout_ms=18_000, fast_fail=True)
            uploaded_name: str | None = None
            try:
                if size_mb <= 8.0:
                    b64 = base64.b64encode(raw_bytes).decode("utf-8")
                    audio_part: dict[str, Any] = {"type": "audio", "mime_type": mime, "data": b64}
                else:
                    up = self._upload_and_wait(client, audio_path, mime_type=mime)
                    uploaded_name = up.name
                    audio_part = {"type": "audio", "uri": up.uri, "mime_type": mime}

                interaction = client.interactions.create(
                    model=model_name,
                    input=[
                        {
                            "type": "user_input",
                            "content": [
                                audio_part,
                                {"type": "text", "text": prompt_text},
                            ],
                        }
                    ],
                    store=False,
                )
                txt = (interaction.output_text or "").strip()
                if txt:
                    return txt
            except Exception as exc:
                last_err = exc
            finally:
                if uploaded_name:
                    try:
                        client.files.delete(name=uploaded_name)
                    except Exception:
                        pass
        if last_err:
            raise last_err
        return ""

    def gemini_generate_video_clip(
        self,
        prompt: str,
        out_mp4: Path,
        duration_sec: int = 5,
        aspect_ratio: str = "9:16",
        resolution: str = "720p",
        first_frame_path: Path | None = None,
    ) -> Path:
        """Generate a continuous 9:16 vertical video clip via Gemini Omni 1.2 Flash."""
        if not self.has_gemini():
            raise RuntimeError("GEMINI_API_KEY is missing; cannot call Gemini Omni.")

        dur = max(3, min(15, int(round(duration_sec))))
        res_val = resolution if resolution in {"360p", "720p", "1080p", "4k"} else "720p"
        raw_prompt = (prompt or "High-tech studio macro cinematography").strip()
        if "no scene cuts" not in raw_prompt.lower() and "continuous" not in raw_prompt.lower():
            prompt_text = (
                "Continuous, unbroken vertical 9:16 cinema camera shot, no scene cuts, "
                "no text or watermarks, realistic lighting and natural physics: "
                f"{raw_prompt}"
            )
        else:
            prompt_text = raw_prompt

        last_err: Exception | None = None
        for api_ver in ("v1beta", "v1"):
            client = self._get_client(api_ver, timeout_ms=360_000)
            uploaded_file_name: str | None = None
            try:
                input_payload: Any = prompt_text
                if first_frame_path and first_frame_path.exists():
                    suffix = first_frame_path.suffix.lower()
                    mime = "image/png" if suffix == ".png" else "image/jpeg"
                    up = client.files.upload(file=str(first_frame_path))
                    uploaded_file_name = getattr(up, "name", None)
                    for _ in range(12):
                        state = getattr(up, "state", None)
                        state_name = getattr(state, "name", str(state or "")).upper()
                        if "ACTIVE" in state_name or not state_name:
                            break
                        if "FAILED" in state_name:
                            raise RuntimeError("First-frame upload failed in Gemini Files API.")
                        time.sleep(1.0)
                        if uploaded_file_name:
                            up = client.files.get(name=uploaded_file_name)
                    f_uri = getattr(up, "uri", None)
                    if f_uri:
                        input_payload = [
                            {"type": "image", "uri": f_uri, "mime_type": mime},
                            {
                                "type": "text",
                                "text": f"{prompt_text} Use this image as the starting frame.",
                            },
                        ]

                for model_name in get_model_chain("video"):
                    try:
                        interaction = client.interactions.create(
                            model=model_name,
                            input=input_payload,
                            response_format={
                                "type": "video",
                                "aspect_ratio": aspect_ratio,
                                "duration": f"{dur}s",
                                "resolution": res_val,
                                "delivery": "uri",
                            },
                            store=True,
                        )
                    except Exception as first_exc:
                        # Retry inline mode with store=False if delivery=uri is blocked
                        last_err = first_exc
                        interaction = client.interactions.create(
                            model=model_name,
                            input=input_payload,
                            response_format={
                                "type": "video",
                                "aspect_ratio": aspect_ratio,
                                "duration": f"{dur}s",
                                "resolution": res_val,
                                "delivery": "inline",
                            },
                            store=False,
                        )

                    out_video = getattr(interaction, "output_video", None)
                    if not out_video:
                        raise RuntimeError(f"{model_name} returned empty output_video.")
                    out_mp4.parent.mkdir(parents=True, exist_ok=True)
                    if getattr(out_video, "data", None):
                        out_mp4.write_bytes(base64.b64decode(out_video.data))
                        return out_mp4
                    vid_uri = getattr(out_video, "uri", None)
                    if vid_uri:
                        data = client.files.download(file=vid_uri)
                        if isinstance(data, bytes) and len(data) > 1024:
                            out_mp4.write_bytes(data)
                            return out_mp4
                        data2 = client.files.download(file=out_video)
                        out_mp4.write_bytes(data2)
                        return out_mp4
                    raise RuntimeError(f"{model_name} returned neither video bytes nor file URI.")
            except Exception as exc:
                last_err = exc
            finally:
                if uploaded_file_name:
                    try:
                        client.files.delete(name=uploaded_file_name)
                    except Exception:
                        pass
        raise RuntimeError(f"Gemini Omni video generation unavailable: {last_err}")

    def gemini_generate_music(self, prompt: str, out_audio: Path) -> Path:
        """Generate a royalty-free background music track via Lyria 3.5."""
        client = self._get_client("v1", timeout_ms=120_000)
        model_name = get_model("music")
        interaction = client.interactions.create(
            model=model_name,
            input=prompt,
            response_modalities=["audio"],
            store=False,
        )
        out_audio_obj = getattr(interaction, "output_audio", None)
        if not out_audio_obj or not getattr(out_audio_obj, "data", None):
            raise RuntimeError("Lyria returned empty audio output.")
        out_audio.parent.mkdir(parents=True, exist_ok=True)
        out_audio.write_bytes(base64.b64decode(out_audio_obj.data))
        return out_audio


ai_router = AIRouter()
