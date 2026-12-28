"""Script & multi-scene storyboard generator (Scraped Topics + Custom Stories/Videos)."""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Literal

from agent.scraper import enrich_topic_with_article
from core.ai_router import ai_router, get_runtime_setting
from core.categories import normalize_category_key
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.model_registry import get_model
from core.models import (
    AudioMixMode,
    FramingMode,
    GeneratedScript,
    HookFramework,
    RemixMode,
    SceneDraft,
)
from core.runtime import get_runtime_int
from core.shop import (
    get_default_cta_keyword,
    get_default_hashtags,
    get_shop_name,
    get_shop_url,
    get_studio_name,
    parse_hashtags,
)
from engine.clipper import extract_reframed_clip, probe_video_info


def smart_truncate(text: str, max_len: int) -> str:
    """Truncate text cleanly at a word boundary without cutting words in half."""
    clean = " ".join(text.split()).strip()
    if len(clean) <= max_len:
        return clean
    sliced = clean[: max_len - 1]
    if " " in sliced:
        sliced = sliced.rsplit(" ", 1)[0]
    return f"{sliced.rstrip(' ,.-')}…"


def _fallback_story_script(
    title: str, details: str, language: Literal["bn", "en"], scene_count: int = 6
) -> GeneratedScript:
    """Custom story fallback when Gemini API key is unavailable or offline."""
    parts = [p.strip() for p in details.replace("।", ".").split(".") if p.strip()]
    target_n = max(4, min(8, int(scene_count)))
    while len(parts) < target_n:
        parts.append(parts[-1] if parts else title)

    if language == "bn":
        headlines = [
            "গল্পের শুরু",
            "ঘটনার মোড়",
            "চতুর কৌশল",
            "নাটকীয় রহস্য",
            "নাটকীয় মুহূর্ত",
            "টার্নিং পয়েন্ট",
            "গল্পের শিক্ষা",
            "পরবর্তী গল্প",
        ]
        templates = [
            "hook_title_card",
            "news_headline_card",
            "code_diff_card",
            "comparison_split_card",
            "metric_counter_card",
            "news_headline_card",
            "comparison_split_card",
            "cta_outro_card",
        ]
        motions = [
            "zoom_in_fast",
            "zoom_in_slow",
            "pan_up",
            "slide_left",
            "pulse_glow",
            "zoom_in_slow",
            "pan_up",
            "static_clean",
        ]
        scenes = []
        for idx in range(target_n):
            chunk = smart_truncate(parts[idx], 130)
            is_last = idx == target_n - 1
            nar = (
                f"শুনুন দারুণ এক গল্প, {title}। {chunk}"
                if idx == 0
                else (
                    "এই গল্পের শিক্ষণীয় দিক হলো, বুদ্ধি আর সাহস থাকলে যেকোনো কঠিন পরিস্থিতি জয় করা যায়। এমন আরও গল্প পেতে চ্যানেলটি ফলো করে রাখুন!"
                    if is_last
                    else chunk
                )
            )
            scenes.append(
                SceneDraft(
                    order_no=idx + 1,
                    duration_sec=4.6,
                    narration_text=nar,
                    on_screen_headline=headlines[idx],
                    on_screen_subtext=smart_truncate(title if idx == 0 else chunk, 120),
                    template_type="cta_outro_card" if is_last else templates[idx],  # type: ignore[arg-type]
                    visual_prompt=f"cinematic warm storybook illustration scene {idx + 1}, {title}",
                    use_broll=idx in {1, 3, 5},
                    motion="static_clean" if is_last else motions[idx],  # type: ignore[arg-type]
                )
            )
        return GeneratedScript(
            title=f"{smart_truncate(title, 78)} #Shorts",
            language="bn",
            hook=f"শুনুন অসাধারণ এক গল্প — {smart_truncate(title, 55)}!",
            seo_description=f"{title}\n\n{smart_truncate(details, 300)}\n\n#Shorts #BanglaStory #Storytelling",
            hashtags=["#Shorts", "#BanglaStory", "#Storytelling", "#ProjuktiReels"],
            scenes=scenes,
        )

    headlines_en = [
        "Once Upon A Time",
        "The Unexpected Turn",
        "Clever Plan",
        "Hidden Twist",
        "Turning Point",
        "Big Reveal",
        "The Moral",
        "More Stories",
    ]
    templates_en = [
        "hook_title_card",
        "news_headline_card",
        "code_diff_card",
        "comparison_split_card",
        "metric_counter_card",
        "news_headline_card",
        "comparison_split_card",
        "cta_outro_card",
    ]
    motions_en = [
        "zoom_in_fast",
        "zoom_in_slow",
        "pan_up",
        "slide_left",
        "pulse_glow",
        "zoom_in_slow",
        "pan_up",
        "static_clean",
    ]
    scenes = []
    for idx in range(target_n):
        chunk = smart_truncate(parts[idx], 130)
        is_last = idx == target_n - 1
        nar = (
            f"Here is an unforgettable story: {title}. {chunk}"
            if idx == 0
            else (
                "And that is the heart of the story. Follow and subscribe for more inspiring short stories every day!"
                if is_last
                else chunk
            )
        )
        scenes.append(
            SceneDraft(
                order_no=idx + 1,
                duration_sec=4.5,
                narration_text=nar,
                on_screen_headline=headlines_en[idx],
                on_screen_subtext=smart_truncate(title if idx == 0 else chunk, 120),
                template_type="cta_outro_card" if is_last else templates_en[idx],  # type: ignore[arg-type]
                visual_prompt=f"cinematic warm storybook illustration scene {idx + 1}, {title}",
                use_broll=idx in {1, 3, 5},
                motion="static_clean" if is_last else motions_en[idx],  # type: ignore[arg-type]
            )
        )
    return GeneratedScript(
        title=f"{smart_truncate(title, 78)} #Shorts",
        language="en",
        hook=f"Wait until you hear how {smart_truncate(title, 52)} ends!",
        seo_description=f"{title}\n\n#Shorts #ShortStory #Storytelling",
        hashtags=["#Shorts", "#ShortStory", "#Storytelling"],
        scenes=scenes,
    )


def _select_story_arc(title: str, raw_text: str, genre: str) -> tuple[str, str]:
    """Select a topic-specific narrative story spine instead of one static template."""
    low = f"{title} {raw_text[:1200]}".lower()
    if genre == "story":
        return (
            "human_story_guide",
            "Story Arc (Vivid Narrative Flow): Scene 1 sets the intriguing human conflict immediately -> "
            "Scene 2 introduces the core character situation -> Scene 3 builds real tension from Scene 2 -> "
            "Scene 4 delivers the turning point / surprise discovery -> Scene 5 resolves the consequence clearly -> "
            "Final scene shares the practical lesson + one thoughtful question for comments.",
        )
    if any(k in low for k in ("ভুয়া বিজ্ঞপ্তি", "ভুয়া বিজ্ঞপ্তি", "ভুয়া নোটিশ", "ভুয়া নোটিশ", "মিথ্যা বিজ্ঞপ্তি", "গুজব", "fake notice", "fake news", "fact check", "rumor", "hoax")):
        return (
            "fact_check_debunk",
            "Story Arc (Viral Claim -> Fact Check -> Proof -> Who Gets Hurt -> How to Verify -> Verdict): "
            "Scene 1 opens with the exact viral claim/notice spreading on social media (visual: glowing fake notice/smartphone warning) -> "
            "Scene 2 states the exact claimed date, number, or promise (visual: calendar/date slab) -> "
            "Scene 3 reveals the official denial/fact-check source (visual: official government seal stamp / verified document) -> "
            "Scene 4 contrasts Fake Claim vs Real Truth side-by-side (visual: balance scale comparing fake paper vs verified stamp) -> "
            "Scene 5 explains who gets harmed or misled if they share it -> "
            "Scene 6 gives a 2-step quick verification checklist -> Final scene asks viewers how to stop rumors in comments.",
        )
    if any(k in low for k in ("sleep", "dopamine", "habit", "routine", "focus", "discipline", "deep work", "burnout", "productivity", "ঘুম", "ডোপামিন", "অভ্যাস", "রুটিন", "ফোকাস", "মনোযোগ", "ডিসিপ্লিন", "পড়াশোনা")):
        return (
            "protocol_habit_blueprint",
            "Story Arc (Silent Mistake -> Brain Science -> Protocol Rule -> Exact Routine Metric -> Daily Result -> Challenge): "
            "Scene 1 exposes the common daily habit quietly draining focus or energy (visual: glowing brain/clock warning) -> "
            "Scene 2 cites the exact research finding or time/percentage number (visual: stat slab + ascending bars) -> "
            "Scene 3 breaks down the concrete 3-step protocol cleanly (visual: 3-node story flow pipeline) -> "
            "Scene 4 contrasts Old Habit vs New Protocol side-by-side (visual: balance scale comparison) -> "
            "Scene 5 shares the real obstacle and how to survive Day 3-7 -> "
            "Scene 6 gives one actionable thing to try tonight -> Final scene invites viewers to commit in comments.",
        )
    if any(k in low for k in ("border", "map", "strait", "canal", "island", "geopolitic", "country", "continent", "ranked", "what if", "মানচিত্র", "সীমান্ত", "ভৌগোলিক", "র‍্যাংক", "দেশ", "সমুদ্র")):
        return (
            "geo_data_story",
            "Story Arc (Shocking Map Fact -> Scale Contrast -> Why It Matters -> Winners vs Losers -> Future Shift -> Debate): "
            "Scene 1 opens with the surprising geographic/ranking fact or number (visual: glowing 3D globe or ranking bars) -> "
            "Scene 2 zooms into the exact region, border, or top-3 comparison (visual: split scale / data card) -> "
            "Scene 3 explains the hidden reason behind this pattern (cause -> effect 3D flow) -> "
            "Scene 4 shows real numbers (distance, money, population, lives affected) -> "
            "Scene 5 explores what happens next if trends continue -> "
            "Final scene asks viewers which country/outcome surprises them most in comments.",
        )
    if any(k in low for k in ("cricket", "football", "fifa", "icc", "bpl", "ipl", "goal", "wicket", "century", "record", "match", "ক্রিকেট", "ফুটবল", "গোল", "উইকেট", "সেঞ্চুরি", "রেকর্ড", "ম্যাচ", "টাইগার")):
        return (
            "sports_record_breakdown",
            "Story Arc (Jaw-Drop Moment -> Exact Record Number -> Turning Point -> Old Record vs New -> What Next -> Fan Verdict): "
            "Scene 1 opens immediately on the match-turning moment or historic record (visual: 3D trophy / stadium scoreboard) -> "
            "Scene 2 flashes the exact stat/runs/goals/overs with context (visual: ascending stat bars) -> "
            "Scene 3 contrasts the player/team against the previous legend or rival (visual: balance scale / split slab) -> "
            "Scene 4 reveals the tactical reason behind the comeback or collapse -> "
            "Scene 5 previews the next big fixture or consequence -> Final scene asks fans their bold prediction in comments.",
        )
    if any(k in low for k in ("esp32", "arduino", "raspberry", "rover", "robot", "sensor", "pcb", "circuit", "gpio", "python", "rust", "github", "open-source", "open source", "হার্ডওয়্যার", "সার্কিট", "কোডিং", "পাইথন", "রোবট")):
        return (
            "maker_build_showcase",
            "Story Arc (Cool Build Hook -> Real Problem Solved -> Parts/Stack -> How It Works -> Catch/Cost -> Builder Verdict): "
            "Scene 1 opens directly with what this DIY build/tool actually does in real life (visual: dual monitors / microchip / python terminal) -> "
            "Scene 2 explains the annoying problem or expensive commercial alternative it replaces (visual: balance scale / $0 counter) -> "
            "Scene 3 walks through the core hardware/code pipeline step-by-step (3-node 3D flow) -> "
            "Scene 4 highlights real specs, latency, cost, or GitHub traction -> "
            "Scene 5 notes honest build difficulty or caveats -> Final scene asks builders if they'd try it in comments.",
        )
    if any(k in low for k in ("nutrition", "diet", "vitamin", "protein", "diabetes", "cholesterol", "exercise", "study", "mediterranean", "heart", "পুষ্টি", "ভিটামিন", "প্রোটিন", "ডায়াবেটিস", "ব্যায়াম", "ব্যায়াম", "খাবার", "স্বাস্থ্য")):
        return (
            "health_science_fact",
            "Story Arc (Myth vs Science -> Study Number -> How It Works in Body -> Practical Swap -> Caution -> Takeaway): "
            "Scene 1 hooks with the everyday health habit or surprising study finding -> "
            "Scene 2 shares the exact verified percentage/sample size/timeframe (visual: stat slab) -> "
            "Scene 3 explains simply how it affects the body (cause -> effect flow) -> "
            "Scene 4 compares Bad Habit vs Better Choice side-by-side (visual: balance scale) -> "
            "Scene 5 states honest medical nuance (not a miracle cure, consult doctor if needed) -> "
            "Final scene asks viewers one simple habit question in comments.",
        )
    if any(k in low for k in ("suspend", "outage", "ban", "breach", "hack", "leak", "shutdown", "blocked", "warning", "lawsuit", "crash", "deleted", "panic")):
        return (
            "incident_drama",
            "Story Arc (Crisis -> Fallout -> Survival -> Lesson): Scene 1 opens directly on what suddenly broke/stopped and why it matters -> "
            "Scene 2 explains how the incident started (connecting cleanly to Scene 1) -> Scene 3 shows what systems/users got hit -> "
            "Scene 4 explains the smartest workaround or twist -> Scene 5 reveals how it ended / current status -> "
            "Scene 6 gives builders a clear real-world prevention checklist -> Final scene asks viewers a pointed debate question for comments.",
        )
    if any(k in low for k in ("smartphone", "iphone", "galaxy", "pixel", "honor", "xiaomi", "oneplus", "laptop", "macbook", "chip", "snapdragon", "camera", "battery", "mah", "oled", "earbuds", "watch", "review", "unboxing")):
        return (
            "flagship_hardware",
            "Story Arc (Product Mystery -> Experience -> Proof -> Catch -> Buyer Verdict): Scene 1 opens with the headline surprise or controversy about this device -> "
            "Scene 2 explains how design & everyday feel deliver on (or contradict) that claim -> Scene 3 breaks down processor, display & battery numbers cleanly in flow -> "
            "Scene 4 covers camera, daily features & real-world feel -> Scene 5 reveals honest caveats, downsides or pricing catch -> "
            "Scene 6 compares who actually benefits vs who should skip -> Final scene gives a clear verdict + asks viewers which option they'd pick in comments.",
        )
    if any(k in low for k in ("superconduct", "physics", "quantum", "discovery", "scientist", "researcher", "temperature", "solar", "cancer", "molecule", "fusion", "space", "nasa", "medical", "biology")):
        return (
            "science_breakthrough",
            "Story Arc (Impossible Claim -> Why Old Limits Failed -> Breakthrough Mechanism -> Real Impact -> Catch): Scene 1 states what scientists just achieved that sounded impossible -> "
            "Scene 2 explains why previous methods always failed -> Scene 3 explains clearly in plain language how this new breakthrough actually works -> "
            "Scene 4 highlights the verified test metric / threshold and why it matters -> Scene 5 calmly explains remaining manufacturing or scaling hurdles -> "
            "Scene 6 connects to real everyday future impact (energy, EVs, medical, tech) -> Final scene asks viewers a debate question about when this reaches normal life.",
        )
    return (
        "ai_dev_release",
        "Story Arc (Shift -> Old Friction -> How It Works -> Real Numbers -> Catch -> Verdict): Scene 1 opens on the specific change this launch brings today -> "
        "Scene 2 explains the exact real-world friction people struggled with before -> Scene 3 walks through how the new tool/system actually works step-by-step -> "
        "Scene 4 shares concrete speed/price/accuracy details -> Scene 5 compares practical pros against real limitations or privacy concerns -> "
        "Scene 6 shows who gets the biggest gain right now -> Final scene invites viewers' honest verdict in comments + follow.",
    )


