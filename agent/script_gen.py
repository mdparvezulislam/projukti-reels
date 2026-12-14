"""Script & multi-scene storyboard generator (Scraped Topics + Custom Stories/Videos)."""

from __future__ import annotations

import json
import uuid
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


def _fallback_story_script(
    title: str, details: str, language: Literal["bn", "en"], scene_count: int = 6
) -> GeneratedScript:
    """Custom story fallback when Gemini API key is unavailable or offline."""
    parts = [p.strip() for p in details.replace("।", ".").split(".") if p.strip()]
    while len(parts) < scene_count:
        parts.append(parts[-1] if parts else title)

    if language == "bn":
        headlines = [
            "গল্পের শুরু",
            "ঘটনার মোড়",
            "চতুর কৌশল",
            "নাটকীয় মুহূর্ত",
            "গল্পের শিক্ষা",
            "পরবর্তী গল্প",
        ]
        templates = [
            "hook_title_card",
            "news_headline_card",
            "code_diff_card",
            "comparison_split_card",
            "metric_counter_card",
            "cta_outro_card",
        ]
        motions = ["zoom_in_fast", "zoom_in_slow", "pan_up", "slide_left", "pulse_glow", "static_clean"]
        scenes = []
        for idx in range(min(scene_count, 6)):
            chunk = smart_truncate(parts[idx], 130)
            nar = (
                f"শুনুন দারুণ এক গল্প, {title}। {chunk}"
                if idx == 0
                else (
                    "এই গল্পের শিক্ষণীয় দিক হলো, বুদ্ধি আর সাহস থাকলে যেকোনো কঠিন পরিস্থিতি জয় করা যায়। এমন আরও গল্প পেতে চ্যানেলটি ফলো করে রাখুন!"
                    if idx == min(scene_count, 6) - 1
                    else chunk
                )
            )
            scenes.append(
                SceneDraft(
                    order_no=idx + 1,
                    duration_sec=4.8,
                    narration_text=nar,
                    on_screen_headline=headlines[idx],
                    on_screen_subtext=smart_truncate(title if idx == 0 else chunk, 120),
                    template_type=templates[idx],  # type: ignore[arg-type]
                    visual_prompt=f"cinematic warm storybook illustration scene {idx + 1}, {title}",
                    use_broll=idx in {1, 4},
                    motion=motions[idx],  # type: ignore[arg-type]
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
        "Turning Point",
        "The Moral",
        "More Stories",
    ]
    templates = [
        "hook_title_card",
        "news_headline_card",
        "code_diff_card",
        "comparison_split_card",
        "metric_counter_card",
        "cta_outro_card",
    ]
    motions = ["zoom_in_fast", "zoom_in_slow", "pan_up", "slide_left", "pulse_glow", "static_clean"]
    scenes = []
    for idx in range(min(scene_count, 6)):
        chunk = smart_truncate(parts[idx], 130)
        nar = (
            f"Here is an unforgettable story: {title}. {chunk}"
            if idx == 0
            else (
                "And that is the heart of the story. Follow and subscribe for more inspiring short stories every day!"
                if idx == min(scene_count, 6) - 1
                else chunk
            )
        )
        scenes.append(
            SceneDraft(
                order_no=idx + 1,
                duration_sec=4.6,
                narration_text=nar,
                on_screen_headline=headlines_en[idx],
                on_screen_subtext=smart_truncate(title if idx == 0 else chunk, 120),
                template_type=templates[idx],  # type: ignore[arg-type]
                visual_prompt=f"cinematic warm storybook illustration scene {idx + 1}, {title}",
                use_broll=idx in {1, 4},
                motion=motions[idx],  # type: ignore[arg-type]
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


def _fallback_script(topic: dict[str, Any], language: Literal["bn", "en"]) -> GeneratedScript:
    """6-scene cinematic storyboard fallback when Gemini API key is not configured yet."""
    title_clean = smart_truncate(topic["title"], 78)
    angle_clean = smart_truncate(topic.get("recommended_angle") or topic["raw_text"], 115)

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
                    duration_sec=4.2,
                    narration_text="ভাই, আপনি কি এখনো পুরনো নিয়মে কাজ করছেন? টেক দুনিয়ায় আজ দারুণ একটা পরিবর্তন এসেছে!",
                    on_screen_headline="বড় টেক আপডেট ২০২৬",
                    on_screen_subtext=title_clean,
                    template_type="hook_title_card",
                    visual_prompt="cinematic dark tech studio close up glowing monitor",
                    use_broll=False,
                    motion="zoom_in_fast",
                ),
                SceneDraft(
                    order_no=2,
                    duration_sec=5.2,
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
                    duration_sec=4.8,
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
                    duration_sec=5.0,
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
                    duration_sec=4.8,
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
                    narration_text="আপনার কাছে এই ফিচারটি কেমন লাগল, কমেন্টে জানান! আর প্রতিদিন এমন টেক আপডেট পেতে চ্যানেলটি ফলো করে রাখুন!",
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
                on_screen_subtext="Subscribe • Projukti Reels",
                template_type="cta_outro_card",
                visual_prompt="clean dark tech studio outro",
                use_broll=False,
                motion="static_clean",
            ),
        ],
    )


