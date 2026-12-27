"""Tests for category-aware Three.js WebGL2 3D reel director, template & renderer contracts."""

from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from engine.three_director import (
    WORLD_PRESETS,
    direct_threejs_scenes,
    resolve_three_world_key,
)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "engine" / "templates"


def test_all_9_categories_map_to_distinct_3d_worlds() -> None:
    expected = {
        "ai_tech",
        "cyber_security",
        "science_space",
        "coding_diy",
        "geo_map_whatif",
        "health_facts",
        "sports_viral",
        "protocol_discipline",
        "editorial_news",
        "education_desk",
        "fact_check_alert",
        "finance_business",
    }
    assert set(WORLD_PRESETS.keys()) == expected
    assert resolve_three_world_key("ব্যাংক সার্ভারে সাইবার হামলা", "news") == "cyber_security"
    assert resolve_three_world_key("NASA James Webb telescope discovery", "tech") == "science_space"
    assert resolve_three_world_key("ESP32 coding circuit guide", "tutorial") == "coding_diy"
    assert resolve_three_world_key("ভিটামিন সি সমৃদ্ধ খাবার", "health") == "health_facts"
    assert resolve_three_world_key("বাংলাদেশ ক্রিকেট রেকর্ড", "news") == "sports_viral"
    assert resolve_three_world_key("Gemini vs Claude AI agent", "tech") == "ai_tech"
    # Light/editorial worlds stay daylight-bright, not one dark template
    assert WORLD_PRESETS["health_facts"]["is_light"] is True
    assert WORLD_PRESETS["editorial_news"]["is_light"] is True


def test_three_director_non_repeating_camera_and_layouts() -> None:
    scenes = [
        {
            "order_no": i,
            "duration_sec": 5.5,
            "template_type": "cta_outro_card" if i == 6 else "news_headline_card",
            "on_screen_headline": f"পয়েন্ট {i} এআই আপডেট",
            "on_screen_subtext": "প্রযুক্তি সংবাদ",
            "narration_text": f"আজকের এআই আপডেটের {i} নম্বর গুরুত্বপূর্ণ তথ্য এটি। আরও জানতে সাথে থাকুন।",
        }
        for i in range(1, 7)
    ]
    plan = direct_threejs_scenes(scenes, "Claude AI Update", genre="tech", language="bn", category="ai_tech", issue_no=201)
    assert len(plan) == 6
    assert plan[1]["camera_rig"] == "orbit_push"
    assert plan[6]["camera_rig"] == "hero_pullback"
    assert plan[6]["layout"] == "cta_outro"
    # Reference-reel rhythm alternates warm Golden Mustard <-> Obsidian spotlight tones!
    assert plan[1]["studio_tone"] == "mustard"
    assert plan[2]["studio_tone"] == "obsidian"
    for i in range(1, 6):
        assert plan[i]["studio_tone"] != plan[i + 1]["studio_tone"]
    cams = [plan[i]["camera_rig"] for i in range(1, 7)]
    for a, b in zip(cams, cams[1:], strict=False):
        assert a != b
    # Non-custom recycled archetypes must never repeat consecutively
    archs = [plan[i]["scene_archetype"] for i in range(1, 7)]
    for a, b in zip(archs, archs[1:], strict=False):
        if a not in {"custom_svg_3d", "live_story_3d"}:
            assert a != b


def test_three_stage_template_renders_deterministically_for_every_world() -> None:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("three_stage.html")
    fonts = {"display": "", "display_url": "", "bengali": "", "bengali_url": "", "mono": "", "mono_url": ""}
    for cat in WORLD_PRESETS:
        scenes = [
            {
                "order_no": 1,
                "duration_sec": 5.0,
                "template_type": "hook_title_card",
                "on_screen_headline": f"{cat} headline",
                "on_screen_subtext": "3D Test",
                "narration_text": "Testing deterministic 3D world generation on Apple M1 Metal.",
            }
        ]
        st = direct_threejs_scenes(scenes, f"Test {cat}", category=cat, language="en")[1]
        html = tpl.render(
            language="en",
            fonts=fonts,
            three_url="/engine/vendor/three/three.module.min.js",
            stage_json=json.dumps(st, ensure_ascii=False),
            stage=st,
        )
        assert "window.__seek3D" in html
        assert "window.__ready3D = true" in html
        assert "/engine/vendor/three/three.module.min.js" in html


