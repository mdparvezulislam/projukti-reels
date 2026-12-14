"""Script & multi-scene storyboard generator using Gemini 4 Hydrogen structured JSON output."""

from __future__ import annotations

import json
from typing import Any, Literal

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.models import GeneratedScript, SceneDraft


def smart_truncate(text: str, max_len: int) -> str:
    """Truncate text cleanly at a word boundary without cutting words in half."""
    clean = " ".join(text.split()).strip()
    if len(clean) <= max_len:
        return clean
    sliced = clean[: max_len - 1]
    if " " in sliced:
        sliced = sliced.rsplit(" ", 1)[0]
    return f"{sliced.rstrip(' ,.-')}…"


def _fallback_script(topic: dict[str, Any], language: Literal["bn", "en"]) -> GeneratedScript:
    """6-scene cinematic storyboard fallback when Gemini API key is not configured yet."""
    title_clean = smart_truncate(topic["title"], 78)
    angle_clean = smart_truncate(
        topic.get("recommended_angle") or topic["raw_text"], 115
    )

    if language == "bn":
        return GeneratedScript(
            title=f"{smart_truncate(topic['title'], 56)} — নতুন টেক আপডেট! #Shorts",
            language="bn",
            hook=f"আপনি কি জানেন? {smart_truncate(topic['title'], 48)} এখন পুরো কাজের ধরন বদলে দিচ্ছে!",
            seo_description=f"{topic['title']}\n\n#Shorts #TechBangla #AI #ProjuktiReels",
            hashtags=["#Shorts", "#TechBangla", "#AI", "#ProjuktiReels"],
            scenes=[
                SceneDraft(
                    order_no=1,
                    duration_sec=4.5,
                    narration_text="আপনি কি এখনো পুরনো নিয়মে ম্যানুয়ালি কাজ করছেন? টেক দুনিয়ায় আজ দারুণ একটা পরিবর্তন এসেছে!",
                    on_screen_headline="বড় টেক আপডেট ২০২৬",
                    on_screen_subtext=title_clean,
                    template_type="hook_title_card",
                    visual_prompt="cinematic dark tech studio close up glowing monitor",
                    use_broll=False,
                    motion="zoom_in_fast",
                ),
                SceneDraft(
                    order_no=2,
                    duration_sec=5.5,
                    narration_text="নতুন এই সিস্টেমটি ডেভেলপার আর ক্রিয়েটরদের জন্য পুরো ওয়ার্কফ্লো অনেক সহজ করে দিচ্ছে।",
                    on_screen_headline="মূল পরিবর্তন কী?",
                    on_screen_subtext=angle_clean,
                    template_type="news_headline_card",
                    visual_prompt="software developer coding on laptop dark room cinematic",
                    use_broll=True,
                    motion="zoom_in_slow",
                ),
                SceneDraft(
                    order_no=3,
                    duration_sec=5.0,
                    narration_text="মাত্র কয়েক লাইন কোড আর অটোমেশন পাইপলাইন দিয়েই পুরো প্রসেস নিজের মেশিনে চালানো সম্ভব।",
                    on_screen_headline="স্মার্ট অটোমেশন ফ্লো",
                    on_screen_subtext="pipeline.run(\n  voice='natural_bn',\n  render='1080x1920_gpu'\n)",
                    template_type="code_diff_card",
                    visual_prompt="programming code on screen dark mode bokeh",
                    use_broll=False,
                    motion="pan_up",
                ),
                SceneDraft(
                    order_no=4,
                    duration_sec=5.5,
                    narration_text="টেস্ট রেজাল্টে দেখা গেছে, সাধারণ সেটআপের চেয়ে এটি দ্বিগুণেরও বেশি দ্রুত আউটপুট দেয়।",
                    on_screen_headline="স্পিড ও পারফরম্যান্স",
                    on_screen_subtext="২.৪x দ্রুত রেন্ডার • সম্পূর্ণ লোকাল প্রসেসিং",
                    template_type="metric_counter_card",
                    visual_prompt="futuristic server rack lights dark technology",
                    use_broll=False,
                    motion="pulse_glow",
                ),
                SceneDraft(
                    order_no=5,
                    duration_sec=5.0,
                    narration_text="আগে যেখানে ঘণ্টার পর ঘণ্টা সময় লাগত, এখন মিনিটের মধ্যেই প্রফেশনাল কোয়ালিটি রেডি হয়ে যায়।",
                    on_screen_headline="আগের নিয়ম বনাম এখন",
                    on_screen_subtext="অটোমেটেড পাইপলাইন, জিরো ওয়াটারমার্ক এবং কপিরাইট সেফ",
                    template_type="comparison_split_card",
                    visual_prompt="modern tech workspace neon desk setup cinematic",
                    use_broll=True,
                    motion="slide_left",
                ),
                SceneDraft(
                    order_no=6,
                    duration_sec=4.2,
                    narration_text="প্রতিদিন এমন দারুণ সব টেক আপডেট বাংলায় পেতে, এখনই চ্যানেলটি ফলো আর সাবস্ক্রাইব করে রাখুন!",
                    on_screen_headline="আরো টেক টিপস চান?",
                    on_screen_subtext="ফলো ও সাবস্ক্রাইব করুন • Projukti Reels",
                    template_type="cta_outro_card",
                    visual_prompt="minimalist dark tech studio outro",
                    use_broll=False,
                    motion="static_clean",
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
                duration_sec=5.5,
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
                duration_sec=5.0,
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
                duration_sec=5.2,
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
                duration_sec=5.0,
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
                narration_text="Follow and subscribe for daily forty-five second tech breakdowns!",
                on_screen_headline="STAY AHEAD",
                on_screen_subtext="Subscribe • Projukti Reels",
                template_type="cta_outro_card",
                visual_prompt="clean dark tech studio outro",
                use_broll=False,
                motion="static_clean",
            ),
        ],
    )