def _fallback_script(topic: dict[str, Any], language: Literal["bn", "en"]) -> GeneratedScript:
    """Topic-specific 7-scene (~50-65s) coherent fallback breakdown when AI providers are unavailable."""
    raw_title = re.sub(r"#\S+", "", str(topic.get("title") or "")).strip()
    raw_title = re.sub(r"\s*[-|—–]\s*[A-Za-z0-9.\s]{2,32}$", "", raw_title).strip()
    title_clean = smart_truncate(raw_title, 76) or ("Tech Breakdown" if language == "en" else "নতুন টেক আপডেট")
    raw_txt = re.sub(r"\s+", " ", str(topic.get("raw_text") or "")).strip()
    angle_clean = smart_truncate(str(topic.get("recommended_angle") or raw_txt), 140) or title_clean
    raw_sentences = [
        smart_truncate(s.strip(), 135)
        for s in re.split(r"[।.!?;\n]+", raw_txt)
        if len(s.strip()) >= 14
    ]
    fact_a = raw_sentences[0] if len(raw_sentences) > 0 else angle_clean
    fact_b = raw_sentences[1] if len(raw_sentences) > 1 else f"{title_clean} বিস্তারিত"
    fact_c = raw_sentences[2] if len(raw_sentences) > 2 else "পারফরম্যান্স, খরচ ও বাস্তব ব্যবহার"
    fact_d = raw_sentences[3] if len(raw_sentences) > 3 else "সুবিধা ও সীমাবদ্ধতা"
    topic_terms = re.findall(r"[A-Za-z][A-Za-z0-9._+-]{2,}", f"{raw_title} {raw_txt}")
    subj_visual = " ".join(topic_terms[:4]) or "modern smartphone hardware studio"
    arc_key, _ = _select_story_arc(raw_title, raw_txt, "tech")
    is_code_arc = arc_key == "ai_dev_release"
    studio = get_studio_name()

    if language == "bn":
        short_subj = smart_truncate(raw_title, 44)
        spoken_words = re.sub(r"[….]+\s*$", "", short_subj).strip().split()
        spoken_subj = " ".join(spoken_words) if spoken_words else title_clean
        return GeneratedScript(
            title=f"{smart_truncate(raw_title, 64)} #Shorts",
            language="bn",
            hook=f"{spoken_subj} — পুরো ঘটনা আর আসল প্রভাব কী দাঁড়াচ্ছে?",
            seo_description=f"{raw_title}\n\n#Shorts #TechBangla #AI #Gadgets #ProjuktiReels",
            hashtags=["#Shorts", "#TechBangla", "#AI", "#Gadgets", "#ProjuktiReels"],
            scenes=[
                SceneDraft(
                    order_no=1,
                    duration_sec=6.0,
                    narration_text=f"{spoken_subj} নিয়ে এখন টেক দুনিয়ায় সবচেয়ে বেশি আলোচনা হচ্ছে, আর এর পেছনের আসল কারণটা বেশ চমকপ্রদ।",
                    on_screen_headline=short_subj,
                    on_screen_subtext=fact_a,
                    template_type="hook_title_card",
                    visual_prompt=f"{subj_visual} sleek close up studio photography dark moody lighting",
                    use_broll=True,
                    motion="zoom_in_fast",
                    emotion="excited",
                ),
                SceneDraft(
                    order_no=2,
                    duration_sec=7.2,
                    narration_text="মূল ব্যাপার হলো, এতদিন ব্যবহারকারীরা যে সমস্যার মুখে পড়তেন, নতুন এই আপডেট সরাসরি সেই জায়গাতেই বড় পরিবর্তন এনেছে।",
                    on_screen_headline="আসল পরিবর্তন কী হলো?",
                    on_screen_subtext=fact_a,
                    template_type="news_headline_card",
                    visual_prompt=f"{subj_visual} editorial photo lifestyle hands desk",
                    use_broll=True,
                    motion="zoom_in_slow",
                    emotion="warm",
                ),
                SceneDraft(
                    order_no=3,
                    duration_sec=7.4,
                    narration_text="সেই ধারাবাহিকতায় ভেতরের মূল প্রযুক্তি আর কার্যপদ্ধতি এমনভাবে সাজানো হয়েছে, যাতে দৈনন্দিন কাজে বাড়তি গতি ও স্থায়িত্ব পাওয়া যায়।",
                    on_screen_headline="কিভাবে কাজ করে?",
                    on_screen_subtext=fact_b,
                    template_type="code_diff_card" if is_code_arc else "news_headline_card",
                    visual_prompt=f"{subj_visual} hardware architecture macro detail",
                    use_broll=not is_code_arc,
                    motion="pan_up",
                    emotion="neutral",
                ),
                SceneDraft(
                    order_no=4,
                    duration_sec=7.2,
                    narration_text="এবার বাস্তব পরিসংখ্যান ও পারফরম্যান্স দেখলে বোঝা যায়, আগের তুলনায় ইফিসিয়েন্সি আর রেসপন্স দুটোই পরিষ্কারভাবে বেড়েছে।",
                    on_screen_headline="গুরুত্বপূর্ণ তথ্য ও সংখ্যা",
                    on_screen_subtext=fact_c,
                    template_type="metric_counter_card",
                    visual_prompt="modern hardware microchip processor macro dark light",
                    use_broll=True,
                    motion="pulse_glow",
                    emotion="excited",
                ),
                SceneDraft(
                    order_no=5,
                    duration_sec=7.4,
                    narration_text="তবে সব সুবিধার পাশাপাশি কিছু বাস্তব সীমাবদ্ধতা ও খরচ-সংক্রান্ত দিকও আছে, যেগুলো সিদ্ধান্ত নেওয়ার আগে জানা জরুরি।",
                    on_screen_headline="সুবিধা বনাম সীমাবদ্ধতা",
                    on_screen_subtext=fact_d,
                    template_type="comparison_split_card",
                    visual_prompt=f"{subj_visual} studio comparison clean aesthetic",
                    use_broll=True,
                    motion="slide_left",
                    emotion="suspense",
                ),
                SceneDraft(
                    order_no=6,
                    duration_sec=6.8,
                    narration_text="সব মিলিয়ে যারা নিয়মিত নতুন টেক ও গ্যাজেট ব্যবহার করেন, তাদের জন্য এই আপডেটটি সামনে দারুণ কাজের হতে পারে।",
                    on_screen_headline="কারা সবচেয়ে বেশি উপকৃত?",
                    on_screen_subtext=angle_clean,
                    template_type="news_headline_card",
                    visual_prompt="person working modern creative workspace laptop dark",
                    use_broll=True,
                    motion="zoom_in_slow",
                    emotion="warm",
                ),
                SceneDraft(
                    order_no=7,
                    duration_sec=6.2,
                    narration_text="তো আপনার কী মনে হয়, বাস্তবে এই পরিবর্তন কতটা কাজে আসবে? কমেন্টে আপনার মতামত জানান আর এমন বিশ্লেষণ পেতে ফলো করুন!",
                    on_screen_headline="আপনার মতামত কী?",
                    on_screen_subtext=f"কমেন্টে জানান ও ফলো করুন • {studio}",
                    template_type="cta_outro_card",
                    visual_prompt="minimalist dark tech desk studio outro microphone",
                    use_broll=True,
                    motion="static_clean",
                    emotion="warm",
                ),
            ],
        )

    return GeneratedScript(
        title=f"{smart_truncate(topic['title'], 78)} #Shorts",
        language="en",
        hook=f"Stop scrolling — {smart_truncate(topic['title'], 56)} just changed how creators ship.",
        seo_description=f"{topic['title']}\n\n#Shorts #TechNews #AI #Developer",
        hashtags=["#Shorts", "#TechNews", "#AI", "#Developer"],
        scenes=[
            SceneDraft(
                order_no=1,
                duration_sec=4.2,
                narration_text=f"Still doing this manually? {smart_truncate(topic['title'], 58)} just flipped the workflow.",
                on_screen_headline="MAJOR TECH SHIFT",
                on_screen_subtext=title_clean,
                template_type="hook_title_card",
                visual_prompt="cinematic dark tech studio glowing screen",
                use_broll=False,
                motion="zoom_in_fast",
            ),
            SceneDraft(
                order_no=2,
                duration_sec=5.2,
                narration_text="Instead of juggling slow manual edits, the whole pipeline runs locally with zero friction.",
                on_screen_headline="WHAT CHANGED",
                on_screen_subtext=angle_clean,
                template_type="news_headline_card",
                visual_prompt="software developer typing laptop dark studio",
                use_broll=True,
                motion="zoom_in_slow",
            ),
            SceneDraft(
                order_no=3,
                duration_sec=4.8,
                narration_text="With just a structured JSON storyboard, every audio clip and visual card stays tightly synced.",
                on_screen_headline="CLEAN PIPELINE",
                on_screen_subtext="pipeline.run(\n  voice='human_studio',\n  codec='h264_videotoolbox'\n)",
                template_type="code_diff_card",
                visual_prompt="terminal code display dark aesthetic",
                use_broll=False,
                motion="pan_up",
            ),
            SceneDraft(
                order_no=4,
                duration_sec=5.0,
                narration_text="Real benchmarks show over two times faster exports while keeping memory usage lean.",
                on_screen_headline="REAL BENCHMARKS",
                on_screen_subtext="2.4x Faster • Native Hardware Acceleration",
                template_type="metric_counter_card",
                visual_prompt="server hardware fiber optic lights dark",
                use_broll=False,
                motion="pulse_glow",
            ),
            SceneDraft(
                order_no=5,
                duration_sec=4.8,
                narration_text="What used to take hours of timeline tweaking now finishes automatically in under a minute.",
                on_screen_headline="BEFORE VS AFTER",
                on_screen_subtext="Automated rendering, crisp captions, 100% copyright safe",
                template_type="comparison_split_card",
                visual_prompt="creator desk setup glowing monitor cinematic",
                use_broll=True,
                motion="slide_left",
            ),
            SceneDraft(
                order_no=6,
                duration_sec=4.0,
                narration_text="Would you switch to this workflow? Drop a comment and follow for daily tech breakdowns!",
                on_screen_headline="STAY AHEAD",
                on_screen_subtext=f"Subscribe • {studio}",
                template_type="cta_outro_card",
                visual_prompt="clean dark tech studio outro",
                use_broll=False,
                motion="static_clean",
            ),
        ],
    )


def _infer_genre(title: str, raw_text: str, requested: str) -> Literal["tech", "story", "news", "tutorial"]:
    """Auto-detect story genre when a story/moral topic is triggered under default tech mode."""
    if requested in {"story", "news", "tutorial"}:
        return requested  # type: ignore[return-value]
    hay = f"{title} {raw_text[:500]}".lower()
    story_markers = ("গল্প", "শিয়াল", "রাইসা", "moral", "story", "fox", "storybook", "fable", "fairy")
    if any(m in hay for m in story_markers):
        return "story"
    return "tech"


def _enforce_safety_constraints(
    script: GeneratedScript,
    has_product: bool = False,
    allow_code_template: bool = True,
) -> GeneratedScript:
    """Enforce coherent B-roll, non-ecommerce CTA hygiene, crisp Bangla pacing, and MAX_REEL_SECONDS."""
    max_broll = max(2, int(len(script.scenes) * 0.45))
    broll_count = 0
    total_dur = 0.0
    seen_heads: set[str] = set()
    alt_templates = ["news_headline_card", "comparison_split_card", "metric_counter_card"]
    if allow_code_template:
        alt_templates.append("code_diff_card")
    prev_tpl = ""

    for idx, scene in enumerate(script.scenes, start=1):
        scene.order_no = idx
        # Prevent sluggish stretched TTS vowels from repetitive '...' ellipses
        scene.narration_text = re.sub(r"\.{2,}", ",", scene.narration_text)
        scene.narration_text = re.sub(r"\s+", " ", scene.narration_text).strip()
        if script.language == "bn":
            # Strip robotic AI intro/filler clichés so every line sounds like natural daily Dhaka-Bangla
            for ai_cliche in (
                r"চলুন জেনে নেওয়া যাক[,।:]?\s*",
                r"তাই আর দেরি না করে[,।:]?\s*",
                r"আজকের এই ভিডিওতে আমরা (?:জানব|জানবো|দেখব|দেখবো)[,।:]?\s*",
                r"অবিশ্বাস্য হলেও সত্যি যে[,।:]?\s*",
            ):
                scene.narration_text = re.sub(ai_cliche, "", scene.narration_text).strip()
            scene.narration_text = re.sub(
                r"(?:প্রো?জুক্তি\s*রিভ?লস|টেকটিউব(?:\s*বাংলা)?|জিরো\s*স্টুডিও|Zero\s*Studio)",
                "প্রযুক্তি রিলস",
                scene.narration_text,
                flags=re.IGNORECASE,
            )
            scene.narration_text = re.sub(r"\bবারো\s*হাজ্জ্ব\b|\bবারো\s*হাজার্জ্ব\b", "120 হার্জ", scene.narration_text)
            scene.narration_text = re.sub(r"[\u0400-\u04FF\u0900-\u097F\u0A00-\u0D7F]+", "", scene.narration_text).strip()
            from agent.script_doctor import naturalize_bangla_script_text

            scene.narration_text = naturalize_bangla_script_text(scene.narration_text)
            scene.on_screen_headline = naturalize_bangla_script_text(scene.on_screen_headline)
            scene.on_screen_subtext = naturalize_bangla_script_text(scene.on_screen_subtext)
            scene.on_screen_headline = re.sub(r"[\u0400-\u04FF\u0900-\u097F\u0A00-\u0D7F]+", "", scene.on_screen_headline).strip()
            scene.on_screen_subtext = re.sub(r"[\u0400-\u04FF\u0900-\u097F\u0A00-\u0D7F]+", "", scene.on_screen_subtext).strip()

        if not has_product and scene.template_type in {
            "product_showcase_card",
            "viral_hook_banner",
            "viral_hook_pill",
        }:
            scene.template_type = "hook_title_card" if idx == 1 else "news_headline_card"  # type: ignore[assignment]

        if not allow_code_template and scene.template_type == "code_diff_card":
            scene.template_type = "news_headline_card" if idx % 2 == 0 else "comparison_split_card"  # type: ignore[assignment]

        if 1 < idx < len(script.scenes) and scene.template_type == prev_tpl:
            for alt in alt_templates:
                if alt != prev_tpl:
                    scene.template_type = alt  # type: ignore[assignment]
                    break
        prev_tpl = str(scene.template_type)

        if not has_product:
            for bad_cta in ("অর্ডার করতে", "এখনই অর্ডার", "order now", "ইনবক্স করুন", "দাম জানতে"):
                if bad_cta in scene.on_screen_headline.lower():
                    scene.on_screen_headline = (
                        "সাবস্ক্রাইব ও ফলো করুন!" if script.language == "bn" else "Follow & Subscribe!"
                    )
                if bad_cta in scene.on_screen_subtext.lower():
                    scene.on_screen_subtext = (
                        "ভিডিওটি কেমন লাগল কমেন্টে জানান!"
                        if script.language == "bn"
                        else "Comment your thoughts and follow for more!"
                    )
                if bad_cta in scene.narration_text.lower() and idx == len(script.scenes):
                    scene.narration_text = (
                        "ভিডিওটি ভালো লাগলে চ্যানেলটি ফলো করে রাখুন, আর আপনার মতামত কমেন্টে জানান!"
                        if script.language == "bn"
                        else "If you enjoyed this, hit follow and share your thoughts in the comments!"
                    )

        head = smart_truncate(scene.on_screen_headline, 72)
        if head.lower() in seen_heads and scene.on_screen_subtext:
            head = smart_truncate(scene.on_screen_subtext, 56)
        seen_heads.add(head.lower())
        scene.on_screen_headline = head

        if scene.template_type != "code_diff_card":
            scene.on_screen_subtext = smart_truncate(scene.on_screen_subtext, 200)
        if idx == 1:
            scene.use_broll = False
        elif scene.use_broll:
            broll_count += 1
            if broll_count > max_broll:
                scene.use_broll = False
        total_dur += scene.duration_sec

    max_reel_sec = (
        165
        if len(script.scenes) >= 10
        else max(15, get_runtime_int("MAX_REEL_SECONDS", settings.max_reel_seconds))
    )
    if total_dur > max_reel_sec:
        ratio = max_reel_sec / total_dur
        for scene in script.scenes:
            scene.duration_sec = round(max(2.5, scene.duration_sec * ratio), 2)

    if "#Shorts" not in script.seo_description:
        script.seo_description = f"{script.seo_description}\n\n#Shorts"
    return script