def test_local_threejs_vendor_bundle_present() -> None:
    vendor = Path("engine/vendor/three")
    assert (vendor / "three.module.min.js").stat().st_size > 100_000
    assert (vendor / "three.core.min.js").stat().st_size > 100_000
    assert (vendor / "SVGLoader.js").stat().st_size > 20_000


def test_dynamic_3d_svg_sanitizer_and_fallback() -> None:
    from engine.dynamic_3d_assets import (
        DynamicSvgIcon,
        SvgPathPart,
        build_clean_svg_string,
        generate_dynamic_3d_art_for_script,
        sanitize_svg_paths,
    )

    # Rejects unsafe/broken path strings and falls back safely
    bad = [SvgPathPart(d="<script>alert(1)</script>", fill="red")]
    clean = sanitize_svg_paths(bad, "cyber_security", "#FF4D4D")
    assert len(clean) >= 1
    assert all(p.d.startswith(("M", "m")) and p.d.endswith(("Z", "z")) for p in clean)

    svg = build_clean_svg_string(
        DynamicSvgIcon(name="chip", paths=[SvgPathPart(d="M24 24 L104 24 L104 104 L24 104 Z", fill="#22D3EE")]),
        fallback_world="ai_tech",
    )
    assert '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">' in svg
    assert 'stroke="none"' in svg

    scenes = [
        {"order_no": 1, "on_screen_headline": "AI Chip", "narration_text": "নতুন চিপ প্রযুক্তি।"},
        {"order_no": 2, "on_screen_headline": "Speed Boost", "narration_text": "গতি অনেক বেড়েছে।"},
    ]
    art = generate_dynamic_3d_art_for_script(
        scenes=scenes,
        title="AI Chip 2026",
        genre="tech",
        base_world="ai_tech",
        world_presets=WORLD_PRESETS,
        mode="off",
    )
    assert len(art) == 2
    assert "<svg " in art[1]["hero_svg"]
    assert "<svg " in art[1]["rich_svg"]
    assert len(art[1]["props"]) >= 3


def test_title_keywords_beat_stale_category_and_rich_svg_sanitization() -> None:
    from engine.dynamic_3d_assets import sanitize_rich_svg
    from engine.vox_director import _extract_concise_points

    # Space story tagged as ai_tech must STILL route to science_space!
    assert resolve_three_world_key("জেমস ওয়েবের ৫ বছর: মহাবিশ্বের নতুন রহস্য", "tech", category="ai_tech") == "science_space"
    assert resolve_three_world_key("ব্যাংক অ্যাকাউন্ট হ্যাকিং থেকে বাঁচুন", "tech", category="ai_tech") == "cyber_security"

    # Rich SVG sanitizer removes scripts & external URLs while keeping rich multi-layer gradients
    dirty = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300">'
        '<script>alert(1)</script>'
        '<defs><linearGradient id="g1"><stop offset="0%" stop-color="#22D3EE"/></linearGradient></defs>'
        '<circle cx="210" cy="150" r="80" fill="url(#g1)" onclick="evil()"/>'
        '<circle cx="120" cy="90" r="12" fill="#22D3EE"/><circle cx="300" cy="90" r="12" fill="#A78BFA"/>'
        '<rect x="160" y="100" width="100" height="100" rx="16" stroke="#fff"/>'
        '<line x1="120" y1="90" x2="210" y2="150" stroke="#22D3EE"/>'
        '<line x1="300" y1="90" x2="210" y2="150" stroke="#A78BFA"/>'
        '<image href="https://evil.example/x.png"/></svg>'
    )
    cleaned = sanitize_rich_svg(dirty, "ai_tech", "#22D3EE", "#A78BFA")
    assert "<script" not in cleaned.lower()
    assert "onclick" not in cleaned.lower()
    assert "evil.example" not in cleaned.lower()
    assert "url(#g1)" in cleaned

    # Sparse 1-2 primitive SVG falls back to rich layered category vector illustration
    sparse = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300"><rect x="10" y="10" width="100" height="100"/></svg>'
    upgraded = sanitize_rich_svg(sparse, "cyber_security", "#FF4D4D", "#FBBF24")
    assert 'id="cs"' in upgraded

    # Concise points must never duplicate headline or end with dangling Bangla token 'আজ তাক'
    pts = _extract_concise_points(
        "নতুন কার্যক্ষমতা। ইউজাররা এখন খুব সহজেই ছবি আপলোড করে সঠিক তথ্য খুঁজে পান। মহাকাশে ঠিক পাঁচ বছর পূর্ণ করে আজ তাক।",
        headline="নতুন কার্যক্ষমতা",
        subtext="ছবি আপলোড",
        max_items=3,
    )
    assert all("নতুন কার্যক্ষমতা" != p.strip() for p in pts)
    assert all(not p.endswith("আজ তাক") for p in pts)