def _enforce_safety_constraints(script: GeneratedScript) -> GeneratedScript:
    """Enforce <=35% B-roll ratio, clean truncation, and <=58s Shorts duration."""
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


def _persist_script(
    topic_id: int | None,
    script: GeneratedScript,
    genre: str,
    provider: str,
) -> dict[str, Any]:
    now = utcnow_iso()
    with sqlite_store.write_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO scripts (
                topic_id, title, language, genre, hook, seo_description,
                hashtags_json, body_json, scene_count, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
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
        if topic_id is not None:
            conn.execute("UPDATE topics SET status = 'scripted' WHERE id = ?", (topic_id,))

    return {
        "script_id": script_id,
        "topic_id": topic_id,
        "title": script.title,
        "language": script.language,
        "genre": genre,
        "scene_count": len(script.scenes),
        "provider": provider,
    }


def generate_script_for_topic(
    topic_id: int | None = None,
    language: Literal["bn", "en"] | None = None,
    genre: Literal["tech", "story", "news", "tutorial"] = "tech",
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
        "Write narration_text like a top Bangladeshi tech YouTuber / podcast host (Sohag360 / PC Builder BD conversational vibe). "
        "Start Scene 1 with a punchy 2-3 second curiosity or shock hook (e.g., 'ভাই, এখনো কি পুরনো নিয়মে...', 'মাত্র ১ মিনিটেই পুরো...'). "
        "Use effortless natural Dhaka Bangla — NEVER transliterate heavy jargon like 'পেনিট্রেশন/ভালনারেবিলিটি/পেন্টেসার' into awkward Bangla spelling; instead say natural Bangla phrases like 'সিকিউরিটি পরীক্ষা', 'অ্যাপের দুর্বলতা', 'নিরাপত্তা যাচাই'. "
        "Write acronyms as spaced English uppercase (AI, API, UI, GPU, M1, HTML) so voice synthesis reads every syllable cleanly."
        if lang == "bn"
        else "Write conversational, engaging spoken English like a tech creator podcast host, starting with a 2-second hook and ending with a question CTA."
    )

    prompt = (
        f"Create a 40-52 second multi-scene vertical Reel/Short storyboard about this topic.\n"
        f"Genre: {genre}\n"
        f"Source: {topic['source']}\n"
        f"Title: {topic['title']}\n"
        f"Context: {topic['raw_text'][:1400]}\n"
        f"Angle: {topic.get('recommended_angle') or 'Practical breakdown'}\n"
        f"Trending Hook Signals: {', '.join(hot_hooks)}\n\n"
        f"Rules:\n"
        f"1. {lang_instruction}\n"
        f"2. Original commentary ONLY — never copy third-party scripts verbatim.\n"
        f"3. Exactly 6 dynamic scenes with varied templates (hook_title_card -> news_headline_card -> code_diff_card -> metric_counter_card -> comparison_split_card -> cta_outro_card), total duration 38-52 seconds (strictly under 58s).\n"
        f"4. Scene 1 MUST use template_type='hook_title_card' and use_broll=false.\n"
        f"5. Set use_broll=true on exactly 2 middle scenes (e.g. scenes 2 and 5).\n"
        f"6. Final scene MUST use template_type='cta_outro_card'.\n"
        f"7. Set an appropriate emotion per scene (excited/warm/sad/angry/loud/suspense/neutral) so the narrator rises in energy on hooks/climaxes and warms down on morals.\n"
        f"8. visual_prompt MUST be vivid cinematic English with zero logos or watermarks.\n"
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
    return _persist_script(int(topic["id"]), script, genre, used_provider)


def generate_custom_script(
    title: str,
    details: str = "",
    genre: Literal["tech", "story", "news", "tutorial"] = "story",
    language: Literal["bn", "en"] = "bn",
    scene_count: int = 6,
) -> dict[str, Any]:
    """Generate a custom story or custom-topic reel directly from user-provided details."""
    if len(details.strip()) < 10:
        details = expand_custom_brief(title=title, genre=genre, language=language)["details"]
    topic_url = f"custom://{uuid.uuid4().hex[:12]}"
    topic_id = sqlite_store.execute(
        """
        INSERT INTO topics (source, title, url, raw_text, viral_score, copyright_risk, recommended_angle, status, created_at)
        VALUES ('custom_prompt', ?, ?, ?, 90.0, 5.0, ?, 'ranked', ?)
        """,
        (title[:280], topic_url, details[:4000], f"Custom {genre} reel", utcnow_iso()),
    )

    if genre == "story":
        style_guide = (
            "Tell this as an emotionally engaging, vivid short story in natural Bangladeshi Bangla storytelling cadence "
            "(warm narrator voice, vivid imagery, character dialogue/moments, clear twist, and heartwarming moral at the end)."
            if language == "bn"
            else "Tell this as a captivating, vivid short story with warm narrator cadence, character moments, twist, and clear moral."
        )
        template_hint = (
            "Use template_type across scenes: hook_title_card (opening hook), news_headline_card (story chapter), "
            "code_diff_card (dramatic quote or character moment), comparison_split_card (turning point / contrast), "
            "metric_counter_card (moral takeaway), cta_outro_card (ending question CTA)."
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

    prompt = (
        f"Create a {scene_count}-scene vertical Reel/Short storyboard from the user's custom brief.\n"
        f"Genre: {genre}\n"
        f"Language: {language}\n"
        f"Title: {title}\n"
        f"User Details / Plot / Notes:\n{details}\n\n"
        f"Requirements:\n"
        f"1. {style_guide}\n"
        f"2. Strictly follow the characters, plot points, facts, and details provided by the user.\n"
        f"3. Exactly {scene_count} scenes, total duration 35-52 seconds (strictly under 58s).\n"
        f"4. {template_hint}\n"
        f"5. Scene 1 MUST be hook_title_card (use_broll=false); final scene MUST be cta_outro_card.\n"
        f"6. Set use_broll=true on at most 2 middle scenes.\n"
        f"7. Pick a fitting emotion per scene (excited, suspense, sad, angry, loud, warm, neutral) matching the story beat.\n"
        f"8. visual_prompt must be vivid English cinematography/illustration descriptions with no logos or watermarks.\n"
    )

    used_provider = "fallback_custom"
    if ai_router.has_gemini():
        try:
            script = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=GeneratedScript,
                model=settings.gemini_script_model,
            )
            used_provider = settings.gemini_script_model
        except Exception:
            script = (
                _fallback_story_script(title, details, language, scene_count)
                if genre == "story"
                else _fallback_script(
                    {"title": title, "raw_text": details, "recommended_angle": details[:120]},
                    language,
                )
            )
    else:
        script = (
            _fallback_story_script(title, details, language, scene_count)
            if genre == "story"
            else _fallback_script(
                {"title": title, "raw_text": details, "recommended_angle": details[:120]},
                language,
            )
        )

    script = _enforce_safety_constraints(script)
    return _persist_script(topic_id, script, genre, used_provider)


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
                model=settings.gemini_fast_model,
            )
            return {"details": res.details, "provider": settings.gemini_fast_model}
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
                prompt=prompt, schema_cls=SceneDraft, model=settings.gemini_fast_model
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
                prompt=prompt, schema_cls=SceneDraft, model=settings.gemini_fast_model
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
    target_count = max(4, min(8, len(scenes) or 6))

    upgraded: GeneratedScript | None = None
    if ai_router.has_gemini():
        lang_txt = (
            "Authentic Bangladeshi Bangla podcast/storytelling cadence (warm, conversational, clear English tech words only where natural)."
            if lang == "bn"
            else "Crisp, high-retention creator English."
        )
        prompt = (
            f"Auto-perfect this existing {target_count}-scene {genre} Reel for maximum viewer retention and audio/visual harmony.\n"
            f"Current Title: {script['title']}\n"
            f"Current Hook: {script['hook']}\n"
            f"Current Scenes:\n{current_summary}\n\n"
            f"Rules:\n"
            f"1. Preserve the core topic/storyline cleanly while elevating emotional pacing and clarity.\n"
            f"2. Language: {lang_txt}\n"
            f"3. Return strictly {target_count} scenes (total 35-52s). Scene 1 must be hook_title_card (use_broll=false); final scene must be cta_outro_card.\n"
            f"4. Vary templates across scenes (hook_title_card, news_headline_card, code_diff_card, metric_counter_card, comparison_split_card, cta_outro_card) and mix motions.\n"
            f"5. Ensure every scene's narration_text ends cleanly with proper punctuation and natural pause cadence for TTS.\n"
        )
        try:
            upgraded = ai_router.gemini_structured(
                prompt=prompt, schema_cls=GeneratedScript, model=settings.gemini_script_model
            )
            upgraded = _enforce_safety_constraints(upgraded)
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