_INTERNAL_TEMPLATE_RE = re.compile(
    r"\b(?:hook_title_card|news_headline_card|code_diff_card|metric_counter_card|comparison_split_card|cta_outro_card|product_showcase_card|viral_hook_banner|viral_hook_pill)\b\s*,?\s*",
    re.IGNORECASE,
)
_KNOWN_PROMPT_COMMANDS = ("/human", "/truth", "/redteam", "/eli10", "/futureyou")


def _sanitize_scene_leaks(text: str, source_text: str) -> str:
    """Strip leaked internal template IDs & hallucinated slash commands absent from the source topic."""
    out = _INTERNAL_TEMPLATE_RE.sub("", str(text or ""))
    src_low = str(source_text or "").lower()
    for cmd in _KNOWN_PROMPT_COMMANDS:
        if cmd not in src_low:
            out = re.sub(rf"(?<!\w){re.escape(cmd)}\b\s*(?:ও|,|এবং|বা)?\s*", "", out, flags=re.IGNORECASE)
    out = re.sub(r"^[,;:\-\s•]+", "", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,")
    return out


def _persist_script(
    topic_id: int | None,
    script: GeneratedScript,
    genre: str,
    provider: str,
    product_id: int | None = None,
    source_ingest_id: int | None = None,
    hook_framework: str = "auto",
    source_mode: str = "ai_original",
    scene_extras: dict[int, dict[str, Any]] | None = None,
    burn_captions: int | None = None,
    visual_style: str | None = None,
) -> dict[str, Any]:
    now = utcnow_iso()
    extras = scene_extras or {}
    resolved_style = str(
        visual_style
        or get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style)
        or settings.default_visual_style
    )
    with sqlite_store.write_conn() as conn:
        t_row = conn.execute("SELECT title, raw_text FROM topics WHERE id = ?", (topic_id,)).fetchone()
        src_blob = f"{(t_row['title'] if t_row else '')} {(t_row['raw_text'] if t_row else '')}"
        cur = conn.execute(
            """
            INSERT INTO scripts (
                topic_id, title, language, genre, hook, seo_description,
                hashtags_json, body_json, scene_count, status,
                product_id, source_ingest_id, hook_framework, source_mode,
                burn_captions, visual_style, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                topic_id,
                script.title,
                script.language,
                genre,
                script.hook,
                script.seo_description,
                json.dumps(script.hashtags, ensure_ascii=False),
                script.model_dump_json(),
                len(script.scenes),
                product_id,
                source_ingest_id,
                hook_framework,
                source_mode,
                burn_captions,
                resolved_style,
                now,
                now,
            ),
        )
        script_id = int(cur.lastrowid or 0)
        for scene in script.scenes:
            ex = extras.get(scene.order_no, {})
            clean_narr = _sanitize_scene_leaks(scene.narration_text, src_blob) or scene.narration_text
            clean_head = _sanitize_scene_leaks(scene.on_screen_headline, src_blob) or scene.on_screen_headline
            clean_sub = _sanitize_scene_leaks(scene.on_screen_subtext, src_blob)
            cur_scene = conn.execute(
                """
                INSERT INTO scenes (
                    script_id, order_no, narration_text, on_screen_headline,
                    on_screen_subtext, visual_prompt, template_type, motion,
                    emotion, use_broll, duration_sec,
                    source_clip_path, source_start_sec, source_end_sec,
                    framing_mode, focus_x_pct, audio_mix_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    script_id,
                    scene.order_no,
                    clean_narr,
                    clean_head,
                    clean_sub,
                    scene.visual_prompt,
                    scene.template_type,
                    scene.motion,
                    scene.emotion,
                    1 if scene.use_broll else 0,
                    scene.duration_sec,
                    str(ex.get("source_clip_path") or ""),
                    float(ex.get("source_start_sec") or 0.0),
                    float(ex.get("source_end_sec") or 0.0),
                    str(ex.get("framing_mode") or "blur_pad"),
                    float(ex.get("focus_x_pct") or 50.0),
                    str(ex.get("audio_mix_mode") or "tts_only"),
                ),
            )
            scene_id = int(cur_scene.lastrowid or 0)
            if ex.get("source_clip_path") and scene_id:
                conn.execute(
                    """
                    INSERT INTO assets (scene_id, asset_type, path, license_type, source_url, copyright_safe, created_at)
                    VALUES (?, 'video', ?, ?, ?, 1, ?)
                    """,
                    (
                        scene_id,
                        str(ex["source_clip_path"]),
                        str(ex.get("license_type") or "transformed_editorial_remix"),
                        str(ex.get("source_url") or "ingest://video_link"),
                        now,
                    ),
                )
        if topic_id is not None:
            conn.execute("UPDATE topics SET status = 'scripted' WHERE id = ?", (topic_id,))

    return {
        "script_id": script_id,
        "topic_id": topic_id,
        "title": script.title,
        "language": script.language,
        "genre": genre,
        "hook_framework": hook_framework,
        "source_mode": source_mode,
        "visual_style": resolved_style,
        "scene_count": len(script.scenes),
        "provider": provider,
    }


_DEDUP_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "what", "how", "why", "into",
    "new", "news", "shorts", "short", "reels", "reel", "bangla", "বাংলা", "নতুন",
    "কী", "কি", "করে", "থেকে", "দিয়ে", "দিয়ে", "জন্য", "এবং", "আর", "এই", "যে", "ও", "এর",
    "হলো", "হল", "হচ্ছে", "আসছে", "জানুন", "জেনে", "নিন", "করুন", "করা", "যাবে", "ভাবে",
}


def _story_tokens(title: str) -> set[str]:
    """Normalize news headline by stripping outlet suffixes (- Thikana News, | Site) and stopwords."""
    cleaned = str(title or "").strip()
    cleaned = re.sub(r"\s*[-–—|]\s*[^-–—|]{2,40}$", "", cleaned)
    cleaned = re.sub(r"#\w+", " ", cleaned)
    cleaned = re.sub(r"[^\w\u0980-\u09FF]+", " ", cleaned.lower())
    return {t for t in cleaned.split() if len(t) >= 3 and t not in _DEDUP_STOPWORDS}


def _is_duplicate_story(title: str, recent_token_sets: list[set[str]], threshold: float = 0.45) -> bool:
    cand = _story_tokens(title)
    if len(cand) < 2:
        return False
    for prev in recent_token_sets:
        if len(prev) < 2:
            continue
        inter = len(cand & prev)
        if inter < 2:
            continue
        union = len(cand | prev)
        if union > 0 and (inter / union) >= threshold:
            return True
    return False


def _pick_unique_topic(
    candidates: list[dict[str, Any]],
    recent_token_sets: list[set[str]],
) -> dict[str, Any] | None:
    """Return the first non-duplicate topic; mark duplicate cross-outlet copies as duplicate_skipped."""
    for row in candidates:
        if _is_duplicate_story(str(row.get("title") or ""), recent_token_sets):
            sqlite_store.execute(
                "UPDATE topics SET status = 'duplicate_skipped' WHERE id = ? AND status IN ('ranked', 'new')",
                (int(row["id"]),),
            )
            continue
        return row
    return None


def _load_recent_story_token_sets(days: int = 14) -> list[set[str]]:
    from datetime import UTC, datetime, timedelta

    cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    recent_scripts = sqlite_store.query_all(
        "SELECT title FROM scripts WHERE created_at >= ? ORDER BY id DESC LIMIT 200",
        (cutoff,),
    )
    recent_topics = sqlite_store.query_all(
        "SELECT title FROM topics WHERE status = 'scripted' ORDER BY id DESC LIMIT 200",
    )
    sets: list[set[str]] = []
    for r in [*recent_scripts, *recent_topics]:
        toks = _story_tokens(str(r.get("title") or ""))
        if len(toks) >= 2:
            sets.append(toks)
    return sets


