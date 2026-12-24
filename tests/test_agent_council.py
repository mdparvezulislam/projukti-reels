"""Unit tests for the 8-Agent Producer-Verifier Council."""

from __future__ import annotations

import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image

from agent.mix_verifier import verify_mix_and_captions
from agent.publish_verifier import verify_and_clean_publish_payload
from agent.research_verifier import verify_topic_facts
from agent.scene_verifier import verify_and_repair_scene_directions
from agent.visual_qa_agent import verify_scene_visual
from agent.voice_qa_agent import _word_match_ratio, verify_scene_audio
from core.agent_contracts import AgentVerdict, record_agent_verdict, summarize_agent_reports
from core.db import SQLiteStore


@pytest.fixture(autouse=True)
def _isolated_agent_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent unit tests from writing synthetic verdicts into production db/projukti.db."""
    test_store = SQLiteStore(tmp_path / "test_agent_council.db")
    monkeypatch.setattr("core.agent_contracts.sqlite_store", test_store)
    monkeypatch.setattr("agent.voice_qa_agent.sqlite_store", test_store)
    monkeypatch.setattr("agent.visual_qa_agent.sqlite_store", test_store)


def _make_sine_wav(path: Path, seconds: float = 3.0, amp: float = 0.4, sr: int = 16000) -> Path:
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False)
    samples = (np.sin(2 * np.pi * 240.0 * t) * amp * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return path


def test_word_match_ratio_bangla_and_slash_commands() -> None:
    expected = "চ্যাটজিপিটিতে /truth কমান্ডটা লিখুন আর উত্তর দেখুন"
    transcript = "চ্যাটজিপিটিতে স্ল্যাশ ট্রুথ কমান্ড লিখুন আর উত্তর দেখুন"
    assert _word_match_ratio(expected, transcript) >= 0.8


def test_voice_qa_detects_missing_and_silent_audio(tmp_path: Path) -> None:
    missing = verify_scene_audio(
        {"order_no": 1, "audio_path": str(tmp_path / "nope.wav"), "narration_text": "hello world"},
        use_stt=False,
    )
    assert not missing.passed
    assert missing.score == 0.0

    silent_wav = _make_sine_wav(tmp_path / "silent.wav", seconds=2.5, amp=0.001)
    silent = verify_scene_audio(
        {"order_no": 2, "audio_path": str(silent_wav), "narration_text": "one two three four five six"},
        use_stt=False,
    )
    assert not silent.passed
    assert any("silent" in i.lower() for i in silent.issues)

    good_wav = _make_sine_wav(tmp_path / "good.wav", seconds=3.0, amp=0.35)
    with patch("agent.voice_qa_agent.ai_router.has_gemini", return_value=False):
        ok = verify_scene_audio(
            {"order_no": 3, "audio_path": str(good_wav), "narration_text": "one two three four five six seven"},
            use_stt=False,
        )
    assert ok.passed
    assert ok.score >= 75.0


def test_visual_qa_flags_dark_frame_and_template_leak(tmp_path: Path) -> None:
    dark_png = tmp_path / "dark.png"
    Image.new("RGB", (540, 960), (4, 4, 4)).save(dark_png)
    dark_v = verify_scene_visual(
        {
            "order_no": 1,
            "visual_path": str(dark_png),
            "on_screen_headline": "hook_title_card leak",
            "on_screen_subtext": "",
            "narration_text": "test scene",
        },
        use_vision=False,
    )
    assert not dark_v.passed
    assert any("token leak" in i.lower() for i in dark_v.issues)
    assert any("dark" in i.lower() for i in dark_v.issues)

    bright_png = tmp_path / "bright.png"
    arr = np.zeros((960, 540, 3), dtype=np.uint8)
    arr[:480, :, :] = (40, 120, 200)
    arr[480:, :, :] = (220, 230, 240)
    Image.fromarray(arr).save(bright_png)
    ok_v = verify_scene_visual(
        {
            "order_no": 2,
            "visual_path": str(bright_png),
            "on_screen_headline": "VoiceStudio",
            "on_screen_subtext": "Open source AI",
            "narration_text": "Free local voice cloning",
        },
        use_vision=False,
    )
    assert ok_v.passed
    assert ok_v.score >= 90.0


def test_scene_verifier_injects_missing_brand_icon_and_strips_leak() -> None:
    scenes = [
        {
            "order_no": 1,
            "narration_text": "ChatGPT আর Python দিয়ে সহজে অটোমেশন তৈরি করুন।",
            "on_screen_headline": "ChatGPT অটোমেশন",
            "on_screen_subtext": "Python script",
            "visual_prompt": "developer coding desk",
        }
    ]
    stages = [
        {
            "stage_mode": "hook_question",
            "hero_emoji": "🚀",
            "visual_query": "coding laptop desk",
            "brand_icons": [],
            "headline": "hook_title_card ChatGPT",
            "subtext": "Python tips",
        }
    ]
    fixed, verdict = verify_and_repair_scene_directions(scenes, stages, script_id=None)
    assert verdict.repaired
    slugs = [b["slug"] for b in fixed[0]["brand_icons"]]
    assert "openai" in slugs or "python" in slugs
    assert "hook_title_card" not in fixed[0]["headline"]


def test_research_verifier_and_publish_verifier(tmp_path: Path) -> None:
    thin = verify_topic_facts({"id": 1, "title": "Hi", "raw_text": "short", "url": "custom://1"})
    assert not thin.passed

    rich = verify_topic_facts(
        {
            "id": 2,
            "title": "VoiceStudio Open Source TTS Hits 646 Languages",
            "raw_text": (
                "VoiceStudio released v2.4 on GitHub with support for 646 languages, "
                "local Python inference on Windows and macOS, and 0 USD license fees "
                "compared to ElevenLabs paid tiers."
            ),
            "url": "https://github.com/debpalash/VoiceStudio",
        }
    )
    assert rich.passed
    assert rich.score >= 85.0

    cleaned, pub_v = verify_and_clean_publish_payload(
        title="VoiceStudio Free AI Voice Tool",
        caption="Test caption #AI #Tech #OpenSource",
        first_comment="Check tool: https://news.google.com/rss/articles/abc and https://uniquestorebd.top/x",
        check_live_urls=False,
    )
    assert pub_v.repaired
    assert "news.google.com/rss" not in cleaned
    assert "uniquestorebd.top" not in cleaned

    # Mix caption dotted-circle detection
    cap_file = tmp_path / "cap.ass"
    cap_file.write_text("Dialogue: ElevenLabs-◌েই থাকবেন?", encoding="utf-8")
    mix_v = verify_mix_and_captions(tmp_path / "missing.mp4", cap_file)
    assert not mix_v.passed


def test_agent_reports_summary_aggregation() -> None:
    record_agent_verdict(
        AgentVerdict(stage="voice", agent_name="Voice QA Agent", score=92.0, passed=True),
        script_id=999991,
        scene_order=1,
    )
    record_agent_verdict(
        AgentVerdict(stage="visual_stock", agent_name="Visual & Stock VQA Agent", score=88.0, passed=True),
        script_id=999991,
        scene_order=1,
    )
    summary = summarize_agent_reports(script_id=999991)
    assert summary["stages_reported"] >= 2
    assert summary["stages_passed"] >= 2
    assert summary["all_passed"] is True
    assert summary["overall_score"] >= 85.0


def test_audit_script_facts_catches_unverified_numbers() -> None:
    from agent.script_doctor import audit_script_facts
    from core.models import GeneratedScript, SceneDraft

    fake_script = GeneratedScript(
        title="VoiceStudio Review #Shorts",
        language="bn",
        hook="VoiceStudio supports 646 languages for free.",
        seo_description="VoiceStudio open source review #Shorts #AI #Voice",
        hashtags=["#Shorts", "#AI", "#Voice"],
        scenes=[
            SceneDraft(
                order_no=1,
                duration_sec=5.0,
                narration_text="VoiceStudio supports 646 languages on local PC.",
                on_screen_headline="646 Languages",
                on_screen_subtext="Free open source",
                template_type="hook_title_card",
                visual_prompt="studio microphone",
            ),
            SceneDraft(
                order_no=2,
                duration_sec=5.0,
                narration_text="It supposedly costs 9999 dollars per month.",
                on_screen_headline="Price check",
                on_screen_subtext="Fake spec",
                template_type="cta_outro_card",
                visual_prompt="dollar bill neon",
            ),
        ],
    )
    res = audit_script_facts(
        fake_script,
        source_text="VoiceStudio supports 646 languages locally for 0 USD on GitHub.",
    )
    assert not res["passed"]
    assert "9999" in res["unverified_numbers"]
    assert "646" not in res["unverified_numbers"]


def test_visual_auto_repair_replaces_dark_clip(tmp_path: Path) -> None:
    from agent.visual_qa_agent import repair_failing_scene_visual

    dark_png = tmp_path / "dark_orig.png"
    bright_png = tmp_path / "bright_fix.png"
    Image.new("RGB", (540, 960), (2, 2, 2)).save(dark_png)
    arr = np.zeros((960, 540, 3), dtype=np.uint8)
    arr[:480, :, :] = (30, 140, 220)
    arr[480:, :, :] = (230, 235, 245)
    Image.fromarray(arr).save(bright_png)

    with (
        patch("engine.stock.fetch_scene_broll_pack", return_value=[{"path": str(bright_png), "asset_type": "image"}]),
        patch("agent.visual_qa_agent.sqlite_store.execute"),
    ):
        repaired = repair_failing_scene_visual(
            1,
            {"id": 1, "order_no": 7, "visual_prompt": "windows mac", "visual_path": str(dark_png)},
        )
    assert repaired is not None
    assert repaired["visual_path"] == str(bright_png)


def test_explainer_media_window_transparent_in_hud_mode() -> None:
    tpl = Path("engine/templates/explainer_stage.html").read_text(encoding="utf-8")
    assert "background: {% if transparent_hud %}rgba(8, 13, 24, 0.14){% else %}#070B12{% endif %};" in tpl
    assert "media-viewfinder-ring" in tpl


def test_ranker_deprioritizes_phone_reviews_but_keeps_ai_security() -> None:
    from agent.ranker import _heuristic_score, _is_phone_review

    assert _is_phone_review("iPhone Duo 2 camera wobble design rumor", "New camera bump test", "9to5mac")
    assert _is_phone_review("This $99 phone has no app store", "budget phone review", "theverge")
    assert not _is_phone_review("Cognition brings AI coding agent Devin to iPhone", "AI coding agent update", "techcrunch")
    assert not _is_phone_review("Critical iPhone zero-day vulnerability patched", "security update", "theverge")

    phone_v, _, _ = _heuristic_score(
        {"title": "iPhone Duo 2 camera wobble test", "raw_text": "camera bump design", "source": "gsmarena"},
        set(),
    )
    ai_v, _, _ = _heuristic_score(
        {"title": "OpenAI releases GPT-6.2 Cyber security AI agent", "raw_text": "open-source vulnerability scanner", "source": "techcrunch"},
        set(),
    )
    assert phone_v <= 30.0
    assert ai_v >= 70.0


