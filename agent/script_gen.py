"""Script & storyboard generator using Gemini 4 Hydrogen structured JSON output."""

from __future__ import annotations

import json
from typing import Any, Literal, Optional

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.models import GeneratedScript, SceneDraft


def _fallback_script(topic: dict[str, Any], language: Literal["bn", "en"]) -> GeneratedScript:
    """Offline/no-API-key fallback storyboard so local pipeline testing works out-of-the-box."""
    title_raw = topic["title"][:68]
    if language == "bn":
        return GeneratedScript(
            title=f"{title_raw[:55]} — নতুন টেক আপডেট! #Shorts",
            language="bn",
            hook=f"আপনি কি জানেন? {title_raw[:45]} এখন পুরো টেক দুনিয়া বদলে দিচ্ছে!",
            seo_description=f"{topic['title']}\n\n#Shorts #TechBangla #AI #ProjuktiReels",
            hashtags=["#Shorts", "#TechBangla", "#AI", "#ProjuktiReels"],
            scenes=[
                SceneDraft(
                    order_no=1,
                    duration_sec=4.5,
                    narration_text="আপনি কি এখনো পুরনো নিয়মে কাজ করছেন? টেক দুনিয়ায় আজ বড় পরিবর্তন এসেছে!",
                    on_screen_headline="বড় টেক আপডেট ২০২৬",
                    on_screen_subtext=title_raw[:70],
                    template_type="hook_title_card",
                    visual_prompt="dark futuristic neural network interface glow",
                    use_broll=False,
                    motion="zoom_in_fast",
                ),
                SceneDraft(
                    order_no=2,
                    duration_sec=6.0,
                    narration_text=f"নতুন এই ফিচারটি ডেভেলপার আর ক্রিয়েটরদের কাজের গতি দ্বিগুণ করে দিচ্ছে।",
                    on_screen_headline="মূল পরিবর্তন কী?",
                    on_screen_subtext=(topic.get("recommended_angle") or topic["raw_text"][:100])[:110],
                    template_type="news_headline_card",
                    visual_prompt="software developer working on dark modern monitor",
                    use_broll=True,
                    motion="zoom_in_slow",
                ),
                SceneDraft(
                    order_no=3,
                    duration_sec=6.0,
                    narration_text="সবচেয়ে দারুণ ব্যাপার হলো, এটি সম্পূর্ণ লোকাল হার্ডওয়্যারেও দারুণভাবে কাজ করে।",
                    on_screen_headline="পারফরম্যান্স ও স্পিড",
                    on_screen_subtext="2.4x দ্রুত • লোকাল অটোমেশন রেডি",
                    template_type="metric_counter_card",
                    visual_prompt="high speed server benchmark chart glowing neon cyan",
                    use_broll=False,
                    motion="pulse_glow",
                ),
                SceneDraft(
                    order_no=4,
                    duration_sec=4.5,
                    narration_text="প্রতিদিন এমন শর্ট টেক আপডেট পেতে এখনই চ্যানেলটি ফলো ও সাবস্ক্রাইব করুন!",
                    on_screen_headline="আরো টেক টিপস চান?",
                    on_screen_subtext="ফলো ও সাবস্ক্রাইব করুন • Projukti Reels",
                    template_type="cta_outro_card",
                    visual_prompt="minimalist dark tech studio subscribe badge",
                    use_broll=False,
                    motion="static_clean",
                ),
            ],
        )

    return GeneratedScript(
        title=f"{title_raw[:75]} #Shorts",
        language="en",
        hook=f"Stop scrolling — {title_raw[:60]} just changed the workflow.",
        seo_description=f"{topic['title']}\n\n#Shorts #TechNews #AI #Coding",
        hashtags=["#Shorts", "#TechNews", "#AI", "#Developer"],
        scenes=[
            SceneDraft(
                order_no=1,
                duration_sec=4.5,
                narration_text=f"Stop scrolling. {title_raw[:65]} just dropped and devs are switching fast.",
                on_screen_headline="MAJOR TECH SHIFT",
                on_screen_subtext=title_raw[:75],
                template_type="hook_title_card",
                visual_prompt="futuristic dark UI neon terminal motion",
                use_broll=False,
                motion="zoom_in_fast",
            ),
            SceneDraft(
                order_no=2,
                duration_sec=6.0,
                narration_text="Instead of manual steps, the new pipeline automates the heavy lifting locally.",
                on_screen_headline="WHY IT MATTERS",
                on_screen_subtext=(topic.get("recommended_angle") or topic["raw_text"][:100])[:110],
                template_type="news_headline_card",
                visual_prompt="modern coding workstation dark lighting",
                use_broll=True,
                motion="zoom_in_slow",
            ),
            SceneDraft(
                order_no=3,
                duration_sec=6.0,
                narration_text="Benchmarks show faster execution with lower memory overhead right on consumer hardware.",
                on_screen_headline="REAL BENCHMARKS",
                on_screen_subtext="2.4x Throughput • Local First",
                template_type="metric_counter_card",
                visual_prompt="minimalist dark analytics bar chart glowing",
                use_broll=False,
                motion="pulse_glow",
            ),
            SceneDraft(
                order_no=4,
                duration_sec=4.5,
                narration_text="Follow and subscribe for daily 45-second tech breakdowns!",
                on_screen_headline="STAY AHEAD",
                on_screen_subtext="Subscribe • Projukti Reels",
                template_type="cta_outro_card",
                visual_prompt="clean dark tech outro card",
                use_broll=False,
                motion="static_clean",
            ),
        ],
    )