def generate_script_for_topic(
    topic_id: int | None = None,
    language: Literal["bn", "en"] | None = None,
    genre: Literal["tech", "story", "news", "tutorial"] = "tech",
    scene_count: int | None = None,
    visual_style: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Select topic (or best ranked topic in priority category), generate multi-scene storyboard, and save."""
    lang: Literal["bn", "en"] = language or (
        "en" if get_runtime_setting("DEFAULT_LANGUAGE", settings.default_language) == "en" else "bn"
    )
    active_cat = normalize_category_key(
        category or get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
    )
    resolved_style = str(
        visual_style
        or (
            "geo_map_story"
            if active_cat == "geo_map_whatif"
            else (
                "protocol_blueprint"
                if active_cat == "protocol_discipline"
                else ("tier_compare" if active_cat == "health_facts" else "")
            )
        )
        or get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style)
        or settings.default_visual_style
    )

    if topic_id is not None:
        topic = sqlite_store.query_one("SELECT * FROM topics WHERE id = ?", (topic_id,))
    else:
        from datetime import UTC, datetime, timedelta

        fresh_cutoff = (datetime.now(UTC) - timedelta(hours=36)).isoformat()
        deal_filter = (
            " AND LOWER(title) NOT LIKE '%cheap stuff%'"
            " AND LOWER(title) NOT LIKE '%doesn%t suck%'"
            " AND LOWER(title) NOT LIKE '%best deals%'"
            " AND LOWER(title) NOT LIKE '%discount%'"
            " AND LOWER(title) NOT LIKE '%price drop%'"
            " AND LOWER(title) NOT LIKE '%coupon%'"
            " AND LOWER(title) NOT LIKE '%on sale%'"
            if resolved_style == "deep_dive_long"
            else ""
        )
        topic = None
        recent_sets = _load_recent_story_token_sets(days=14)
        if active_cat != "all":
            cands = sqlite_store.query_all(
                f"""
                SELECT * FROM topics
                WHERE status IN ('ranked', 'new') AND category = ? AND category != 'gadgets_mobile'
                  AND created_at >= ?{deal_filter}
                ORDER BY (viral_score - copyright_risk) DESC, created_at DESC, id DESC
                LIMIT 25
                """,
                (active_cat, fresh_cutoff),
            )
            topic = _pick_unique_topic(cands, recent_sets)
            if topic is None:
                cands = sqlite_store.query_all(
                    f"""
                    SELECT * FROM topics
                    WHERE status IN ('ranked', 'new') AND category = ? AND category != 'gadgets_mobile'{deal_filter}
                    ORDER BY created_at DESC, (viral_score - copyright_risk) DESC, id DESC
                    LIMIT 25
                    """,
                    (active_cat,),
                )
                topic = _pick_unique_topic(cands, recent_sets)
        if topic is None:
            cands = sqlite_store.query_all(
                f"""
                SELECT * FROM topics
                WHERE status IN ('ranked', 'new') AND category != 'gadgets_mobile'
                  AND created_at >= ?{deal_filter}
                ORDER BY (viral_score - copyright_risk) DESC, created_at DESC, id DESC
                LIMIT 25
                """,
                (fresh_cutoff,),
            )
            topic = _pick_unique_topic(cands, recent_sets)
        if topic is None:
            cands = sqlite_store.query_all(
                f"""
                SELECT * FROM topics
                WHERE status IN ('ranked', 'new') AND category != 'gadgets_mobile'{deal_filter}
                ORDER BY created_at DESC, (viral_score - copyright_risk) DESC, id DESC
                LIMIT 25
                """
            )
            topic = _pick_unique_topic(cands, recent_sets)

    if not topic:
        raise ValueError("No eligible topic found. Run scraper first or provide a topic_id.")

    # 100%-verified deterministic path for Good/Better/Best Health & Nutrition bundles (zero hallucinations!)
    if resolved_style == "tier_compare" or str(topic.get("source") or "") == "verified_health_db":
        from core.verified_health_facts import (
            CARD_BY_KEY,
            build_tier_compare_script_dict,
            parse_bundle_keys_from_topic,
            pick_verified_bundle,
            verify_tier_card,
        )

        bundle_keys = parse_bundle_keys_from_topic(topic)
        cards = [CARD_BY_KEY[k] for k in bundle_keys if k in CARD_BY_KEY]
        if not cards:
            # Pick a rotating verified bundle using topic id as offset
            cards = pick_verified_bundle(count=4, offset=int(topic.get("id") or 0))
        for vc in cards:
            ok_v, v_errs = verify_tier_card(vc)
            if not ok_v:
                raise ValueError(f"Verified health card audit failed: {v_errs}")
        bundle_data = build_tier_compare_script_dict(
            cards, language=lang, studio_name=get_studio_name()
        )
        now_iso = utcnow_iso()
        script_id = sqlite_store.execute(
            """
            INSERT INTO scripts
            (topic_id, title, language, genre, hook, seo_description, body_json, scene_count,
             visual_style, status, created_at, updated_at)
            VALUES (?, ?, ?, 'health', ?, ?, ?, ?, 'tier_compare', 'draft', ?, ?)
            """,
            (
                int(topic["id"]),
                bundle_data["title"],
                lang,
                bundle_data["hook"],
                bundle_data["seo_description"],
                json.dumps(bundle_data["body_json"], ensure_ascii=False),
                len(bundle_data["scenes"]),
                now_iso,
                now_iso,
            ),
        )
        for sc_d in bundle_data["scenes"]:
            stage_seed = json.dumps({"card_key": sc_d.get("tier_card_key", "")}, ensure_ascii=False)
            sqlite_store.execute(
                """
                INSERT INTO scenes
                (script_id, order_no, narration_text, on_screen_headline, on_screen_subtext,
                 visual_prompt, template_type, motion, emotion, use_broll, duration_sec, stage_data_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    script_id,
                    int(sc_d["order_no"]),
                    sc_d["narration_text"],
                    sc_d["on_screen_headline"],
                    sc_d["on_screen_subtext"],
                    sc_d["visual_prompt"],
                    sc_d["template_type"],
                    sc_d["motion"],
                    sc_d["emotion"],
                    0,
                    float(sc_d["duration_sec"]),
                    stage_seed,
                ),
            )
        sqlite_store.execute("UPDATE topics SET status = 'scripted' WHERE id = ?", (int(topic["id"]),))
        return {
            "script_id": script_id,
            "topic_id": int(topic["id"]),
            "title": bundle_data["title"],
            "language": lang,
            "genre": "health",
            "hook_framework": "verified_tier_compare",
            "source_mode": "verified_health_db",
            "visual_style": "tier_compare",
            "scene_count": len(bundle_data["scenes"]),
            "provider": "usda_nih_verified_db",
        }

    # Automatically fetch full article specs, pricing & facts before storyboarding when teaser is short
    try:
        topic = enrich_topic_with_article(int(topic["id"]), min_chars=700)
    except Exception:
        pass

    genre = _infer_genre(str(topic.get("title") or ""), str(topic.get("raw_text") or ""), genre)
    hot_hooks = [r["phrase"] for r in analytics_db.top_hook_candidates(limit=12)]
    studio = get_studio_name()
    arc_key, arc_guide = _select_story_arc(str(topic.get("title") or ""), str(topic.get("raw_text") or ""), genre)
    allow_code_tpl = arc_key == "ai_dev_release" or genre == "tutorial"

    if lang == "bn":
        if resolved_style == "deep_dive_long":
            lang_instruction = (
                "Write narration_text in warm, helpful, high-retention Bangladeshi Bangla storytelling style "
                "(Spotlight-Revenue + Hormozi + Ali Abdaal synthesis: 0-3s provocative Pattern-Interrupt Hook, 3-5s Open Loop promising the #1 insight later, "
                "5-7s micro re-hooks, Contrast Pairs comparing old/wrong approach vs smart/better approach, Rule of Three, and real practical examples taken STRICTLY from THIS topic!). "
                "Structure across 10-12 connected scenes (~95-145 seconds total): "
                "Scene 1: provocative question hook + Open Loop promise specific to THIS topic. "
                "Scenes 2-9: Cover 4-5 numbered takeaways clearly with (a) bold number & core point, (b) relatable scenario strictly matching THIS topic, "
                "(c) wrong/common approach vs smart/better approach, and (d) concrete real-world result/number/spec from the source article. "
                "Final tip: biggest-impact takeaway. Final Scene: crisp Save + Follow + specific choice question CTA strictly about THIS topic! "
                "STRICT TOPIC-ONLY RULE: NEVER invent, inject, or copy unrelated slash commands, chat prompt hacks, email examples, cake businesses, or YouTube examples that are NOT genuinely in THIS source topic! "
                "Only write a CLI command, code flag, or `/command` if it literally exists in the source topic itself. "
                "EXACT ENGLISH & TECH RULE: When a real tool name, command, code identifier, or spec appears in THIS topic (e.g., `GitHub`, `API`, `JSON`, `Python`, `CLI`, `GPU`, `120Hz`), keep it in EXACT literal English Latin letters inside BOTH `narration_text` AND `on_screen_subtext`! "
                "BANNED AI CLICHÉS: NEVER say 'চলুন জেনে নেওয়া যাক', 'আজকের এই ভিডিওতে', 'আর দেরি না করে', or generic fluff. "
                "NEVER write internal template names (like `hook_title_card`, `comparison_split_card`, `news_headline_card`, `code_diff_card`, `metric_counter_card`, `cta_outro_card`) inside `on_screen_headline` or `on_screen_subtext`! "
                "Keep on_screen_headline super short & punchy (2-5 Bangla words) and on_screen_subtext concise separated by ', '. "
                "FACTUAL CURRENCY RULE: Whenever source prices are in USD / `$`, ALWAYS say `ডলার` (e.g., `$30` -> `৩০ ডলার`) — NEVER mistranslate `$30` as `৩০ টাকা`! "
                f"BRANDING: Mention ONLY 'প্রযুক্তি রিলস' ({studio}) if needed."
            )
        elif resolved_style == "protocol_blueprint":
            lang_instruction = (
                "Write narration_text in calm, gripping, authoritative Bangladeshi Bangla storytelling style "
                "(like the viral 'Ghost Mode / 90-Day Protocol' Reels). "
                "STRICTLY BAN robotic filler phrases ('বাস্তব পরিস্থিতি হলো', 'কারণটা হলো', 'আসল ঝামেলাটা হলো', 'সোজা কথায়'). "
                "Use crisp, emotional, high-conviction sentences — STRICTLY ONE RULE / ONE IDEA PER SCENE (never cram Rule 1 & Rule 2 or Rule 3 & Rule 4 into the same scene!). "
                "Target 8-10 punchy scenes (5-7s each): Hook (exact time like রাত ২টায়) -> Problem statement -> 3 core pillars -> Rule 1 (one scene) -> Rule 2 (one scene) -> Rule 3 (one scene) -> Rule 4 (one scene) -> 30/60/90 day arc -> Short comment question CTA. "
                "Keep on_screen_headline super short & punchy (2-4 Bangla words) and on_screen_subtext concise (2-5 words). "
                f"BRANDING: Mention ONLY 'প্রযুক্তি রিলস' ({studio}) if needed."
            )
        elif resolved_style == "geo_map_story":
            lang_instruction = (
                "Write narration_text in thrilling, punchy Bangladeshi Bangla documentary/map-animation storytelling style "
                "(like viral What-If World Map & Country-Character Reels). "
                "STRICTLY BAN robotic filler phrases: NEVER write 'বাস্তব পরিস্থিতি হলো', 'কারণটা হলো', 'আসল ঝামেলাটা হলো', or 'সোজা কথায়'. "
                "Use crisp active sentences (10-16 natural Bangla words per scene) with dramatic progression: "
                "Hook (0-3s bold What-If premise) -> First shock/impact -> Global ripple effect -> Country comparison with concrete numbers -> "
                "Bangladesh twist/perspective -> Climax outcome -> Specific comment question + short CTA. "
                "IMPORTANT: Explicitly name the exact countries/regions in EVERY scene (e.g., বাংলাদেশ, ভারত, চীন, আমেরিকা, ইউরোপ, জাপান, রাশিয়া) "
                "and include concrete stats/timeframes (e.g., ৯৮%, ১ ঘণ্টা, ৭ দিন) so the map camera, arcs & dashboards animate accurately. "
                "Keep on_screen_headline super short & punchy (2-4 Bangla words) and on_screen_subtext concise (2-5 words). "
                f"BRANDING: Mention ONLY 'প্রযুক্তি রিলস' ({studio}) in the final CTA."
            )
        elif resolved_style == "blueprint_workbench":
            lang_instruction = (
                "Write narration_text in fast-paced, energetic Bangladeshi tech-maker Banglish (Zero Studio style): "
                "casual Dhaka Bengali paired naturally with exact English tech specs/components (e.g., ESP32, API, GPU, Latency, MOSFET, 120Hz, 40 mA). "
                "Connect every scene causally (Hook -> Setup -> Bottleneck 'কিন্তু...' -> Fix/Mechanism -> Result -> CTA) at brisk rhythm without '...' drag. "
                "Set on_screen_headline to crisp 2-4 word uppercase tech HUD tags ('ESP32 PIN', '40 mA MAX', 'API GATEWAY') and on_screen_subtext to contrasting spec metrics ('40 mA MAX vs ~1 A'). "
                f"BRANDING: Mention ONLY 'প্রযুক্তি রিলস' ({studio}) if needed."
            )
        else:
            lang_instruction = (
                "Write narration_text like a crisp, smart Bangladeshi tech creator speaking clearly into a studio mic "
                "(everyday natural Dhaka Bengali at brisk pace — smooth sentences connected by commas and periods, NEVER overuse '...' ellipses or slow theatrical drag). "
                "CONTINUOUS STORYTELLING RULE: Every scene MUST connect directly to the previous scene using natural cause-and-effect bridges "
                "('এরপরই ঘটে...', 'কিন্তু এর পেছনের কারণটা...', 'বাস্তবে এর মানে কী দাঁড়ায়?'). NEVER sound like disconnected bullet points, and NEVER repeat the same starter phrase across scenes! "
                "100% BANGLA ON-SCREEN CARDS: Write EVERY `on_screen_headline` (3-6 punchy Bangla words) and `on_screen_subtext` (2-3 crisp Bangla fact fragments separated by ', ') in BANGLA "
                "(keep real product/tech identifiers like `120Hz OLED`, `233 গ্রাম`, `12GB RAM`, `0°C`, `GCP`, `API`, and any real CLI command FROM THIS TOPIC intact in English Latin letters; "
                "NEVER invent unrelated slash commands or write internal template names like `hook_title_card` in card text!). "
                "FACTUAL CLARITY: Preserve numbers, units, and official legal/tech acronyms cleanly in EXACT English letters (`COPPA`, `FTC`, `GDPR`, `FCC`, `SEC`, `120Hz`, `233 গ্রাম`, `5000mAh`, `$449`) — NEVER mistranslate acronyms (e.g. NEVER write `COPPA` as `কপার`), and NEVER mention obscure executive/engineer names without explaining who they are. "
                f"BRANDING: Mention ONLY 'প্রযুক্তি রিলস' ({studio}) if needed — NEVER invent third-party channels or misspell 'প্রযুক্তি রিলস'."
            )
    else:
        lang_instruction = (
            "Write crisp, connected creator narration telling ONE unified story (Scene N picks up smoothly from Scene N-1 with clear cause->effect continuity). "
            "Preserve exact specs, pricing, numbers, and caveats cleanly with natural commas (avoid excessive '...' ellipses) and end with ONE specific debate question for comments."
        )

    raw_text_full = str(topic.get("raw_text") or "")
    raw_len = len(raw_text_full.split())
    is_long_mode = resolved_style == "deep_dive_long"
    target_scenes = scene_count or (10 if is_long_mode else (7 if raw_len < 120 else 8))
    length_label = "95-145 second" if is_long_mode else "45-72 second"
    words_label = "~260-360 crisp spoken words" if is_long_mode else "~130-185 brisk spoken words"

    from agent.script_doctor import (
        critique_and_upgrade_script,
        extract_fact_sheet,
        format_fact_sheet_prompt_block,
        human_spoken_rules_block,
    )

    run_doctor = not bool(os.environ.get("PYTEST_CURRENT_TEST"))
    fact_sheet = (
        extract_fact_sheet(str(topic.get("title") or ""), raw_text_full, genre=genre, language=lang)
        if run_doctor
        else None
    )
    doctor_brief = format_fact_sheet_prompt_block(fact_sheet)
    human_rules = human_spoken_rules_block(lang, studio)

    tpl_choices = (
        "hook_title_card, news_headline_card, code_diff_card, metric_counter_card, comparison_split_card, cta_outro_card"
        if (allow_code_tpl or is_long_mode)
        else "hook_title_card, news_headline_card, metric_counter_card, comparison_split_card, cta_outro_card (avoid code_diff_card unless code/CLI is genuinely shown)"
    )
    prompt = (
        f"Create a deeply meaningful, tightly connected {length_label} ({target_scenes}-scene) vertical Reel covering the complete core news & practical takeaway.\n"
        f"Genre: {genre} | Topic Narrative Arc: {arc_key}\n"
        f"{arc_guide}\n"
        f"{human_rules}\n"
        f"{doctor_brief}\n"
        f"Source: {topic['source']}\n"
        f"Title: {topic['title']}\n"
        f"Full Article Context & Specs:\n{raw_text_full[:3600]}\n"
        f"Recommended Angle: {topic.get('recommended_angle') or 'Complete practical breakdown'}\n"
        f"Trending Hook Signals: {', '.join(hot_hooks)}\n\n"
        f"Rules:\n"
        f"0. SINGLE FOCAL ATTRACTION & DIRECT HOOK: Identify ONE standout attraction/breakthrough of the main topic and build EVERY scene tightly around it (no scattered side-topics). Scene 1 MUST hit the main topic + its #1 attraction directly in the very first sentence — ZERO slow warm-up.\n"
        f"1. {lang_instruction}\n"
        f"2. TARGET LENGTH & DEPTH: {words_label} total across {target_scenes} scenes ({length_label} spoken audio; helpful, easy to follow, zero fluff or random filler clauses).\n"
        f"3. TEMPLATE MATCHING: Choose `template_type` from {tpl_choices} organically per scene so layouts serve THIS topic (Scene 1=`hook_title_card`, Final Scene=`cta_outro_card` with a topic-specific viewer comment question).\n"
        f"4. VISUAL COHESION: Set `use_broll=true` on 4-6 scenes with specific 2-4 word concrete English visual/object photo subjects matching what the speaker says right then (zero text/logos/code screenshots).\n"
        f"5. Vary `emotion` naturally (`excited`, `warm`, `neutral`, `suspense`) — reserve `sad` strictly for genuinely tragic human moments.\n"
        f"6. VISUAL-FIRST 3D / SVG STORYTELLING (CRITICAL — easy for viewers to understand & effortless to render as 3D/SVG!):\n"
        f"   - ONE CLEAR IDEA + ONE PHYSICAL OBJECT per scene! Write warm, natural, comfortable Dhaka-Bangla (8-14 words per breath, friendly 'আপনি/আমরা' tone, zero robotic or bookish words; explain any technical term in plain everyday language).\n"
        f"   - Scene 1 (Scroll-Stopping Hook): Open directly with a surprising fact, relatable question, or sharp contrast (e.g. 'দামি অ্যাপ লাগবে না?', 'হ্যাকাররা এখন ফোনে!', 'এবার সব একদম ফ্রি!'). Zero slow warm-up.\n"
        f"   - Build strong, visualizable beats across middle scenes so each scene maps cleanly to a concrete 3D/SVG visual:\n"
        f"     * Feature/Item list -> 3-4 short named items (ideal for 3D phone pills, 4 cubes, or workflow hub nodes)\n"
        f"     * Free / Unlock / Security -> locked vs unlocked reveal (ideal for 3D vault or padlock tiles)\n"
        f"     * Compare / Choice -> explicit 'A বনাম B' trade-off (ideal for 3D balance scale)\n"
        f"     * Trend / Numbers / Rank -> concrete numbers or rise/fall (ideal for 3D ascending bars or wave graph)\n"
        f"     * Process / Action -> crisp 2-4 step flow (ideal for 3D timeline or hub)\n"
        f"   - `on_screen_headline`: punchy 2-4 short Bangla words MAX (whole words, never long sentences!).\n"
        f"   - `on_screen_subtext`: 2-4 ULTRA-SHORT comma-separated Bangla keywords (1-2 words each, e.g. 'ফ্রি, দ্রুত, সহজ, স্মার্ট') so they fit crisply on 3D cubes, phone pills, dials & balance scales WITHOUT cutting any word!\n"
        f"   - `visual_prompt`: short English concrete 3D/SVG object metaphor (e.g. 'titanium smartphone floating app pills', 'armored metal vault opening glowing crystal', 'minimal balance scale comparing two blocks', 'ascending glossy chart bars', 'glowing neural core orb').\n"
        f"7. HIGH-IMPACT GLOBAL AUTHORITY (MUST BE POWERFUL!):\n"
        f"   - Open Scene 1 with a razor-sharp pattern-interrupt hook containing the exact company/number/stakes (NEVER vague openers like 'আজ আমরা জানব...').\n"
        f"   - Translate international English facts into effortless, commanding, native Dhaka Bengali — keep brand/tech names accurate.\n"
        f"   - Every transition must pull the viewer forward with tension, proof, or a concrete payoff (why it changes their work, money, phone, or future right now!)."
    )
    ollama_schema_hint = (
        f"Return strict JSON object with keys: title, language ('bn'|'en'), hook, seo_description, "
        f"hashtags (array of 3-6 tags starting with #), scenes (array of {target_scenes} objects with order_no, duration_sec 4.5..10.5, "
        "narration_text (~18-26 words each connecting seamlessly), on_screen_headline (3-6 words in target language), on_screen_subtext (2-3 factual highlights in target language separated by comma), template_type, visual_prompt, use_broll bool, "
        "motion in ['zoom_in_slow','zoom_in_fast','pan_up','slide_left','pulse_glow','static_clean'], "
        "emotion in ['neutral','excited','warm','sad','angry','loud','suspense'])."
    )

    used_provider = "fallback_template"
    script: GeneratedScript | None = None
    if ai_router.has_gemini():
        seen_models: set[str] = set()
        for model_role in ("script", "director", "fast"):
            m_name = get_model(model_role)
            if m_name in seen_models:
                continue
            seen_models.add(m_name)
            try:
                script = ai_router.gemini_structured(
                    prompt=prompt,
                    schema_cls=GeneratedScript,
                    model=m_name,
                )
                if script is not None and len(script.scenes) >= 3:
                    used_provider = m_name
                    break
            except Exception:
                script = None
    if script is None:
        compact_ol = _build_ollama_script_prompt(
            title=str(topic["title"]),
            context=raw_text_full,
            language=lang,
            genre=genre,
            target_scenes=target_scenes,
        )
        script = _ollama_custom_script(prompt, ollama_schema_hint, language=lang, compact_prompt=compact_ol)
        if script is not None:
            used_provider = f"ollama/{get_model('ollama')}"
    doctor_audit: dict[str, Any] = {}
    if script is None:
        script = _fallback_script(topic, lang)
    elif run_doctor and used_provider != "fallback_template":
        script, doctor_audit = critique_and_upgrade_script(
            script,
            fact_sheet=fact_sheet,
            source_text=raw_text_full,
            genre=genre,
            visual_style=resolved_style,
        )
        if doctor_audit.get("rewritten"):
            used_provider = f"{used_provider}+doctor"

    script = _enforce_safety_constraints(script, has_product=False, allow_code_template=allow_code_tpl)
    persisted = _persist_script(int(topic["id"]), script, genre, used_provider, visual_style=resolved_style)
    try:
        from agent.research_verifier import verify_topic_facts
        from agent.verifier_council import record_script_doctor_verdict

        verify_topic_facts(topic)
        raw_score = doctor_audit.get("after_score") or doctor_audit.get("before_score") or (38 if used_provider != "fallback_template" else 12)
        issues_sd: list[str] = []
        if used_provider == "fallback_template":
            issues_sd.append("Fallback boilerplate script emitted (AI generation failed).")
        for cl in list(doctor_audit.get("after_cliches") or [])[:4]:
            issues_sd.append(f"Remaining cliché: {cl}")
        fa = doctor_audit.get("fact_audit") or {}
        if not fa.get("passed", True):
            bad_nums = ", ".join(str(x) for x in fa.get("unverified_numbers") or [])
            issues_sd.append(f"Possible hallucinated numbers not in FactSheet: {bad_nums}")
        record_script_doctor_verdict(
            script_id=int(persisted["script_id"]),
            score_out_of_50=float(raw_score),
            issues=issues_sd,
            model_used=used_provider,
            repaired=bool(doctor_audit.get("rewritten")),
            attempt=int(doctor_audit.get("rounds") or 1),
        )
    except Exception:
        pass
    return persisted