def test_dynamic_visual_modes_and_transitions_never_repeat() -> None:
    scenes = [
        {
            "order_no": i,
            "duration_sec": 5.5,
            "template_type": "cta_outro_card" if i == 7 else "news_headline_card",
            "on_screen_headline": f"দৃশ্য {i} তথ্য",
            "on_screen_subtext": "মহাকাশ",
            "narration_text": f"জেমস ওয়েব টেলিস্কোপের {i} নম্বর গুরুত্বপূর্ণ আবিষ্কার এটি।",
        }
        for i in range(1, 8)
    ]
    plan = direct_threejs_scenes(scenes, "জেমস ওয়েবের ৫ বছর", genre="tech", language="bn", category="ai_tech", issue_no=305)
    assert plan[1]["world"] == "science_space"
    assert plan[1]["category_label"] == "বিজ্ঞান ও মহাকাশ"
    assert plan[1]["visual_mode"] == "threejs_hero_world"
    assert plan[7]["visual_mode"] == "threejs_hero_world"

    cams = [plan[i]["camera_rig"] for i in range(1, 8)]
    trans = [plan[i]["transition_fx"] for i in range(1, 8)]
    for a, b in zip(cams, cams[1:], strict=False):
        assert a != b
    for a, b in zip(trans, trans[1:], strict=False):
        assert a != b

    # three_stage.html renders cleanly for every scene with deterministic __seek3D
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("three_stage.html")
    fonts = {"display": "", "display_url": "", "bengali": "", "bengali_url": "", "mono": "", "mono_url": ""}
    for i in range(1, 8):
        st = plan[i]
        html = tpl.render(
            language="bn",
            fonts=fonts,
            three_url="/engine/vendor/three/three.module.min.js",
            svg_loader_url="/engine/vendor/three/SVGLoader.js",
            stage_json=json.dumps(st, ensure_ascii=False),
            stage=st,
        )
        assert "window.__seek3D" in html
        assert "window.__ready3D = true" in html
        assert "custom-svg-stage" in html