def _enforce_safety_constraints(script: GeneratedScript) -> GeneratedScript:
    """Enforce 70%+ programmatic UI templates and <=58s total duration for Shorts safety."""
    max_broll = max(1, int(len(script.scenes) * 0.30))
    broll_count = 0
    total_dur = 0.0
    for idx, scene in enumerate(script.scenes, start=1):
        scene.order_no = idx
        if idx == 1:
            scene.use_broll = False  # Hook card always clean original UI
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
    topic_id: Optional[int] = None,
    language: Optional[Literal["bn", "en"]] = None,
) -> dict[str, Any]:
    """Select topic (or best ranked topic), generate structured storyboard, and save to SQLite."""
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
        "Write narration_text and on_screen_headline/subtext in natural, punchy Bangladeshi Bangla (bn-BD). "
        "Keep modern tech terms like AI, API, Python, GPU, Cloud, M1 cleanly readable (Bangla script or natural mixed English words where Bangladeshi tech creators use them)."
        if lang == "bn"
        else "Write crisp, energetic conversational English suited for 45-second tech Shorts/Reels."
    )

    prompt = (
        f"Create a 40-50 second vertical tech Reel/Short storyboard about this topic.\n"
        f"Source: {topic['source']}\n"
        f"Title: {topic['title']}\n"
        f"Context: {topic['raw_text'][:1400]}\n"
        f"Angle: {topic.get('recommended_angle') or 'Practical developer & creator breakdown'}\n"
        f"Trending Hook Signals: {', '.join(hot_hooks)}\n\n"
        f"Rules:\n"
        f"1. {lang_instruction}\n"
        f"2. Original commentary ONLY — never copy third-party scripts verbatim.\n"
        f"3. 5 to 6 scenes total, total duration 35-52 seconds (strictly under 58s).\n"
        f"4. Scene 1 MUST use template_type='hook_title_card' and use_broll=false.\n"
        f"5. Final scene MUST use template_type='cta_outro_card'.\n"
        f"6. At most 30% of scenes may set use_broll=true (for licensed Pexels/AI background).\n"
        f"7. visual_prompt MUST be descriptive English for safe original tech imagery (no brand logos or watermarks).\n"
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