def _coerce_llm_script_dict(raw: dict[str, Any], language: Literal["bn", "en"]) -> GeneratedScript | None:
    """Repair minor schema mismatches in Ollama/LLM JSON so real generated stories never drop to boilerplate."""
    try:
        return GeneratedScript.model_validate(raw)
    except Exception:
        pass
    scenes_in = raw.get("scenes")
    if not isinstance(scenes_in, list) or len(scenes_in) < 2:
        return None
    valid_tpl = {
        "explainer_stage", "hook_title_card", "news_headline_card", "code_diff_card",
        "metric_counter_card", "comparison_split_card", "cta_outro_card",
        "geo_map_stage", "protocol_stage", "tier_compare_stage", "vox_editorial_stage", "threejs_stage",
        "viral_hook_banner", "viral_hook_pill", "product_showcase_card", "split_reaction_hook",
    }
    valid_motion = {"zoom_in_fast", "zoom_in_slow", "pan_up", "slide_left", "pulse_glow", "static_clean"}
    valid_emo = {"neutral", "excited", "warm", "sad", "angry", "loud", "suspense"}
    norm_scenes: list[dict[str, Any]] = []
    for idx, sc in enumerate(scenes_in[:14], start=1):
        if not isinstance(sc, dict):
            continue
        nar = str(sc.get("narration_text") or sc.get("narration") or "").strip()
        if len(nar) < 5:
            continue
        head = smart_truncate(str(sc.get("on_screen_headline") or nar), 84) or nar[:40]
        sub = smart_truncate(str(sc.get("on_screen_subtext") or nar), 220)
        tpl = str(sc.get("template_type") or "news_headline_card")
        if tpl not in valid_tpl:
            tpl = "hook_title_card" if idx == 1 else ("cta_outro_card" if idx == len(scenes_in) else "news_headline_card")
        mot = str(sc.get("motion") or "zoom_in_slow")
        if mot not in valid_motion:
            mot = "zoom_in_slow"
        emo = str(sc.get("emotion") or "neutral")
        if emo not in valid_emo:
            emo = "neutral"
        try:
            dur = max(2.2, min(18.0, float(sc.get("duration_sec") or 6.0)))
        except Exception:
            dur = 6.0
        vis = str(sc.get("visual_prompt") or "science laboratory technology studio").strip()
        if len(vis) < 5:
            vis = "science laboratory technology studio"
        norm_scenes.append(
            {
                "order_no": len(norm_scenes) + 1,
                "duration_sec": dur,
                "narration_text": nar,
                "on_screen_headline": head,
                "on_screen_subtext": sub,
                "template_type": tpl,
                "visual_prompt": vis,
                "use_broll": bool(sc.get("use_broll", True)),
                "motion": mot,
                "emotion": emo,
            }
        )
    if len(norm_scenes) < 2:
        return None
    raw_t = smart_truncate(str(raw.get("title") or norm_scenes[0]["on_screen_headline"]), 90) or "Tech Update #Shorts"
    if len(raw_t) < 5:
        raw_t = f"{raw_t} #Shorts"
    raw_hook = smart_truncate(str(raw.get("hook") or norm_scenes[0]["narration_text"]), 175)
    if len(raw_hook) < 5:
        raw_hook = norm_scenes[0]["narration_text"][:175]
    raw_desc = str(raw.get("seo_description") or f"{raw_t}\n\n#Shorts #ProjuktiReels").strip()[:980]
    if len(raw_desc) < 10:
        raw_desc = f"{raw_t} #Shorts #ProjuktiReels"
    tags_raw = raw.get("hashtags") if isinstance(raw.get("hashtags"), list) else []
    tags = [str(t) if str(t).startswith("#") else f"#{t}" for t in tags_raw if str(t).strip()][:8]
    for fallback_tag in ("#Shorts", "#TechNews", "#ProjuktiReels", "#Update"):
        if len(tags) < 3 and fallback_tag not in tags:
            tags.append(fallback_tag)
    try:
        return GeneratedScript.model_validate(
            {
                "title": raw_t,
                "language": language,
                "hook": raw_hook,
                "seo_description": raw_desc,
                "hashtags": tags,
                "scenes": norm_scenes,
            }
        )
    except Exception:
        return None


def _build_ollama_script_prompt(
    title: str,
    context: str,
    language: Literal["bn", "en"],
    genre: str,
    target_scenes: int,
) -> str:
    """Compact, high-signal prompt tailored for local 4B Ollama models (fits cleanly inside num_ctx=4096!)."""
    ctx = re.sub(r"\s+", " ", str(context or "")).strip()[:900]
    n_sc = max(5, min(7, int(target_scenes)))
    if language == "bn":
        return (
            f"Create a sharp, attractive, user-friendly {n_sc}-scene Bangla vertical reel storyboard.\n"
            f"Genre: {genre}\nTitle: {title}\nFacts: {ctx}\n\n"
            "Rules:\n"
            "1. Language: Natural everyday Dhaka-Bangla (warm 'আপনি/আমরা' tone, easy to understand, NO robotic/bookish words, NO 'চলুন জেনে নেওয়া যাক', NO 'সেই ধারাবাহিকতায়').\n"
            "2. Strong Attraction & ZERO Repetition: Scene 1 hits the core shock/question immediately. Each scene = ONE DISTINCT new angle connecting smoothly (1: Hook -> 2: Real example -> 3: Hidden risk/problem -> 4: Root cause/who is responsible -> 5: Smart fix/tip -> 6: Real impact/comparison -> 7: Debate question). NEVER repeat the same sentence across two scenes!\n"
            "3. Visual-First 3D/SVG Friendly:\n"
            "   - `on_screen_headline`: 2-4 crisp whole Bangla words.\n"
            "   - `on_screen_subtext`: 2-4 ULTRA-SHORT comma-separated Bangla keywords (1-2 words each, e.g. 'ফ্রি, দ্রুত, সহজ, স্মার্ট') for 3D cubes/pills/scales.\n"
            "   - `visual_prompt`: 3-5 English words naming 1 concrete physical 3D/SVG object (e.g. 'smartphone floating app pills', 'balance scale compare two blocks', 'metal vault opening glowing crystal', 'ascending chart bars', 'shield padlock').\n"
            "4. Templates: Scene 1='hook_title_card', last='cta_outro_card' (with a short topic-specific comment question), middle mix ['news_headline_card','comparison_split_card','metric_counter_card'].\n"
            "5. Output ONLY valid JSON matching the schema. Exact scene count: " + str(n_sc)
        )
    return (
        f"Create a sharp, engaging {n_sc}-scene English vertical reel storyboard.\n"
        f"Genre: {genre}\nTitle: {title}\nFacts: {ctx}\n"
        "Rules: Natural conversational tone, 12-18 words/scene, Scene 1 strong hook, "
        "on_screen_headline 2-4 words, on_screen_subtext 2-4 short comma-separated keywords, "
        "visual_prompt 3-5 words naming 1 concrete 3D/SVG object. Scene 1='hook_title_card', last='cta_outro_card'. "
        f"Output ONLY valid JSON matching the schema. Exact scene count: {n_sc}"
    )


def _ollama_custom_script(
    prompt: str,
    schema_prompt_hint: str,
    language: Literal["bn", "en"] = "bn",
    *,
    compact_prompt: str = "",
) -> GeneratedScript | None:
    """Use local M1 Ollama (qwen3.5:4b) with compact prompt + strict JSON Schema GBNF grammar."""
    final_prompt = compact_prompt.strip() or f"{prompt}\n\n{schema_prompt_hint}"
    raw = ai_router.ollama_generate_json(
        prompt=final_prompt,
        system=(
            "You are an expert Bangla/English short-video director and visual-first 3D/SVG storyboard generator. "
            "Always output ONLY valid JSON matching the exact schema with warm, natural spoken Bangla narration, "
            "short whole-word comma-separated on_screen_subtext labels (1-2 words each), concrete 3D/SVG English visual prompts, "
            "expressive per-scene emotions, and zero ecommerce 'Order Now' text."
        ),
        json_schema=GeneratedScript.model_json_schema(),
        timeout=65.0,
        temperature=0.35,
    )
    if not raw or not isinstance(raw, dict):
        return None
    return _coerce_llm_script_dict(raw, language=language)