def test_semantic_svg_matches_video_170_objects() -> None:
    from engine.semantic_svg import build_semantic_svg_for_prompt, detect_semantic_object

    cases = [
        ("glowing digital eye scanning locked internet data streams", "digital_eye"),
        ("locked heavy metal vault with digital numeric lock", "locked_vault"),
        ("python terminal code window with neon green CLI text", "python_terminal"),
        ("digital counter showing zero dollars with green glow", "zero_dollar"),
        ("shield icon protecting user profile data and cookies", "privacy_shield"),
        ("developer working efficiently on dual computer monitors", "dual_monitors"),
        ("modern technology news feed floating holograms", "news_feed"),
        ("glowing comment bubble icon with thumbs up", "comment_bubble"),
    ]
    for vp, expected in cases:
        assert detect_semantic_object(vp) == expected
        key, svg = build_semantic_svg_for_prompt(vp)
        assert key == expected
        assert '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"' in svg
        assert "</svg>" in svg

    scenes = [
        {"order_no": i + 1, "duration_sec": 4.5, "template_type": "news_headline_card", "on_screen_headline": f"হেড {i}", "on_screen_subtext": "এআই, ফ্রি", "narration_text": f"সিন {i}", "visual_prompt": vp}
        for i, (vp, _) in enumerate(cases)
    ]
    plan = direct_threejs_scenes(scenes, "Agent Reach", genre="tech", language="bn", category="ai_tech", issue_no=170)
    # Every scene uses our true live WebGL2 animated 3D storytelling stage AND preserves exact semantic_concept!
    assert plan[1]["scene_archetype"] == "live_story_3d" and plan[1]["semantic_concept"] == "digital_eye"
    assert plan[2]["scene_archetype"] == "live_story_3d" and plan[2]["semantic_concept"] == "locked_vault"
    assert plan[3]["scene_archetype"] == "live_story_3d" and plan[3]["semantic_concept"] == "python_terminal"
    assert plan[4]["scene_archetype"] == "live_story_3d" and plan[4]["semantic_concept"] == "zero_dollar"
    assert plan[5]["scene_archetype"] == "live_story_3d" and plan[5]["semantic_concept"] == "privacy_shield"
    assert plan[6]["scene_archetype"] == "live_story_3d" and plan[6]["semantic_concept"] == "dual_monitors"
    assert plan[7]["scene_archetype"] == "live_story_3d" and plan[7]["semantic_concept"] == "news_feed"
    assert plan[8]["scene_archetype"] == "live_story_3d" and plan[8]["semantic_concept"] == "comment_bubble"
    assert all(plan[i]["live_story"].get("rig") for i in range(1, 9))


def test_zero_hardcoded_stale_labels_and_bg_rect_strip() -> None:
    from engine.dynamic_3d_assets import sanitize_rich_svg
    from engine.semantic_svg import detect_semantic_object

    html = (TEMPLATES_DIR / "three_stage.html").read_text(encoding="utf-8")
    for banned in ("একই স্কিল · সব চ্যাটে", "নতুন আপডেট · লাইভ ডেমো", "9:41", "STUDIO READY", "VS · তুলনা", "'FREE'"):
        assert banned not in html, f"Hardcoded stale literal found in three_stage.html: {banned}"

    # Full-canvas dark wrapper rect must be stripped so Gemini SVGs never create double nested boxes
    wrapped = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        '<rect x="0" y="0" width="512" height="512" rx="32" fill="#0F172A"/>'
        '<circle cx="256" cy="256" r="100" fill="#22D3EE"/>'
        '<circle cx="256" cy="256" r="60" fill="#0F172A"/>'
        '<circle cx="256" cy="256" r="24" fill="#FFFFFF"/>'
        '<line x1="100" y1="256" x2="156" y2="256" stroke="#22D3EE"/>'
        '<line x1="356" y1="256" x2="412" y2="256" stroke="#22D3EE"/>'
        '<path d="M180 180 L332 180" stroke="#A78BFA"/>'
        '</svg>'
    )
    cleaned = sanitize_rich_svg(wrapped, "ai_tech", "#22D3EE", "#A78BFA")
    assert 'width="512" height="512"' not in cleaned

    # Script 172 exact semantic alignment
    assert detect_semantic_object("glowing digital AI brain with hacker code mask") == "hacker_brain"
    assert detect_semantic_object("metal key unlocking digital vault door") == "key_lock"
    assert detect_semantic_object("news headline glowing on digital tablet screen") == "tablet_news"
    assert detect_semantic_object("holographic face recognition scanning crypto wallet") == "wallet_crypto"
    assert detect_semantic_object("open digital barrier with glowing warning signals") == "open_barrier"
    assert detect_semantic_object("shield icon blocking cyber attack lines") == "privacy_shield"
    assert detect_semantic_object("question mark floating over secure digital server") == "question_mark"


