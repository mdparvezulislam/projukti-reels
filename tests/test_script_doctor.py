"""Unit tests for the 3-stage Script Doctor (cliché detection, FactSheet & rewrite loop)."""

from __future__ import annotations

from agent import script_doctor
from core.models import GeneratedScript, SceneDraft


def _sample_script(narrs: list[str], lang: str = "bn") -> GeneratedScript:
    scenes = [
        SceneDraft(
            order_no=i + 1,
            duration_sec=6.0,
            narration_text=txt,
            on_screen_headline=f"পয়েন্ট {i + 1}",
            on_screen_subtext="মূল তথ্য, বাস্তব উদাহরণ",
            template_type="hook_title_card" if i == 0 else ("cta_outro_card" if i == len(narrs) - 1 else "news_headline_card"),
            visual_prompt="dark laptop desk technology",
        )
        for i, txt in enumerate(narrs)
    ]
    return GeneratedScript(
        title="VoiceStudio ওপেন সোর্স এআই ভয়েস টুল",
        language=lang,  # type: ignore[arg-type]
        hook=narrs[0][:80],
        seo_description="VoiceStudio local open-source AI voice cloning breakdown #Shorts #AI",
        hashtags=["#ProjuktiReels", "#AI", "#TechBangla"],
        scenes=scenes,
    )


def test_find_ai_cliches_catches_bangla_and_english_slop():
    weak = _sample_script(
        [
            "আজকের এই ভিডিওতে দেখুন VoiceStudio — এটি দারুণ একটি আশীর্বাদ!",
            "কিন্তু এর পেছনের মূল রহস্য কী? সবই এক ছাদের নিচে।",
            "সংক্ষেপে বলতে গেলে ডিসেন্ট জিপিইউ দরকার।",
        ]
    )
    hits = script_doctor.find_ai_cliches(weak)
    assert "আজকের এই ভিডিওতে" in hits
    assert "দারুণ একটি আশীর্বাদ" in hits
    assert "এক ছাদের নিচে" in hits
    assert "সংক্ষেপে বলতে গেলে" in hits
    assert "ডিসেন্ট জিপিইউ" in hits

    clean_en = _sample_script(
        [
            "ElevenLabs charges monthly, so developers built a local voice tool.",
            "It is a total game-changer that lets us delve deeper.",
            "Would you run it locally?",
        ],
        lang="en",
    )
    en_hits = script_doctor.find_ai_cliches(clean_en)
    assert "game-changer" in en_hits
    assert "delve" in en_hits


def test_critique_and_upgrade_rewrites_weak_draft(monkeypatch):
    weak = _sample_script(
        [
            "আজকের এই ভিডিওতে থাকছে একটি নতুন এআই টুল!",
            "বাস্তবে এর ফিচারগুলো দেখলে অবাক হবেন!",
            "সংক্ষেপে বলতে গেলে এটি দারুণ একটি আশীর্বাদ।",
            "আপনার মতামত কী? কমেন্টে জানান।",
        ]
    )
    strong = _sample_script(
        [
            "ElevenLabs-এ প্রতি মাসে টাকা না দিয়ে নিজের ল্যাপটপেই ভয়েস ক্লোন করা যায়।",
            "কিন্তু লোকাল টুলের সমস্যা একটাই — সেটআপ কঠিন, তাই VoiceStudio সব এক অ্যাপে দিয়েছে।",
            "ফলে ৬৪৬টা ভাষায় ডাবিং ও ভয়েস ক্লোন অফলাইনেই চলে, তবে ভালো স্পিডের জন্য ৮ জিবি VRAM লাগে।",
            "মাসিক সাবস্ক্রিপশন বাঁচাবেন, নাকি ক্লাউডের স্পিডই রাখবেন — কমেন্টে বলুন!",
        ]
    )
    calls = {"score": 0, "rewrite": 0}

    def fake_structured(prompt, schema_cls, model=None):
        if schema_cls is script_doctor.ScriptScorecard:
            calls["score"] += 1
            if calls["score"] == 1:
                return script_doctor.ScriptScorecard(
                    hook_power=5,
                    fact_depth=4,
                    but_therefore_flow=5,
                    human_spoken_flow=4,
                    payoff_and_cta=5,
                    weak_lines=["Vague hype across S01-S03"],
                    editor_notes="Use BUT/THEREFORE and exact specs.",
                )
            return script_doctor.ScriptScorecard(
                hook_power=9,
                fact_depth=9,
                but_therefore_flow=9,
                human_spoken_flow=9,
                payoff_and_cta=9,
                weak_lines=[],
                editor_notes="Tight, natural, concrete.",
            )
        calls["rewrite"] += 1
        return strong

    monkeypatch.setattr(script_doctor.ai_router, "has_gemini", lambda: True)
    monkeypatch.setattr(script_doctor.ai_router, "gemini_structured", fake_structured)

    upgraded, audit = script_doctor.critique_and_upgrade_script(
        weak,
        fact_sheet=None,
        source_text="VoiceStudio open-source local voice cloning 646 languages 8GB VRAM",
        genre="tech",
        visual_style="explainer_clone",
    )
    assert calls["rewrite"] == 1
    assert audit["rewritten"] is True
    assert audit["before_score"] == 23
    assert audit["after_score"] == 45
    assert "৬৪৬" in upgraded.scenes[2].narration_text
