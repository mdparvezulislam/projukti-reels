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
from core.db import sqlite_store

T = TypeVar("T", bound=BaseModel)

# Ensures heavy local memory stages (Ollama, mlx-whisper, Playwright+FFmpeg) run sequentially on 8GB M1.
heavy_stage_lock = threading.Lock()


def get_runtime_setting(key: str, default: str = "") -> str:
    """Resolve setting from SQLite overrides first, then environment settings."""
    db_val = sqlite_store.get_setting(key, "")
    if db_val != "":
        return db_val
    env_val = getattr(settings, key.lower(), None)
    if env_val is not None and str(env_val) != "":
        return str(env_val)
    return default


class AIRouter:
    """Routes lightweight tasks to local Ollama (when available) and heavy/multimodal tasks to Gemini."""

    def __init__(self) -> None:
        self._client_lock = threading.Lock()
        self._clients: dict[tuple[str, str, str], genai.Client] = {}
        self._tts_cooldown_until: float = 0.0
        self._tts31_cooldown_until: float = 0.0

    def is_tts_rate_limited(self) -> bool:
        return time.monotonic() < self._tts_cooldown_until

    def is_tts31_rate_limited(self) -> bool:
        return time.monotonic() < self._tts31_cooldown_until

    def clear_tts_cooldown(self) -> None:
        self._tts_cooldown_until = 0.0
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
        base = get_runtime_setting("OLLAMA_BASE_URL", settings.ollama_base_url).rstrip("/")
        model = get_runtime_setting("OLLAMA_MODEL", settings.ollama_model)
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

    def unload_ollama(self) -> None:
        """Explicitly unload Ollama model from 8GB M1 unified memory."""
        base = get_runtime_setting("OLLAMA_BASE_URL", settings.ollama_base_url).rstrip("/")
        model = get_runtime_setting("OLLAMA_MODEL", settings.ollama_model)
        try:
            with httpx.Client(timeout=2.0) as client:
                client.post(f"{base}/api/generate", json={"model": model, "keep_alive": 0})
        except Exception:
            pass

    def ollama_generate_json(self, prompt: str, system: str = "") -> dict[str, Any] | None:
        """Run a lightweight JSON task on local Ollama qwen3.5:4b and unload immediately."""
        status = self.ollama_status()
        if not status["running"] or not status["model_pulled"]:
            return None

        base = status["base_url"]
        model = status["configured_model"]
        with heavy_stage_lock:
            try:
                with httpx.Client(timeout=90.0) as client:
                    resp = client.post(
                        f"{base}/api/generate",
                        json={
                            "model": model,
                            "system": system,
                            "prompt": prompt,
                            "format": "json",
                            "stream": False,
                            "think": False,
                            "keep_alive": 0,
                            "options": {"num_ctx": 4096, "temperature": 0.3},
                        },
                    )
                    resp.raise_for_status()
                    raw = resp.json().get("response", "{}")
                    return json.loads(raw)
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
        """Call Gemini Interactions API with strict Pydantic JSON schema."""
        client = self._gemini_v1()
        model_name = model or settings.gemini_script_model
        kwargs: dict[str, Any] = {
            "model": model_name,
            "input": prompt,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            "store": False,
        }
        if system_instruction:
            kwargs["system_instruction"] = system_instruction

        interaction = client.interactions.create(**kwargs)
        if not interaction.output_text:
            raise RuntimeError(f"Empty structured response from {model_name}")
        return schema_cls.model_validate_json(interaction.output_text)

    def gemini_multimodal_structured(
        self,
        prompt: str,
        image_paths: list[Path],
        schema_cls: type[T],
        model: str | None = None,
    ) -> T:
        """Evaluate images + text prompt with Gemini Interactions API structured output."""
        client = self._gemini_v1()
        model_name = model or settings.gemini_script_model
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
            model=settings.gemini_decision_model,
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

        tts_model = get_runtime_setting("GEMINI_TTS_MODEL", settings.gemini_tts_model)
        if tts_model == "gemini-3.8-flash-lite-tts":
            tts_model = "gemini-3.8-flash-tts"
        resp: httpx.Response | None = None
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
            time.sleep(0.6)
        assert resp is not None
        if resp.status_code == 429:
            self._tts_cooldown_until = time.monotonic() + 600.0
            raise RuntimeError(f"Gemini TTS rate limit (429): {resp.text[:160]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini TTS HTTP {resp.status_code}: {resp.text[:200]}")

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
                model="gemini-3.1-flash-tts-preview",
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
            async with live_client.aio.live.connect(model="gemini-4-live", config=cfg) as session:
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
        """Generate vertical B-roll illustration via v1beta Nano Banana models."""
        client = self._gemini_v1beta(timeout_ms=15_000)
        interaction = client.interactions.create(
            model=settings.gemini_image_model,
            input=prompt,
            response_modalities=["image"],
            response_format={"type": "image", "aspect_ratio": aspect_ratio},
            store=False,
        )
        if not interaction.output_image or not interaction.output_image.data:
            raise RuntimeError("Gemini image generation returned empty output.")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(base64.b64decode(interaction.output_image.data))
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
        model_name = model or get_runtime_setting(
            "GEMINI_VISION_MODEL", settings.gemini_vision_model
        )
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
        """Transcribe speech via gemini-3.5-transcribe when local mlx-whisper is unavailable."""
        client = self._get_client("v1", timeout_ms=90_000)
        model_name = get_runtime_setting(
            "GEMINI_TRANSCRIBE_MODEL", settings.gemini_transcribe_model
        )
        mime = "audio/wav" if audio_path.suffix.lower() == ".wav" else "audio/mp3"
        uploaded_name: str | None = None
        try:
            size_mb = audio_path.stat().st_size / (1024 * 1024)
            if size_mb <= 8.0:
                b64 = base64.b64encode(audio_path.read_bytes()).decode("utf-8")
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
                            {
                                "type": "text",
                                "text": (
                                    f"Transcribe this audio accurately (language hint: {language_hint}). "
                                    "Preserve natural Bangla, Banglish, or English words verbatim."
                                ),
                            },
                        ],
                    }
                ],
                store=False,
            )
            return (interaction.output_text or "").strip()
        finally:
            if uploaded_name:
                try:
                    client.files.delete(name=uploaded_name)
                except Exception:
                    pass

    def gemini_generate_video_clip(
        self,
        prompt: str,
        out_mp4: Path,
        duration_sec: int = 4,
        aspect_ratio: str = "9:16",
        resolution: str = "720p",
    ) -> Path:
        """Generate a short 9:16 pattern-interrupt clip via Gemini Omni 1.2 Flash."""
        client = self._get_client("v1", timeout_ms=300_000)
        model_name = get_runtime_setting("GEMINI_VIDEO_MODEL", settings.gemini_video_model)
        dur = max(3, min(15, int(duration_sec)))
        interaction = client.interactions.create(
            model=model_name,
            input=prompt,
            response_format={
                "type": "video",
                "aspect_ratio": aspect_ratio,
                "duration": dur,
                "resolution": resolution,
            },
            store=False,
        )
        out_video = getattr(interaction, "output_video", None)
        if not out_video:
            raise RuntimeError("Gemini Omni returned empty video output.")
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        if getattr(out_video, "data", None):
            out_mp4.write_bytes(base64.b64decode(out_video.data))
            return out_mp4
        if getattr(out_video, "uri", None):
            data = client.files.download(file=out_video)
            out_mp4.write_bytes(data)
            return out_mp4
        raise RuntimeError("Gemini Omni returned neither video bytes nor file URI.")

    def gemini_generate_music(self, prompt: str, out_audio: Path) -> Path:
        """Generate a royalty-free background music track via Lyria 3.5."""
        client = self._get_client("v1", timeout_ms=120_000)
        model_name = get_runtime_setting("GEMINI_MUSIC_MODEL", settings.gemini_music_model)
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