def _enforce_safety_constraints(script: GeneratedScript) -> GeneratedScript:
    """Enforce <=35% B-roll ratio (2 of 6 scenes), clean truncation, and <=58s Shorts duration."""
    max_broll = max(1, min(2, int(len(script.scenes) * 0.34)))
    broll_count = 0
    total_dur = 0.0
    for idx, scene in enumerate(script.scenes, start=1):
        scene.order_no = idx
        scene.on_screen_headline = smart_truncate(scene.on_screen_headline, 72)
        if scene.template_type != "code_diff_card":
            scene.on_screen_subtext = smart_truncate(scene.on_screen_subtext, 140)
        if idx == 1:
            scene.use_broll = False
        elif scene.use_broll:
            broll_count += 1
            if broll_count > max_broll:
                scene.use_broll = False
        total_dur += scene.duration_sec

    if total_dur > settings.max_reel_seconds:
        ratio = settings.max_reel_seconds / total_dur
        for scene in script.scenes:
            scene.duration_sec = round(max(2.5, scene.duration_sec * ratio), 2)

    if "#Shorts" not in script.seo_description:
        script.seo_description = f"{script.seo_description}\n\n#Shorts"
    return script


def generate_script_for_topic(
    topic_id: int | None = None,
    language: Literal["bn", "en"] | None = None,
) -> dict[str, Any]:
    """Select topic (or best ranked topic), generate multi-scene storyboard, and save to SQLite."""
    lang: Literal["bn", "en"] = language or (
        "en" if get_runtime_setting("DEFAULT_LANGUAGE", settings.default_language) == "en" else "bn"
    )

    if topic_id is not None:
        topic = sqlite_store.query_one("SELECT * FROM topics WHERE id = ?", (topic_id,))
    else:
        topic = sqlite_store.query_one(
            """
            SELECT * FROM topics
            WHERE status IN ('ranked', 'new')
            ORDER BY (viral_score - copyright_risk) DESC, id DESC
            LIMIT 1
            """
        )

    if not topic:
        raise ValueError("No eligible topic found. Run scraper first or provide a topic_id.")

    hot_hooks = [r["phrase"] for r in analytics_db.top_hook_candidates(limit=12)]

    lang_instruction = (
        "Write narration_text like a real, warm Bangladeshi tech storyteller speaking conversationally on camera (bn-BD). "
        "Use natural commas for breathing pauses, avoid stiff robotic textbook Bangla, and keep common tech terms (AI, GPU, API, Mac M1, Cloud) crisp."
        if lang == "bn"
        else "Write conversational, engaging spoken English like a real tech creator on camera, with natural pauses and crisp pacing."
    )

    prompt = (
        f"Create a 40-52 second multi-scene vertical tech Reel/Short storyboard about this topic.\n"
        f"Source: {topic['source']}\n"
        f"Title: {topic['title']}\n"
        f"Context: {topic['raw_text'][:1400]}\n"
        f"Angle: {topic.get('recommended_angle') or 'Practical developer & creator breakdown'}\n"
        f"Trending Hook Signals: {', '.join(hot_hooks)}\n\n"
        f"Rules:\n"
        f"1. {lang_instruction}\n"
        f"2. Original commentary ONLY — never copy third-party scripts verbatim.\n"
        f"3. Exactly 6 dynamic scenes with varied templates (hook_title_card -> news_headline_card -> code_diff_card -> metric_counter_card -> comparison_split_card -> cta_outro_card), total duration 38-52 seconds (strictly under 58s).\n"
        f"4. Scene 1 MUST use template_type='hook_title_card' and use_broll=false.\n"
        f"5. Set use_broll=true on exactly 2 middle scenes (e.g. scenes 2 and 5) so real videography/cinematic B-roll blends behind the card.\n"
        f"6. Final scene MUST use template_type='cta_outro_card'.\n"
        f"7. visual_prompt MUST be vivid cinematic English (e.g. 'developer typing on glowing laptop in dark studio', 'close up server rack fiber optics') with zero logos or watermarks.\n"
    )

    used_provider = "fallback_template"
    if ai_router.has_gemini():
        try:
            script = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=GeneratedScript,
                model=settings.gemini_script_model,
            )
            used_provider = settings.gemini_script_model
        except Exception:
            script = _fallback_script(topic, lang)
    else:
        script = _fallback_script(topic, lang)

    script = _enforce_safety_constraints(script)
    now = utcnow_iso()

    with sqlite_store.write_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO scripts (
                topic_id, title, language, hook, seo_description,
                hashtags_json, body_json, scene_count, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            """,
            (
                topic["id"],
                script.title,
                script.language,
                script.hook,
                script.seo_description,
                json.dumps(script.hashtags, ensure_ascii=False),
                script.model_dump_json(),
                len(script.scenes),
                now,
                now,
            ),
        )
        script_id = int(cur.lastrowid or 0)
        for scene in script.scenes:
            conn.execute(
                """
                INSERT INTO scenes (
                    script_id, order_no, narration_text, on_screen_headline,
                    on_screen_subtext, visual_prompt, template_type, motion,
                    use_broll, duration_sec
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    1 if scene.use_broll else 0,
                    scene.duration_sec,
                ),
            )
        conn.execute("UPDATE topics SET status = 'scripted' WHERE id = ?", (topic["id"],))

    return {
        "script_id": script_id,
        "topic_id": topic["id"],
        "title": script.title,
        "language": script.language,
        "scene_count": len(script.scenes),
        "provider": used_provider,
    }