def test_glb_library_strict_schema_and_new_archetypes() -> None:
    from core.model_registry import get_model
    from engine.dynamic_3d_assets import (
        VALID_ARCHETYPES,
        LocalSceneBlueprintBundle,
        _parse_ollama_bundle,
    )
    from engine.glb_library import list_glb_assets, resolve_glb_asset_path

    # Upgraded Free Tier Gemini defaults (no deprecated 3.7-flash; fast 3.5-flash-lite primary for reliability, 4-hydrogen in fallback + vision)
    assert get_model("director") == "gemini-3.5-flash-lite"
    assert get_model("script") == "gemini-3.5-flash-lite"
    assert get_model("fast") == "gemini-3.5-flash-lite"
    assert get_model("vision") == "gemini-4-hydrogen"

    # Whole-word Bangla trim never slices a word in half
    from engine.three_director import _trim_word_safe

    trimmed = _trim_word_safe("স্ট্যানফোর্ডের অ্যাপ তৈরি", 16)
    assert trimmed == "স্ট্যানফোর্ডের"
    assert "অ" not in trimmed.split()

    # All 4 upgraded archetypes stay allowed after sanitization
    for arch in ("showcase_phone_3d", "workflow_hub_3d", "glb_showcase_3d", "unlocked_vault_3d"):
        assert arch in VALID_ARCHETYPES

    # Compact local JSON schema validates cleanly & converts into DynamicScriptArtBundle
    schema = LocalSceneBlueprintBundle.model_json_schema()
    assert "scenes" in schema.get("properties", {})
    parsed = _parse_ollama_bundle(
        {
            "scenes": [
                {
                    "order_no": 1,
                    "world_key": "ai_tech",
                    "camera_rig": "orbit_push",
                    "scene_archetype": "glb_showcase_3d",
                    "studio_tone": "mustard",
                    "glb_asset": "ai_neural_core",
                    "accent": "#2563EB",
                    "accent2": "#06B6D4",
                    "card_labels": ["এআই", "স্কিলস"],
                }
            ]
        }
    )
    assert parsed is not None
    assert parsed.scenes[0].scene_archetype == "glb_showcase_3d"
    assert parsed.scenes[0].glb_asset == "ai_neural_core"

    # Path traversal blocked, real built .glb files resolved
    assert resolve_glb_asset_path("../../etc/passwd") is None
    assets = list_glb_assets()
    assert "ai_neural_core" in assets
    assert resolve_glb_asset_path("ai_neural_core") is not None

    # Template imports GLTFLoader and handles new archetypes
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("three_stage.html")
    fonts = {"display": "", "display_url": "", "bengali": "", "bengali_url": "", "mono": "", "mono_url": ""}
    st = {
        "world": "ai_tech",
        "is_light": False,
        "scene_archetype": "glb_showcase_3d",
        "glb_url": "/assets/models_3d/ai_neural_core.glb",
        "studio_tone": "obsidian",
        "card_labels": ["এআই", "স্কিলস"],
        "palette": {"bg_a": "#0C1426", "bg_b": "#121E38", "bg_c": "#1D325E", "accent": "#22D3EE", "accent2": "#6366F1", "text_color": "#F8FAFC", "muted_color": "#CBD5E1"},
        "camera_rig": "orbit_push",
        "layout": "hero_low",
        "duration_sec": 5.0,
        "vocal_beats": [0.5, 1.4, 2.3],
        "reveal_times": [0.2, 0.6, 1.4, 2.2],
        "progress_pct": 50,
        "prev_progress_pct": 25,
        "bar_pct": 70,
        "headline": "টেস্ট",
        "hl_mark": "টেস্ট",
        "eyebrow": "এআই",
        "category_label": "এআই",
        "studio_name": "PROJUKTI REELS",
        "stat": {"value": "100%", "label": "ফ্রি"},
        "points": [],
    }
    html = tpl.render(
        language="bn",
        fonts=fonts,
        three_url="/engine/vendor/three/three.module.min.js",
        gltf_loader_url="/engine/vendor/three/GLTFLoader.js",
        stage_json=json.dumps(st, ensure_ascii=False),
        stage=st,
    )
    assert "GLTFLoader" in html
    assert "glb_showcase_3d" in html
    assert "unlocked_vault_3d" in html
    assert "loadGlbHeroIfNeeded" in html