def generate_custom_script(
    title: str,
    details: str = "",
    genre: Literal["tech", "story", "news", "tutorial"] = "story",
    language: Literal["bn", "en"] = "bn",
    scene_count: int | None = None,
    input_mode: Literal["brief", "full_script"] = "brief",
    ai_engine: Literal["auto", "ollama", "gemini"] = "auto",
    visual_style: str | None = None,
) -> dict[str, Any]:
    """Generate a custom story, brief, or pasted full-script reel via Gemini and/or local Ollama."""
    resolved_style = str(
        visual_style
        or get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style)
        or settings.default_visual_style
    )
    clean_details = details.strip()
    if len(clean_details) < 10:
        clean_details = expand_custom_brief(title=title, genre=genre, language=language)["details"]
    details = clean_details

    # Auto-upgrade to full_script preservation when the user pastes a multi-scene script
    is_full_script = input_mode == "full_script" or (
        len(details.split()) >= 110
        or any(
            marker in details.lower()
            for marker in ("scene 1", "scene 2", "[scene", "সিন ১", "সিন ২", "voiceover:", "narration:")
        )
    )
    word_n = len(details.split())
    is_long_custom = resolved_style == "deep_dive_long"
    target_scenes = scene_count or (10 if is_long_custom else (5 if word_n < 35 else (7 if word_n < 95 else 8)))
    topic_url = f"custom://{uuid.uuid4().hex[:12]}"
    topic_id = sqlite_store.execute(
        """
        INSERT INTO topics (source, title, url, raw_text, viral_score, copyright_risk, recommended_angle, status, created_at)
        VALUES ('custom_prompt', ?, ?, ?, 90.0, 5.0, ?, 'ranked', ?)
        """,
        (title[:280], topic_url, details[:12000], f"Custom {genre} reel", utcnow_iso()),
    )

    studio_brand = get_studio_name()
    if resolved_style == "deep_dive_long" and not is_full_script:
        style_guide = (
            f"Write in a warm, helpful, high-retention Bangladeshi Bangla tutorial storytelling style "
            f"(Hormozi + MrBeast + Ali Abdaal + Spotlight-Revenue frameworks: 0-3s Pattern-Interrupt Hook, 3-5s Open Loop, 5-7s re-hooks, Contrast Pairs, USD -> 'ডলার' NEVER 'টাকা'). "
            f"STRICT TOPIC-ONLY RULE: Use ONLY facts, examples, and commands that genuinely belong to THIS user title/details! NEVER invent unrelated slash commands, email examples, or cake businesses if they are not in the user brief. "
            f"If the user brief explicitly mentions commands/tools/terms in English, keep them in exact literal English Latin letters inside BOTH `narration_text` AND `on_screen_subtext`. "
            f"NEVER write internal template names (hook_title_card, comparison_split_card, etc.) inside card text. "
            f"BAN AI CLICHÉS ('চলুন জেনে নেওয়া যাক', 'আজকের এই ভিডিওতে', 'আর দেরি না করে'). Sign off ONLY as '{studio_brand}'."
            if language == "bn"
            else f"Write in a warm, high-retention practical tutorial style (0-3s hook, open loop, micro re-hooks, contrast pairs) strictly faithful to THIS topic only. Sign off ONLY as '{studio_brand}'."
        )
        template_hint = (
            "Write punchy 2-5 word headlines (e.g. '১. ট্রুথ মোড') and exact `/command, short real example` in on_screen_subtext. "
            "Mix templates: hook_title_card, news_headline_card, code_diff_card, metric_counter_card, comparison_split_card, cta_outro_card."
        )
    elif resolved_style == "blueprint_workbench" and not is_full_script:
        style_guide = (
            f"Write in a fast-paced, high-energy, casual Bangladeshi tech-maker explainer tone (tech workbench visual breakdown style): "
            f"natural Dhaka Bangla mixed with crisp English technical terms written cleanly (e.g., ESP32, MPU6050, API, GPU, Latency, MOSFET, PID, Sensor — NEVER awkwardly phonetically spelled in Bangla), "
            f"structured as a tight causal 'how-it-works' breakdown (Hook -> Setup -> Bottleneck 'কিন্তু...' -> Fix/Mechanism -> Result -> CTA). "
            f"NEVER mention 'Zero Studio' or any third-party channel name; in the final CTA sign off ONLY with '{studio_brand}'."
            if language == "bn"
            else f"Deliver a fast-paced, high-energy hands-on tech explainer (workbench breakdown style) structured as a tight causal breakdown: Hook -> Setup -> Bottleneck -> Fix/Mechanism -> Result -> CTA. Never mention 'Zero Studio'; sign off ONLY as '{studio_brand}'."
        )
        template_hint = (
            "Use punchy uppercase technical HUD labels in on_screen_headline (e.g. 'ESP32 PIN', '40 mA MAX', 'MPU6050', 'PHONE = REMOTE') "
            "and short specs/metrics in on_screen_subtext (e.g. 'GYRO + ACCEL', '~1 A DRAW'). "
            "Mix templates: hook_title_card, metric_counter_card, comparison_split_card, code_diff_card, news_headline_card, cta_outro_card."
        )
    elif resolved_style == "explainer_clone" and not is_full_script:
        style_guide = (
            "Write in a real, warm, conversational Bangladeshi YouTuber tone (everyday natural Dhaka-Bangla, flowing pauses, varied human emotions — zero stiff news anchor cadence)."
            if language == "bn"
            else "Deliver this as a real, conversational YouTuber breaking down the idea dynamically with varied human emotion."
        )
        template_hint = (
            "Mix templates dynamically across scenes: hook_title_card, news_headline_card, code_diff_card, metric_counter_card, comparison_split_card, cta_outro_card; set use_broll=true on 3+ scenes for real visual footage."
        )
    elif genre == "story":
        style_guide = (
            "Tell this as an emotionally engaging, vivid short story in natural Bangladeshi Bangla storytelling cadence "
            "(warm narrator voice, vivid imagery, character dialogue/moments, clear twist, and heartwarming moral at the end)."
            if language == "bn"
            else "Tell this as a captivating, vivid short story with warm narrator cadence, character moments, twist, and clear moral."
        )
        template_hint = (
            "Use template_type across scenes: hook_title_card (opening hook), news_headline_card (story chapter), "
            "code_diff_card (dramatic quote or character moment), comparison_split_card (turning point / contrast), "
            "metric_counter_card (moral takeaway), cta_outro_card (ending follow/comment question CTA)."
        )
    else:
        style_guide = (
            "Deliver this as a crisp, engaging Bangladeshi tech/creator short reel (Sohag360 style conversational Bangla)."
            if language == "bn"
            else "Deliver this as a crisp, engaging creator short reel with punchy hooks and clear takeaways."
        )
        template_hint = (
            "Mix templates across scenes: hook_title_card, news_headline_card, code_diff_card, "
            "metric_counter_card, comparison_split_card, cta_outro_card."
        )

    preservation_rule = (
        "2. FULL SCRIPT PRESERVATION: The user provided a complete script/story. Preserve EVERY dialogue, twist, emotion, "
        "and beat faithfully across scenes — do NOT omit plot points or invent unrelated content! Only add natural pause punctuation.\n"
        if is_full_script
        else "2. Strictly follow the characters, plot points, facts, and details provided by the user.\n"
    )

    from agent.script_doctor import (
        critique_and_upgrade_script,
        extract_fact_sheet,
        format_fact_sheet_prompt_block,
        human_spoken_rules_block,
    )

    run_doctor_custom = (not is_full_script) and (not bool(os.environ.get("PYTEST_CURRENT_TEST")))
    custom_fact_sheet = (
        extract_fact_sheet(title, details, genre=genre, language=language)
        if run_doctor_custom
        else None
    )
    custom_doctor_brief = format_fact_sheet_prompt_block(custom_fact_sheet)
    custom_human_rules = human_spoken_rules_block(language, studio_brand)

    prompt = (
        f"Create a {target_scenes}-scene vertical Reel/Short storyboard from the user's {'full pasted script' if is_full_script else 'custom brief'}.\n"
        f"Genre: {genre}\n"
        f"Language: {language}\n"
        f"Title: {title}\n"
        f"{custom_human_rules}\n"
        f"{custom_doctor_brief}\n"
        f"User Script / Details:\n{details[:10000]}\n\n"
        f"Requirements:\n"
        f"0. SINGLE FOCAL ATTRACTION & DIRECT HOOK: Keep the entire Reel laser-focused on ONE main topic & ONE magnetic attraction/feature. Scene 1 MUST jump straight into the main topic + its #1 attraction in the very first sentence — ZERO slow warm-up.\n"
        f"1. {style_guide}\n"
        f"{preservation_rule}"
        f"3. Dynamically paced across {target_scenes} scenes ({'95-145s deep-dive tutorial with ~260-360 spoken words' if is_long_custom else '40-72s sweet spot, strictly under ' + str(max(40, get_runtime_int('MAX_REEL_SECONDS', settings.max_reel_seconds))) + 's'}) with seamless narrative connection from Scene 1 to final scene.\n"
        f"4. {template_hint} Write on_screen_headline & on_screen_subtext strictly in language={language}. NEVER use product_showcase_card or say 'Order Now' / 'অর্ডার করুন'.\n"
        f"5. Scene 1 MUST be hook_title_card; final scene MUST be cta_outro_card (topic-specific question/verdict + follow/comment CTA).\n"
        f"6. Set use_broll=true on 3-5 scenes so real photographic/motion visuals match every story beat dynamically.\n"
        f"7. HUMAN DAILY LANGUAGE & DEPTH: Write like a real Bangladeshi friend explaining over tea — use everyday spoken words, ZERO robotic AI clichés ('চলুন জেনে নেওয়া যাক', 'আর দেরি না করে'), ZERO filler fluff, and pack concrete helpful facts/steps in every scene.\n"
        f"8. Pick a fitting emotion per scene (excited, suspense, sad, angry, loud, warm, neutral) matching the story beat.\n"
        f"9. visual_prompt must be vivid realistic English cinematography/photo descriptions with zero logos or watermarks.\n"
    )
    ollama_schema_hint = (
        "Return strict JSON object with keys: title, language ('bn'|'en'), hook, seo_description, "
        "hashtags (array of 3-6 tags starting with #), scenes (array of objects with order_no, duration_sec 3.0..8.5, "
        "narration_text, on_screen_headline, on_screen_subtext, template_type, visual_prompt, use_broll bool, "
        "motion in ['zoom_in_slow','zoom_in_fast','pan_up','slide_left','pulse_glow','static_clean'], "
        "emotion in ['neutral','excited','warm','sad','angry','loud','suspense'])."
    )

    used_provider = "fallback_custom"
    script: GeneratedScript | None = None
    if ai_engine == "ollama":
        script = _ollama_custom_script(prompt, ollama_schema_hint)
        if script is not None:
            used_provider = f"ollama/{get_model('ollama')}"
    else:
        if ai_router.has_gemini():
            try:
                script = ai_router.gemini_structured(
                    prompt=prompt,
                    schema_cls=GeneratedScript,
                    model=get_model("script"),
                )
                used_provider = get_model("script")
            except Exception as exc:
                import logging

                logging.getLogger(__name__).warning("Custom script Gemini generation failed, falling back: %s", exc)
                script = None
        if script is None and ai_engine == "auto":
            script = _ollama_custom_script(prompt, ollama_schema_hint)
            if script is not None:
                used_provider = f"ollama/{get_model('ollama')}"

    if script is None:
        script = (
            _fallback_story_script(title, details, language, target_scenes)
            if genre == "story"
            else _fallback_script(
                {"title": title, "raw_text": details, "recommended_angle": details[:120]},
                language,
            )
        )
    elif run_doctor_custom:
        script, doctor_audit = critique_and_upgrade_script(
            script,
            fact_sheet=custom_fact_sheet,
            source_text=details,
            genre=genre,
            visual_style=resolved_style,
        )
        if doctor_audit.get("rewritten"):
            used_provider = f"{used_provider}+doctor"

    script = _enforce_safety_constraints(script, has_product=False)
    return _persist_script(topic_id, script, genre, used_provider, visual_style=resolved_style)


def expand_custom_brief(
    title: str,
    genre: Literal["tech", "story", "news", "tutorial"] = "story",
    language: Literal["bn", "en"] = "bn",
) -> dict[str, str]:
    """Expand a short user title into a rich multi-beat story or video brief via Gemini Flash-Lite."""
    from pydantic import BaseModel, Field

    class BriefDraft(BaseModel):
        details: str = Field(min_length=40, max_length=1200)

    if ai_router.has_gemini():
        lang_txt = "natural Bangladeshi Bangla (bn-BD)" if language == "bn" else "crisp English"
        prompt = (
            f"Expand this short video title into a compelling 4-6 sentence {genre} reel outline in {lang_txt}.\n"
            f"Title: {title}\n"
            f"Include: opening hook, characters/key points, conflict or insight, and ending moral/CTA."
        )
        try:
            res = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=BriefDraft,
                model=get_model("fast"),
            )
            return {"details": res.details, "provider": get_model("fast")}
        except Exception:
            pass

    if language == "bn":
        if genre == "story":
            return {
                "details": (
                    f"{title} — গল্পের শুরুতে একটি দারুণ চমক থাকে। "
                    f"প্রধান চরিত্র হঠাৎ এক কঠিন পরিস্থিতির মুখোমুখি হয়, যেখানে চতুর প্রতিপক্ষ তাকে বিভ্রান্ত করতে চায়। "
                    f"কিন্তু ধৈর্য আর বুদ্ধিমত্তা দিয়ে সে পরিস্থিতি ঘুরিয়ে দেয়। "
                    f"শেষে দর্শকদের জন্য থাকে একটি সুন্দর শিক্ষণীয় বার্তা।"
                ),
                "provider": "template_fallback",
            }
        return {
            "details": (
                f"{title} নিয়ে আজকের ভিডিওতে থাকছে ৩টি গুরুত্বপূর্ণ পয়েন্ট: "
                f"প্রথমত, কেন এটি এখন ট্রেন্ডিং এবং সাধারণ মানুষের কী কাজে আসবে। "
                f"দ্বিতীয়ত, বাস্তবে এটি ব্যবহার করার সহজ ধাপ ও স্পিড তুলনা। "
                f"শেষে থাকছে আপনার জন্য সেরা পরামর্শ।"
            ),
            "provider": "template_fallback",
        }

    return {
        "details": (
            f"Start with a strong 3-second hook introducing {title}. "
            f"Walk through the key turning point, real-world impact or clever twist, "
            f"and close with an unforgettable takeaway and comment question."
        ),
        "provider": "template_fallback",
    }


def _renumber_scenes(script_id: int) -> list[dict[str, Any]]:
    """Renumber scenes 1..N sequentially and update scripts.scene_count."""
    rows = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC, id ASC", (script_id,)
    )
    with sqlite_store.write_conn() as conn:
        conn.execute(
            "UPDATE scenes SET order_no = -(order_no + 1000) WHERE script_id = ?",
            (script_id,),
        )
        for idx, row in enumerate(rows, start=1):
            conn.execute("UPDATE scenes SET order_no = ? WHERE id = ?", (idx, int(row["id"])))
        conn.execute(
            "UPDATE scripts SET scene_count = ?, updated_at = ? WHERE id = ?",
            (len(rows), utcnow_iso(), script_id),
        )
    return sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )


def add_script_scene(
    script_id: int, after_order_no: int | None = None, instruction: str = ""
) -> dict[str, Any]:
    """Insert a fresh editable scene (with optional AI draft) into an existing script."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    existing = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    insert_pos = (
        min(len(existing) + 1, max(1, after_order_no + 1))
        if after_order_no is not None
        else len(existing) + 1
    )
    lang = "en" if script["language"] == "en" else "bn"
    genre = str(script.get("genre") or "tech")

    draft = SceneDraft(
        order_no=insert_pos,
        duration_sec=5.0,
        narration_text=(
            f"এবার গল্পের এই নতুন অংশে আসুন দেখি কী ঘটল — {instruction or script['title']}!"
            if lang == "bn"
            else f"Here is the next key turn in {instruction or script['title']}!"
        ),
        on_screen_headline="নতুন মোড় ও দৃশ্য" if lang == "bn" else "NEXT KEY BEAT",
        on_screen_subtext=smart_truncate(instruction or script["title"], 90),
        template_type="news_headline_card" if genre == "story" else "metric_counter_card",
        visual_prompt=f"cinematic atmospheric {genre} dark lighting dramatic close up",
        use_broll=False,
        motion="zoom_in_slow",
    )

    if ai_router.has_gemini():
        lang_txt = "natural conversational Bangladeshi Bangla (bn-BD)" if lang == "bn" else "crisp English"
        prompt = (
            f"Create 1 strong vertical Reel scene to insert at position #{insert_pos} inside an existing {genre} reel.\n"
            f"Script Title: {script['title']}\n"
            f"Language: {lang_txt}\n"
            f"User Goal / Instruction: {instruction or 'Add an engaging extra beat that elevates the flow'}\n"
            f"Return SceneDraft JSON with order_no={insert_pos}, expressive narration_text (<= 22 words), punchy headline, and clean visual_prompt."
        )
        try:
            draft = ai_router.gemini_structured(
                prompt=prompt, schema_cls=SceneDraft, model=get_model("fast")
            )
            draft.order_no = insert_pos
        except Exception:
            pass

    with sqlite_store.write_conn() as conn:
        conn.execute(
            "UPDATE scenes SET order_no = -(order_no + 1) WHERE script_id = ? AND order_no >= ?",
            (script_id, insert_pos),
        )
        conn.execute(
            "UPDATE scenes SET order_no = -order_no WHERE script_id = ? AND order_no < 0",
            (script_id,),
        )
        cur = conn.execute(
            """
            INSERT INTO scenes (
                script_id, order_no, narration_text, on_screen_headline,
                on_screen_subtext, visual_prompt, template_type, motion,
                emotion, use_broll, duration_sec
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                script_id,
                insert_pos,
                draft.narration_text,
                smart_truncate(draft.on_screen_headline, 72),
                smart_truncate(draft.on_screen_subtext, 140),
                draft.visual_prompt,
                draft.template_type,
                draft.motion,
                draft.emotion,
                1 if draft.use_broll else 0,
                draft.duration_sec,
            ),
        )
        new_id = int(cur.lastrowid or 0)
    _renumber_scenes(script_id)
    return sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (new_id,)) or {}


def move_script_scene(
    script_id: int, scene_id: int, direction: Literal["up", "down"]
) -> list[dict[str, Any]]:
    """Swap a scene with its previous/next neighbor cleanly."""
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC, id ASC", (script_id,)
    )
    idx = next((i for i, s in enumerate(scenes) if int(s["id"]) == scene_id), -1)
    if idx == -1:
        raise ValueError("Scene not found")
    target_idx = idx - 1 if direction == "up" else idx + 1
    if 0 <= target_idx < len(scenes):
        a, b = scenes[idx], scenes[target_idx]
        with sqlite_store.write_conn() as conn:
            conn.execute("UPDATE scenes SET order_no = -9999 WHERE id = ?", (int(a["id"]),))
            conn.execute("UPDATE scenes SET order_no = ? WHERE id = ?", (int(a["order_no"]), int(b["id"])))
            conn.execute("UPDATE scenes SET order_no = ? WHERE id = ?", (int(b["order_no"]), int(a["id"])))
    return _renumber_scenes(script_id)