def test_category_style_packs_and_render_222_diversity() -> None:
    from engine.semantic_svg import detect_semantic_object
    from engine.three_director import resolve_style_pack, resolve_three_world_key

    # Stale DB category='cyber_security' MUST NOT hijack fake-notice / education / finance reels!
    assert resolve_three_world_key(
        "প্রাথমিকের শিক্ষক বদলি নিয়ে ভুয়া বিজ্ঞপ্তি! জানাল শিক্ষা মন্ত্রণালয়",
        genre="tech",
        category="cyber_security",
    ) == "fact_check_alert"
    assert resolve_three_world_key(
        "নতুন শিক্ষা নীতি ও প্রাথমিক বিদ্যালয় শিক্ষক নিয়োগ পরীক্ষা",
        genre="tech",
        category="cyber_security",
    ) == "education_desk"
    assert resolve_three_world_key(
        "বাংলাদেশ ব্যাংকের নতুন সুদহার ও ডলারের বাজার",
        genre="news",
        category="editorial_news",
    ) == "finance_business"

    # Distinct visual style packs across categories & across consecutive issues
    p_fact = resolve_style_pack("fact_check_alert", issue_no=1)
    p_edu = resolve_style_pack("education_desk", issue_no=1)
    p_ai = resolve_style_pack("ai_tech", issue_no=1)
    p_sport = resolve_style_pack("sports_viral", issue_no=1)
    assert len({p_fact["headline_style"], p_edu["headline_style"], p_ai["headline_style"], p_sport["headline_style"]}) == 4
    assert len({p_fact["backdrop_style"], p_edu["backdrop_style"], p_ai["backdrop_style"], p_sport["backdrop_style"]}) == 4
    assert resolve_style_pack("fact_check_alert", issue_no=1)["name"] != resolve_style_pack("fact_check_alert", issue_no=2)["name"]

    # New semantic icons prevent bar-chart/duplicate-? mismatches on education & fact-check reels
    assert detect_semantic_object("3D calendar icon highlighting the first of January") == "calendar_date"
    assert detect_semantic_object("3D official government seal stamp pressing down on a digital document") == "official_stamp"
    assert detect_semantic_object("fake paper notice warning", "ভুয়া বিজ্ঞপ্তি") == "fake_notice"

    # Script 175 (Render 222) end-to-end diversity check
    scenes = [
        {"order_no": 1, "duration_sec": 6.0, "on_screen_headline": "ভুয়া বিজ্ঞপ্তি?", "on_screen_subtext": "শিক্ষক, বদলি, সত্যতা", "narration_text": "প্রাথমিকের শিক্ষক বদলি নিয়ে ভুয়া বিজ্ঞপ্তি।", "visual_prompt": "3D glowing smartphone displaying a viral red warning post"},
        {"order_no": 2, "duration_sec": 6.0, "on_screen_headline": "১ জানুয়ারি", "on_screen_subtext": "প্রধান শিক্ষক, দাবি", "narration_text": "আগামী ১ জানুয়ারি থেকে বদলি শুরুর দাবি।", "visual_prompt": "3D calendar icon highlighting the first of January with a question mark"},
        {"order_no": 3, "duration_sec": 6.0, "on_screen_headline": "মন্ত্রণালয়ের নোটিশ", "on_screen_subtext": "মঙ্গলবার, অস্বীকার, মন্ত্রণাল,য", "narration_text": "মন্ত্রণালয় বিজ্ঞপ্তিটি সম্পূর্ণ মিথ্যা বলে জানিয়েছে।", "visual_prompt": "3D official government seal stamp pressing down on a digital document"},
        {"order_no": 4, "duration_sec": 6.0, "on_screen_headline": "ভুয়া নোটিশ", "on_screen_subtext": "সতর্কতা, গুজব, নিয়োগপত্র", "narration_text": "কোনো অফিশিয়াল নোটিশ ছাড়াই ছড়ানো হয়েছে।", "visual_prompt": "3D split scale comparing a fake paper document with a real verified stamp"},
        {"order_no": 5, "duration_sec": 6.0, "on_screen_headline": "আপনার মতামত", "on_screen_subtext": "কমেন্ট, সচেতনতা, শেয়ার", "narration_text": "এমন গুজব রোধে আপনার মতামত কী?", "visual_prompt": "3D question mark glowing brightly surrounded by chat bubbles"},
    ]
    plan = direct_threejs_scenes(
        scenes,
        "প্রাথমিকের শিক্ষক বদলি নিয়ে ভুয়া বিজ্ঞপ্তি! জানাল শিক্ষা মন্ত্রণালয়",
        genre="tech",
        language="bn",
        category="cyber_security",
        issue_no=175,
    )
    assert plan[1]["category_label"] == "ফ্যাক্ট চেক"
    assert plan[1]["world"] == "fact_check_alert"
    assert plan[1]["scene_archetype"] == "showcase_phone_3d"
    assert plan[4]["scene_archetype"] == "balance_scale_compare"
    assert "মন্ত্রণাল,য" not in plan[3]["eyebrow"]
    assert "মন্ত্রণালয" in plan[3]["eyebrow"]
    layouts = {plan[i]["layout"] for i in range(1, 5)}
    assert len(layouts) >= 2, f"Expected varied layouts, got {layouts}"