def delete_script_scene(script_id: int, scene_id: int) -> list[dict[str, Any]]:
    """Delete an unwanted scene (keeping at least 2 scenes) and renumber."""
    scenes = sqlite_store.query_all(
        "SELECT id FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    if len(scenes) <= 2:
        raise ValueError("At least 2 scenes are required for a valid Reel.")
    sqlite_store.execute(
        "DELETE FROM scenes WHERE id = ? AND script_id = ?", (scene_id, script_id)
    )
    return _renumber_scenes(script_id)


def ai_rewrite_scene(scene_id: int, instruction: str = "") -> dict[str, Any]:
    """Use Gemini (with clean offline fallback) to rewrite & upgrade an individual scene."""
    scene = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,))
    if not scene:
        raise ValueError(f"Scene {scene_id} not found")
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (int(scene["script_id"]),))
    if not script:
        raise ValueError("Parent script not found")

    order_no = int(scene["order_no"])
    lang = "en" if script["language"] == "en" else "bn"
    genre = str(script.get("genre") or "tech")
    neighbors = sqlite_store.query_all(
        "SELECT order_no, narration_text, template_type FROM scenes WHERE script_id = ? ORDER BY order_no ASC",
        (int(script["id"]),),
    )
    context_lines = "\n".join(
        f"Scene {n['order_no']} ({n['template_type']}): {n['narration_text']}" for n in neighbors
    )

    draft = SceneDraft(
        order_no=order_no,
        duration_sec=float(scene["duration_sec"]),
        narration_text=str(scene["narration_text"]),
        on_screen_headline=str(scene["on_screen_headline"]) or ("উন্নত দৃশ্য" if lang == "bn" else "UPGRADED SCENE"),
        on_screen_subtext=str(scene["on_screen_subtext"]),
        template_type=scene["template_type"],
        visual_prompt=str(scene["visual_prompt"]),
        use_broll=bool(scene["use_broll"]),
        motion=scene["motion"],
        emotion=scene.get("emotion") or "neutral",
    )

    if ai_router.has_gemini():
        lang_guide = (
            "Natural spoken Bangladeshi Bangla (bn-BD), punchy and human-like without stiff translation tone."
            if lang == "bn"
            else "Punchy conversational creator English."
        )
        goal = instruction.strip() or (
            "Elevate hook energy, make narration crisp & expressive, pick the ideal visual template & motion, and write a vivid watermark-free visual_prompt."
        )
        prompt = (
            f"Upgrade Scene #{order_no} of this {genre} vertical Reel.\n"
            f"Title: {script['title']}\n"
            f"Current Full Storyboard:\n{context_lines}\n\n"
            f"Target Scene Currently:\n"
            f"- template: {scene['template_type']}, motion: {scene['motion']}\n"
            f"- headline: {scene['on_screen_headline']}\n"
            f"- subtext: {scene['on_screen_subtext']}\n"
            f"- narration: {scene['narration_text']}\n\n"
            f"User Upgrade Instruction: {goal}\n"
            f"Language Rule: {lang_guide}\n"
            f"Return improved SceneDraft JSON with order_no={order_no}."
        )
        try:
            draft = ai_router.gemini_structured(
                prompt=prompt, schema_cls=SceneDraft, model=get_model("fast")
            )
            draft.order_no = order_no
        except Exception:
            pass
    else:
        if instruction.strip():
            draft.on_screen_subtext = smart_truncate(instruction.strip(), 110)

    sqlite_store.execute(
        """
        UPDATE scenes
        SET narration_text = ?,
            on_screen_headline = ?,
            on_screen_subtext = ?,
            visual_prompt = ?,
            template_type = ?,
            motion = ?,
            emotion = ?,
            use_broll = ?,
            duration_sec = ?,
            audio_path = ''
        WHERE id = ?
        """,
        (
            draft.narration_text,
            smart_truncate(draft.on_screen_headline, 72),
            smart_truncate(draft.on_screen_subtext, 140),
            draft.visual_prompt,
            draft.template_type,
            draft.motion,
            draft.emotion,
            1 if draft.use_broll else 0,
            draft.duration_sec,
            scene_id,
        ),
    )
    sqlite_store.execute(
        "UPDATE scripts SET updated_at = ? WHERE id = ?", (utcnow_iso(), int(script["id"]))
    )
    return sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,)) or {}