def test_auto_world_registry_creates_and_reuses_new_category(tmp_path: Path, monkeypatch) -> None:
    import engine.auto_world_registry as awr
    from engine.three_director import resolve_style_pack, resolve_three_world_key

    reg_file = tmp_path / "dynamic_worlds.json"
    monkeypatch.setattr(awr, "_registry_path", lambda: reg_file)

    # First time seeing a brand-new EV automotive category (offline mode -> deterministic synthesis!)
    slug, entry = awr.get_or_create_dynamic_world(
        "নতুন ইলেকট্রিক গাড়ি ও টেসলা ব্যাটারি রেঞ্জ রেকর্ড",
        genre="auto",
        category="ev_automotive",
        existing_keys={"ai_tech", "cyber_security"},
        mode="off",
    )
    assert slug == "ev_automotive"
    assert reg_file.exists()
    assert entry["auto_generated"] is True
    assert entry["badge_bn"]
    assert entry["style_pack"]["headline_style"] in {
        "marker_highlight", "underline_ribbon", "neon_glow_accent", "stamp_box", "kinetic_outline", "editorial_split",
    }
    assert entry["style_pack"]["backdrop_style"] in {
        "editorial_grid", "radar_rings", "dot_matrix", "horizon_glow", "blueprint_cross", "clean_paper",
    }

    # Second similar topic automatically REUSES the persisted dynamic world!
    reused_key = resolve_three_world_key("ইলেকট্রিক গাড়ি চার্জিং স্টেশন আপডেট", genre="tech", category="all")
    assert reused_key == "ev_automotive"
    sp = resolve_style_pack("ev_automotive", issue_no=1)
    assert sp["name"] == "auto_ev_automotive"
    assert sp["caption_accent"].startswith("#")

    # End-to-end director produces bespoke world, badge, and style pack without falling back to ai_tech
    scenes = [
        {"order_no": 1, "duration_sec": 5.0, "on_screen_headline": "নতুন ইভি গাড়ি", "on_screen_subtext": "ব্যাটারি, রেঞ্জ", "narration_text": "নতুন ইলেকট্রিক গাড়ি বাজারে এসেছে।", "visual_prompt": "electric car battery charging"},
        {"order_no": 2, "duration_sec": 5.0, "on_screen_headline": "আপনার মতামত", "on_screen_subtext": "কমেন্ট", "narration_text": "আপনি কি কিনবেন?", "visual_prompt": "question mark"},
    ]
    plan = direct_threejs_scenes(scenes, "নতুন ইলেকট্রিক গাড়ি ও চার্জিং প্রযুক্তি", genre="tech", language="bn", category="", issue_no=300, dynamic_art_mode="off")
    assert plan[1]["world"] == "ev_automotive"
    assert plan[1]["style_pack"] == "auto_ev_automotive"
    assert plan[1]["category_label"] == entry["badge_bn"]