def ai_auto_perfect_script(script_id: int) -> dict[str, Any]:
    """Use Gemini to polish hook, titles, visual variety, and all scene narrations of an existing script."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    lang: Literal["bn", "en"] = "en" if script["language"] == "en" else "bn"
    genre = str(script.get("genre") or "tech")

    current_summary = "\n".join(
        f"{s['order_no']}. [{s['template_type']}] {s['on_screen_headline']} | {s['narration_text']}"
        for s in scenes
    )
    target_count = max(4, min(12 if str(script.get("visual_style") or "") == "deep_dive_long" else 8, len(scenes) or 6))

    from agent.script_doctor import human_spoken_rules_block

    upgraded: GeneratedScript | None = None
    has_product = bool(script.get("product_id"))
    if ai_router.has_gemini():
        lang_txt = (
            "Authentic Bangladeshi Bangla spoken creator style (warm, crisp Dhaka Bangla, zero robotic clichés, exact English tech words only where natural)."
            if lang == "bn"
            else "Crisp, high-retention creator English."
        )
        promo_rule = (
            "4. Vary templates across scenes (hook_title_card, product_showcase_card, comparison_split_card, metric_counter_card, cta_outro_card) while preserving the product offer & comment CTA."
            if has_product
            else f"4. Vary templates across scenes (hook_title_card, news_headline_card, comparison_split_card, {'code_diff_card, metric_counter_card, ' if genre != 'story' else ''}cta_outro_card) and mix motions; NEVER use product_showcase_card or say 'Order Now'."
        )
        prompt = (
            f"Auto-perfect this existing {target_count}-scene {genre} Reel for maximum viewer retention, concrete helpfulness, and natural human flow.\n"
            f"{human_spoken_rules_block(lang)}\n"
            f"Current Title: {script['title']}\n"
            f"Current Hook: {script['hook']}\n"
            f"Current Scenes:\n{current_summary}\n\n"
            f"Rules:\n"
            f"1. Preserve the core topic/storyline cleanly while replacing vague hype with concrete facts, BUT/THEREFORE tension, and natural human cadence.\n"
            f"2. Language: {lang_txt}\n"
            f"3. Return strictly {target_count} scenes. Scene 1 must be hook_title_card (use_broll=false); final scene must be cta_outro_card.\n"
            f"{promo_rule}\n"
            f"5. NEVER write internal template names (`hook_title_card`, etc.) inside on_screen_headline or on_screen_subtext.\n"
            f"6. Ensure every scene's narration_text ends cleanly with proper punctuation and natural pause cadence for TTS.\n"
        )
        try:
            upgraded = ai_router.gemini_structured(
                prompt=prompt, schema_cls=GeneratedScript, model=get_model("script")
            )
            upgraded = _enforce_safety_constraints(
                upgraded, has_product=has_product
            )
        except Exception:
            upgraded = None

    if upgraded is not None:
        now = utcnow_iso()
        with sqlite_store.write_conn() as conn:
            conn.execute(
                """
                UPDATE scripts
                SET title = ?, hook = ?, seo_description = ?, hashtags_json = ?,
                    body_json = ?, scene_count = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    upgraded.title,
                    upgraded.hook,
                    upgraded.seo_description,
                    json.dumps(upgraded.hashtags, ensure_ascii=False),
                    upgraded.model_dump_json(),
                    len(upgraded.scenes),
                    now,
                    script_id,
                ),
            )
            conn.execute("DELETE FROM scenes WHERE script_id = ?", (script_id,))
            for scene in upgraded.scenes:
                conn.execute(
                    """
                    INSERT INTO scenes (
                        script_id, order_no, narration_text, on_screen_headline,
                        on_screen_subtext, visual_prompt, template_type, motion,
                        emotion, use_broll, duration_sec
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        script_id,
                        scene.order_no,
                        scene.narration_text,
                        scene.on_screen_headline,
                        scene.on_screen_subtext,
                        scene.visual_prompt,
                        scene.template_type,
                        scene.motion,
                        scene.emotion,
                        1 if scene.use_broll else 0,
                        scene.duration_sec,
                    ),
                )
    return {
        "script_id": script_id,
        "upgraded": upgraded is not None,
        "scene_count": len(upgraded.scenes) if upgraded else len(scenes),
    }


FRAMEWORK_PROMPTS: dict[str, tuple[str, str]] = {
    "problem_agitate_solve": (
        "এখনো কি এই সমস্যায় ভুগছেন?",
        "Start with a relatable daily pain point in the first 2 seconds, agitate why old fixes fail, then show the instant solution.",
    ),
    "curiosity_secret": (
        "৯০% মানুষই এটা জানে না!",
        "Open with an irresistible curiosity gap or hidden trick so viewers stay until the reveal.",
    ),
    "price_offer_shock": (
        "বিশ্বাস করবেন না এই দাম!",
        "Lead immediately with unbelievable value, offer price comparison, and limited-time urgency.",
    ),
    "before_after": (
        "আগে বনাম এখন — পার্থক্য দেখুন!",
        "Contrast the messy before-state against the dramatic after-result right in frame 1.",
    ),
    "social_proof_viral": (
        "ফেসবুকে ঝড় তোলা সেই জিনিস!",
        "Leverage viral social proof and why thousands are ordering or talking about this right now.",
    ),
    "mistake_warning": (
        "এই ভুলটা একদমই করবেন না!",
        "Trigger loss-aversion warning in the opening 2 seconds before showing the smart alternative.",
    ),
}


def _segments_text_for_range(
    segments: list[dict[str, Any]], start_sec: float, end_sec: float, fallback_text: str
) -> str:
    """Collect spoken lines overlapping [start_sec, end_sec] from timestamped transcript."""
    matched = [
        str(s.get("text") or "").strip()
        for s in segments
        if float(s.get("end", 0.0)) >= start_sec and float(s.get("start", 0.0)) <= end_sec
    ]
    joined = " ".join(m for m in matched if m).strip()
    return smart_truncate(joined or fallback_text, 220)


def generate_scripts_from_ingest(
    ingest_id: int,
    mode: RemixMode = "pro_video_edit",
    hook_framework: HookFramework = "auto",
    framing_mode: FramingMode = "auto_fill",
    audio_mix_mode: AudioMixMode = "source_original",
    product_id: int | None = None,
    language: Literal["bn", "en"] = "bn",
    generate_ab_variants: int = 1,
    moment_index: int = 0,
    scene_count: int = 4,
    use_gemini_omni: bool = False,
    trim_silence: bool = True,
    enhance_quality: bool = True,
    pace_speed: float = 1.04,
    include_cta_outro: bool = True,
    burn_captions: bool | None = None,
) -> list[dict[str, Any]]:
    """Create 1..3 viral Facebook Reels from an analyzed YouTube/Facebook video or local upload."""
    ingest = sqlite_store.query_one("SELECT * FROM source_ingests WHERE id = ?", (ingest_id,))
    if not ingest:
        raise ValueError(f"Ingest #{ingest_id} not found")

    moments = json.loads(ingest.get("viral_moments_json") or "[]")
    meta = json.loads(ingest.get("analysis_json") or "{}")
    transcript_segments = json.loads(ingest.get("transcript_segments_json") or "[]")
    dur_total = max(6.0, float(ingest.get("duration_sec") or 20.0))
    if not moments:
        moments = [
            {
                "start_sec": 0.0,
                "end_sec": min(14.0, dur_total),
                "viral_score": 85.0,
                "hook_type": "Opening Highlight",
                "focus_x_pct": 50.0,
                "why_it_hooks": "Primary feature highlight.",
                "suggested_hook_bn": f"দেখুন আসল চমক — {str(ingest.get('title') or '')[:42]}",
                "suggested_hook_en": f"Wait until you see this — {str(ingest.get('title') or '')[:45]}",
            }
        ]

    chosen = moments[min(moment_index, len(moments) - 1)]
    has_voice = bool(meta.get("has_voice", bool(str(ingest.get("transcript_text") or "").strip())))
    has_audio_stream = bool(meta.get("has_audio_stream", True))
    effective_audio_mix: AudioMixMode = audio_mix_mode
    if not has_voice and effective_audio_mix == "source_original":
        effective_audio_mix = "tts_only"
    elif not has_audio_stream and effective_audio_mix != "tts_only":
        effective_audio_mix = "tts_only"

    # Skip adding extra captions whenever source video already has burned-in subtitles
    if burn_captions is not None:
        eff_burn_captions = 1 if burn_captions else 0
    elif bool(meta.get("has_burned_captions", False)):
        eff_burn_captions = 0
    else:
        eff_burn_captions = 1

    prod = (
        sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (product_id,))
        if product_id is not None
        else None
    )

    base_fw = (
        str(meta.get("recommended_framework") or "curiosity_secret")
        if hook_framework == "auto"
        else hook_framework
    )
    variant_frameworks = [base_fw]
    if generate_ab_variants > 1:
        alt_pool = [
            fw
            for fw in ("curiosity_secret", "price_offer_shock", "problem_agitate_solve", "mistake_warning")
            if fw != base_fw
        ]
        variant_frameworks.extend(alt_pool[: generate_ab_variants - 1])

    raw_src = str(ingest.get("local_video_path") or "").strip()
    source_video = Path(raw_src) if raw_src else None
    clip_dir = settings.out_dir / "ingests" / f"ingest_{ingest_id}" / "clips"
    clip_dir.mkdir(parents=True, exist_ok=True)

    # --- PRO VIDEO EDITOR MODE: Same video, same real voice (mastered), best-part viral hook first + smart cuts ---
    if mode == "pro_video_edit" and source_video is not None and source_video.is_file():
        m_st = max(0.0, float(chosen.get("start_sec") or 0.0))
        m_en = min(dur_total, max(m_st + 4.0, float(chosen.get("end_sec") or min(dur_total, m_st + 12.0))))
        focus_x = float(chosen.get("focus_x_pct") or 50.0)

        # Build jump-cut timeline: put the best viral hook segment FIRST (4-10s), then remaining body parts cleanly
        hook_end = min(m_en, m_st + 9.0)
        timeline_ranges: list[tuple[float, float, str]] = [(m_st, hook_end, "viral_hook")]
        if m_en - hook_end >= 2.5:
            timeline_ranges.append((hook_end, m_en, "body_highlight"))
        if m_st >= 3.0:
            timeline_ranges.append((0.0, min(m_st, 16.0), "context"))
        if dur_total - m_en >= 3.0:
            timeline_ranges.append((m_en, min(dur_total, m_en + 18.0), "demo_wrap"))

        # Cap total selected source footage around 48s so final reel stays <= 56s even with optional CTA
        trimmed_ranges: list[tuple[float, float, str]] = []
        acc = 0.0
        for s_t, e_t, role in timeline_ranges:
            seg_len = e_t - s_t
            if seg_len < 2.0 or acc >= 46.0:
                continue
            if acc + seg_len > 48.0:
                e_t = s_t + (48.0 - acc)
            trimmed_ranges.append((round(s_t, 2), round(e_t, 2), role))
            acc += e_t - s_t

        pro_clips: list[tuple[Path, float, float, float, str]] = []
        for idx, (s_seg, e_seg, role) in enumerate(trimmed_ranges, start=1):
            out_clip = clip_dir / f"pro_m{moment_index}_{framing_mode}_p{idx}.mp4"
            extract_reframed_clip(
                source_video=source_video,
                start_sec=s_seg,
                end_sec=e_seg,
                out_mp4=out_clip,
                framing_mode=framing_mode,
                focus_x_pct=focus_x,
                keep_audio=True,
                trim_silence=trim_silence,
                enhance_quality=enhance_quality,
                pace_speed=pace_speed,
                master_voice=True,
            )
            c_info = probe_video_info(out_clip)
            actual_dur = max(2.0, min(19.5, float(c_info.get("duration") or (e_seg - s_seg))))
            pro_clips.append((out_clip, s_seg, e_seg, actual_dur, role))

        created_pro: list[dict[str, Any]] = []
        prod_name = prod["name"] if prod else smart_truncate(str(ingest["title"]), 55)
        kw = prod["cta_keyword"] if prod else (get_default_cta_keyword() or "DAM")
        shop_name = get_shop_name()
        shop_url = get_shop_url()
        shop_hashtags = parse_hashtags(get_default_hashtags())[:5] or ["#Reels", "#Viral", "#Bangladesh", "#Offer"]
        offer_badge = (
            f"অফার মূল্য {prod['offer_price']} {prod['currency']}"
            if prod and prod.get("offer_price") and language == "bn"
            else (
                f"Offer: {prod['offer_price']} {prod['currency']}"
                if prod and prod.get("offer_price")
                else shop_name
            )
        )

        for fw in variant_frameworks:
            fw_lead, _ = FRAMEWORK_PROMPTS.get(fw, ("দেখুন সেরা অংশ!", "Viral hook"))
            hook_headline = (
                chosen.get("suggested_hook_bn") or fw_lead
                if language == "bn"
                else chosen.get("suggested_hook_en") or "Wait until you see this!"
            )
            scenes_list: list[SceneDraft] = []
            extras_map: dict[int, dict[str, Any]] = {}

            for idx, (c_path, s_seg, e_seg, actual_dur, _role) in enumerate(pro_clips, start=1):
                spoken_line = _segments_text_for_range(
                    transcript_segments,
                    s_seg,
                    e_seg,
                    str(meta.get("summary") or ingest["title"]),
                )
                scenes_list.append(
                    SceneDraft(
                        order_no=idx,
                        duration_sec=round(actual_dur, 2),
                        narration_text=spoken_line if len(spoken_line) >= 5 else prod_name,
                        on_screen_headline=smart_truncate(
                            hook_headline if idx == 1 else prod_name, 62
                        ),
                        on_screen_subtext=smart_truncate(
                            offer_badge if idx == 1 else (chosen.get("hook_type") or ""), 95
                        ),
                        template_type="viral_hook_pill",
                        visual_prompt="clean enhanced real video clip",
                        use_broll=False,
                        motion="static_clean",
                        emotion="excited" if idx == 1 else "neutral",
                    )
                )
                extras_map[idx] = {
                    "source_clip_path": str(c_path),
                    "source_start_sec": s_seg,
                    "source_end_sec": e_seg,
                    "framing_mode": framing_mode,
                    "focus_x_pct": focus_x,
                    "audio_mix_mode": effective_audio_mix,
                    "license_type": "pro_edited_source_clip",
                    "source_url": str(ingest["source_url"]),
                }

            if include_cta_outro and len(scenes_list) < 7:
                cta_idx = len(scenes_list) + 1
                scenes_list.append(
                    SceneDraft(
                        order_no=cta_idx,
                        duration_sec=3.0,
                        narration_text=(
                            f"অর্ডার করতে কমেন্টে '{kw}' লিখুন অথবা ভিজিট করুন {shop_url or shop_name}"
                            if language == "bn"
                            else f"Comment '{kw}' or visit {shop_url or shop_name} to order now!"
                        ),
                        on_screen_headline="এখনই অর্ডার করুন!" if language == "bn" else "ORDER NOW",
                        on_screen_subtext=f"{offer_badge} • কমেন্টে '{kw}' লিখুন" if language == "bn" else f"{offer_badge} • Comment '{kw}'",
                        template_type="cta_outro_card",
                        visual_prompt="minimalist dark ecommerce cta card",
                        use_broll=False,
                        motion="static_clean",
                        emotion="excited",
                    )
                )

            script_obj = GeneratedScript(
                title=f"{smart_truncate(prod_name, 65)} — Pro Edit",
                language=language,
                hook=smart_truncate(hook_headline, 140),
                seo_description=(
                    f"{prod_name}\n\n{offer_badge}\n\n{' '.join(shop_hashtags)}"
                ),
                hashtags=shop_hashtags,
                scenes=scenes_list[:8],
            )
            persisted = _persist_script(
                topic_id=None,
                script=script_obj,
                genre="news" if prod else "tech",
                provider="pro_video_editor",
                product_id=product_id,
                source_ingest_id=ingest_id,
                hook_framework=fw,
                source_mode="pro_video_edit",
                scene_extras=extras_map,
                burn_captions=eff_burn_captions,
            )
            created_pro.append(persisted)

        return created_pro

    # Extract 2 contiguous sub-clips from the winning viral moment when remixing footage
    extracted_clips: list[tuple[Path, float, float]] = []
    if mode in {"hybrid_hook_clip", "best_part_remix"} and source_video is not None and source_video.is_file():
        st = float(chosen.get("start_sec") or 0.0)
        en = float(chosen.get("end_sec") or (st + 12.0))
        mid = round(st + (en - st) * 0.48, 2)
        focus_x = float(chosen.get("focus_x_pct") or 50.0)

        for idx, (s_seg, e_seg) in enumerate([(st, mid), (mid, en)], start=1):
            out_clip = clip_dir / f"m{moment_index}_{framing_mode}_part{idx}.mp4"
            if not out_clip.exists():
                extract_reframed_clip(
                    source_video=source_video,
                    start_sec=s_seg,
                    end_sec=e_seg,
                    out_mp4=out_clip,
                    framing_mode=framing_mode,
                    focus_x_pct=focus_x,
                    keep_audio=True,
                )
            extracted_clips.append((out_clip, s_seg, e_seg))

    prod_desc = ""
    if prod:
        benefits_list = json.loads(prod.get("benefits_json") or "[]")
        prod_desc = (
            f"\nE-Commerce Product Offer:\n"
            f"- Product: {prod['name']} ({prod['category']})\n"
            f"- Regular Price: {prod['regular_price']} {prod['currency']}, Offer Price: {prod['offer_price']} {prod['currency']}\n"
            f"- Key Benefits: {', '.join(benefits_list)}\n"
            f"- Comment CTA Keyword: {prod['cta_keyword']}\n"
        )

    created: list[dict[str, Any]] = []
    for v_idx, fw in enumerate(variant_frameworks, start=1):
        fw_bn_lead, fw_guide = FRAMEWORK_PROMPTS.get(
            fw, ("৯০% মানুষ এটা জানে না!", "Open with a sharp scroll-stopping hook.")
        )
        scene_target = max(4, min(8, scene_count))
        banner_tpl: str = (
            "split_reaction_hook" if framing_mode == "split_stack" else "viral_hook_banner"
        )

        lang_txt = (
            "Natural spoken Bangladeshi Dhaka Bangla (bn-BD), conversational e-commerce creator style. "
            "Keep English brand/tech words as spaced uppercase or clean Bangla."
            if language == "bn"
            else "Punchy high-converting conversational creator English."
        )
        prompt = (
            f"Create a {scene_target}-scene Facebook Reels viral hook storyboard (variant #{v_idx}, strictly 28-48 seconds total).\n"
            f"Source Platform: {ingest['platform']} | Title: {ingest['title']}\n"
            f"Voice Track: {'Has spoken narration' if has_voice else 'SILENT / MUSIC-ONLY VISUAL VIDEO — write rich natural voiceover describing what is shown on screen!'}\n"
            f"Summary: {meta.get('summary') or str(ingest.get('transcript_text') or '')[:1400]}\n"
            f"Key Details: {json.dumps(meta.get('key_details') or [], ensure_ascii=False)}\n"
            f"Winning Viral Moment ({chosen.get('start_sec')}s - {chosen.get('end_sec')}s): {chosen.get('why_it_hooks')}\n"
            f"Hook Framework ({fw}): {fw_guide}\n"
            f"{prod_desc}\n"
            f"Rules:\n"
            f"1. {lang_txt}\n"
            f"2. Scene 1 MUST be a 3-second scroll-stopping hook using template_type='hook_title_card' (or '{banner_tpl}') and emotion='excited'.\n"
            f"3. Middle scenes should explain/demonstrate the best part clearly and build urgency.\n"
            f"4. {'Include one product_showcase_card scene highlighting the offer price & benefits.' if prod else 'Include one metric_counter_card or comparison_split_card scene.'}\n"
            f"5. Final scene MUST be cta_outro_card telling viewers to comment '{prod['cta_keyword'] if prod else 'LINK'}' or message for order/details.\n"
            f"6. Include #Reels #Bangladesh #Viral in seo_description (WITHOUT external URLs inside the caption — links go in First Comment!).\n"
        )

        used_provider = "fallback_ingest"
        script_obj: GeneratedScript | None = None
        if ai_router.has_gemini():
            try:
                script_obj = ai_router.gemini_structured(
                    prompt=prompt,
                    schema_cls=GeneratedScript,
                    model=get_model("script"),
                )
                used_provider = get_model("script")
            except Exception:
                script_obj = None

        if script_obj is None:
            hook_line = (
                chosen.get("suggested_hook_bn") or f"{fw_bn_lead} {smart_truncate(str(ingest['title']), 42)}"
                if language == "bn"
                else chosen.get("suggested_hook_en") or f"Stop scrolling — {smart_truncate(str(ingest['title']), 46)}"
            )
            kw = prod["cta_keyword"] if prod else "LINK"
            prod_name = prod["name"] if prod else smart_truncate(str(ingest["title"]), 50)
            offer_txt = (
                f"অফার মূল্য মাত্র {prod['offer_price']} {prod['currency']}"
                if prod and prod.get("offer_price") and language == "bn"
                else (
                    f"Special Offer: {prod['offer_price']} {prod['currency']}"
                    if prod and prod.get("offer_price")
                    else smart_truncate(str(meta.get("summary") or ingest["title"]), 100)
                )
            )
            scenes = [
                SceneDraft(
                    order_no=1,
                    duration_sec=3.6,
                    narration_text=hook_line,
                    on_screen_headline=smart_truncate(fw_bn_lead if language == "bn" else "STOP SCROLLING!", 60),
                    on_screen_subtext=smart_truncate(prod_name, 100),
                    template_type="hook_title_card",
                    visual_prompt="dramatic studio product spotlight dark obsidian",
                    use_broll=False,
                    motion="zoom_in_fast",
                    emotion="excited",
                ),
                SceneDraft(
                    order_no=2,
                    duration_sec=6.2,
                    narration_text=(
                        f"এই ক্লিপের সেরা অংশটা দেখুন — {smart_truncate(str(meta.get('summary') or ingest['title']), 95)}।"
                        if language == "bn"
                        else f"Watch this exact moment — {smart_truncate(str(meta.get('summary') or ingest['title']), 95)}."
                    ),
                    on_screen_headline="আসল প্রমাণ দেখুন" if language == "bn" else "WATCH THE PROOF",
                    on_screen_subtext=smart_truncate(str(chosen.get("why_it_hooks") or ""), 110),
                    template_type=banner_tpl,  # type: ignore[arg-type]
                    visual_prompt="product demonstration close up high contrast",
                    use_broll=(mode == "ai_original"),
                    motion="zoom_in_slow",
                    emotion="excited",
                ),
                SceneDraft(
                    order_no=3,
                    duration_sec=6.0,
                    narration_text=(
                        "কেন সবাই এটা খুঁজছে? কারণ এর পারফরম্যান্স আর কোয়ালিটি সত্যিই দারুণ।"
                        if language == "bn"
                        else "Here is why everyone is sharing this right now."
                    ),
                    on_screen_headline="মূল সুবিধাগুলো" if language == "bn" else "WHY IT GOES VIRAL",
                    on_screen_subtext=offer_txt,
                    template_type="product_showcase_card" if prod else banner_tpl,  # type: ignore[arg-type]
                    visual_prompt="clean ecommerce showcase dark modern backdrop",
                    use_broll=False,
                    motion="pulse_glow",
                    emotion="warm",
                ),
                SceneDraft(
                    order_no=4,
                    duration_sec=4.2,
                    narration_text=(
                        f"অর্ডার করতে বা দাম জানতে এখনই কমেন্টে '{kw}' লিখুন অথবা ইনবক্স করুন!"
                        if language == "bn"
                        else f"Comment '{kw}' below or message us to grab yours before stock runs out!"
                    ),
                    on_screen_headline="এখনই অর্ডার করুন!" if language == "bn" else "GRAB YOURS NOW",
                    on_screen_subtext=f"কমেন্টে '{kw}' লিখুন • First Comment-এ লিংক" if language == "bn" else f"Comment '{kw}' • Link in First Comment",
                    template_type="cta_outro_card",
                    visual_prompt="minimalist studio cta card",
                    use_broll=False,
                    motion="static_clean",
                    emotion="excited",
                ),
            ]
            script_obj = GeneratedScript(
                title=f"{smart_truncate(prod_name, 65)} ({fw})",
                language=language,
                hook=hook_line,
                seo_description=f"{prod_name}\n\n{offer_txt}\n\n#Reels #FacebookReels #Viral #Bangladesh #Shorts",
                hashtags=["#Reels", "#FacebookReels", "#Viral", "#Bangladesh", "#Offer"],
                scenes=scenes,
            )

        script_obj = _enforce_safety_constraints(script_obj)
        scene_extras: dict[int, dict[str, Any]] = {}

        # Optional Gemini Omni 1.2 Flash 4s pattern-interrupt opener on Scene 1
        omni_enabled = use_gemini_omni or (
            get_runtime_setting(
                "ENABLE_GEMINI_OMNI", "true" if settings.enable_gemini_omni else "false"
            ).lower()
            in {"1", "true", "yes"}
        )
        if omni_enabled and ai_router.has_gemini():
            omni_clip = clip_dir / f"omni_hook_v{v_idx}.mp4"
            try:
                if not omni_clip.exists():
                    ai_router.gemini_generate_video_clip(
                        prompt=f"Vertical 9:16 ultra-engaging scroll-stopping product hook shot, {script_obj.scenes[0].visual_prompt}, dramatic lighting, no text",
                        out_mp4=omni_clip,
                        duration_sec=4,
                        aspect_ratio="9:16",
                    )
                scene_extras[1] = {
                    "source_clip_path": str(omni_clip),
                    "framing_mode": framing_mode,
                    "audio_mix_mode": "tts_only",
                    "license_type": "gemini_omni_generated",
                    "source_url": f"gemini://{get_model('video')}",
                }
            except Exception:
                pass

        # Attach extracted & reframed video clips to middle scenes
        if mode in {"hybrid_hook_clip", "best_part_remix"} and extracted_clips:
            target_orders = [2, 3] if mode == "hybrid_hook_clip" else [1, 2]
            for clip_idx, order_no in enumerate(target_orders):
                if order_no <= len(script_obj.scenes) and clip_idx < len(extracted_clips):
                    c_path, s_sec, e_sec = extracted_clips[clip_idx]
                    # Override template to HUD-friendly overlay when real video plays behind it
                    if script_obj.scenes[order_no - 1].template_type not in {"product_showcase_card", "cta_outro_card"}:
                        script_obj.scenes[order_no - 1].template_type = banner_tpl  # type: ignore[assignment]
                    scene_extras[order_no] = {
                        "source_clip_path": str(c_path),
                        "source_start_sec": s_sec,
                        "source_end_sec": e_sec,
                        "framing_mode": framing_mode,
                        "focus_x_pct": float(chosen.get("focus_x_pct") or 50.0),
                        "audio_mix_mode": effective_audio_mix,
                        "license_type": "transformed_editorial_remix",
                        "source_url": str(ingest["source_url"]),
                    }

        persisted = _persist_script(
            topic_id=None,
            script=script_obj,
            genre="tech" if not prod else "news",
            provider=used_provider,
            product_id=product_id,
            source_ingest_id=ingest_id,
            hook_framework=fw,
            source_mode=mode,
            scene_extras=scene_extras,
            burn_captions=eff_burn_captions,
        )
        created.append(persisted)

    return created
