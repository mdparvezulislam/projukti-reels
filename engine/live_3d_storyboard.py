"""Dynamic Live-3D Action Storyboard Builder (Voice -> Real Animated WebGL2 Scene).

Generates a rich, multi-object, action-driven 3D storyboard (`live_story`) for every
scene so Three.js WebGL2 renders REAL animated storytelling (flowing energy beams,
traveling data packets, sweeping 3D laser scanners, rotating keys opening vaults,
lifting barrier gates, incoming attack projectiles hitting shields, twin debate slabs)
instead of flat static 2D icons in a square box.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.ai_router import ai_router
from core.config import settings
from core.model_registry import get_model
from engine.semantic_svg import build_semantic_svg, detect_semantic_object

LiveRigType = Literal[
    "story_flow_3d",
    "dossier_scan_3d",
    "breach_vault_3d",
    "shield_intercept_3d",
    "metric_impact_3d",
    "verdict_debate_3d",
]


class StoryNode3D(BaseModel):
    label: str = Field(..., min_length=1, max_length=22)
    sub: str = Field(default="", max_length=24)
    icon_key: str = Field(default="brain_ai", max_length=32)


class LiveSceneRigSpec(BaseModel):
    order_no: int
    rig: LiveRigType = "story_flow_3d"
    action_badge: str = Field(default="", max_length=26)
    center_stat: str = Field(default="", max_length=18)
    nodes: list[StoryNode3D] = Field(default_factory=list, min_length=1, max_length=3)
    dossier_lines: list[str] = Field(default_factory=list, max_length=4)
    left_label: str = Field(default="", max_length=20)
    right_label: str = Field(default="", max_length=20)
    alert_color: str = Field(default="", max_length=10)


class LiveStoryBundle(BaseModel):
    scenes: list[LiveSceneRigSpec] = Field(default_factory=list)


_VALID_ICONS = {
    "fake_notice",
    "official_stamp",
    "calendar_date",
    "megaphone_alert",
    "hacker_brain",
    "key_lock",
    "tablet_news",
    "open_barrier",
    "question_mark",
    "wallet_crypto",
    "zero_dollar",
    "comment_bubble",
    "python_terminal",
    "digital_eye",
    "locked_vault",
    "privacy_shield",
    "dual_monitors",
    "news_feed",
    "search_lens",
    "balance_scale",
    "chart_growth",
    "rocket_launch",
    "warning_alert",
    "chip_cpu",
    "globe_network",
    "cloud_server",
    "brain_ai",
}

_SAFE_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _trim_words(text: str, max_chars: int = 18) -> str:
    clean = " ".join(str(text or "").strip(".,!।?;:'\"()[]").split())
    if len(clean) <= max_chars:
        return clean
    out: list[str] = []
    cur = 0
    for w in clean.split():
        add = len(w) + (1 if out else 0)
        if out and cur + add > max_chars:
            break
        out.append(w)
        cur += add
    return " ".join(out) if out else clean.split()[0]


def _pick_icon(raw_icon: str, fallback_text: str) -> str:
    key = str(raw_icon or "").strip().lower()
    if key in _VALID_ICONS:
        return key
    return detect_semantic_object(fallback_text)


def _deterministic_rig_for_scene(sc: dict[str, Any], idx: int, total: int, language: str) -> LiveSceneRigSpec:
    """Zero-LLM smart semantic fallback ensuring every scene STILL acts out the voice dynamically in 3D."""
    head = str(sc.get("on_screen_headline") or "").strip()
    sub = str(sc.get("on_screen_subtext") or "").strip()
    narr = str(sc.get("narration_text") or "").strip()
    vp = str(sc.get("visual_prompt") or "").strip()
    order_no = int(sc.get("order_no") or (idx + 1))
    low = f"{vp} {head} {sub} {narr}".lower()

    kws = [_trim_words(k, 16) for k in sub.split(",") if _trim_words(k, 16)]
    head_clean = _trim_words(head, 18)

    if idx == total - 1 or any(w in low for w in ("question mark", "মতামত", "প্রশ্ন", "উচিত", "comment", "debate", "কোনটা")):
        left = kws[0] if len(kws) >= 1 else ("কঠোর নিয়ম" if language == "bn" else "Strict Rules")
        right = kws[1] if len(kws) >= 2 else ("মুক্ত ব্যবহার" if language == "bn" else "Open Access")
        return LiveSceneRigSpec(
            order_no=order_no,
            rig="verdict_debate_3d",
            action_badge=_trim_words(head_clean or ("আপনার মতামত" if language == "bn" else "YOUR VERDICT"), 22),
            center_stat="?",
            left_label=left,
            right_label=right,
            nodes=[
                StoryNode3D(label=left, icon_key="privacy_shield"),
                StoryNode3D(label=right, icon_key="open_barrier"),
            ],
        )

    if any(w in low for w in ("shield", "blocking", "attack lines", "ধাক্কা", "যুদ্ধ", "সতর্কতা", "প্রতিরক্ষা", "defense")):
        return LiveSceneRigSpec(
            order_no=order_no,
            rig="shield_intercept_3d",
            action_badge=_trim_words(head_clean or ("সাইবার প্রতিরক্ষা" if language == "bn" else "DEFENSE ACTIVE"), 22),
            nodes=[
                StoryNode3D(label=kws[0] if kws else head_clean, sub="", icon_key="privacy_shield"),
                StoryNode3D(label=kws[1] if len(kws) > 1 else ("সতর্কতা" if language == "bn" else "ALERT"), sub="", icon_key="warning_alert"),
            ],
        )

    if any(w in low for w in ("key unlocking", "vault", "barrier", "gate", "নকল চাবি", "চাবি", "মুক্ত অ্যাক্সেস", "ভল্ট", "locked")):
        is_barrier = any(w in low for w in ("barrier", "gate", "মুক্ত অ্যাক্সেস", "অ্যাক্সেস"))
        return LiveSceneRigSpec(
            order_no=order_no,
            rig="breach_vault_3d",
            action_badge=_trim_words(head_clean or ("নিরাপত্তা ঝুঁকি" if language == "bn" else "BREACH"), 22),
            center_stat="barrier" if is_barrier else "key_vault",
            nodes=[
                StoryNode3D(label=kws[0] if kws else head_clean, icon_key="open_barrier" if is_barrier else "key_lock"),
                StoryNode3D(label=kws[1] if len(kws) > 1 else ("ঝুঁকি" if language == "bn" else "RISK"), icon_key="warning_alert"),
            ],
        )

    if any(w in low for w in ("tablet", "wsj", "প্রতিবেদন", "রিপোর্ট", "news headline", "report", "ডব্লিউএসজে", "dossier", "paper", "সংবাদ")):
        sents = [_trim_words(s, 24) for s in re.split(r"[,।.!?\n]+", narr) if len(s.strip()) >= 8]
        return LiveSceneRigSpec(
            order_no=order_no,
            rig="dossier_scan_3d",
            action_badge=_trim_words(head_clean or ("গোপন রিপোর্ট" if language == "bn" else "REPORT"), 22),
            dossier_lines=(sents[:3] if sents else [head_clean, sub])[:3],
            nodes=[
                StoryNode3D(label=kws[0] if kws else ("তথ্য" if language == "bn" else "DATA"), icon_key="tablet_news"),
                StoryNode3D(label=kws[1] if len(kws) > 1 else ("প্রমাণ" if language == "bn" else "PROOF"), icon_key="digital_eye"),
                StoryNode3D(label=kws[2] if len(kws) > 2 else ("ঝুঁকি" if language == "bn" else "RISK"), icon_key="warning_alert"),
            ],
        )

    if any(w in low for w in ("$0", "zero dollar", "percent", "%", "million", "billion", "bar chart", "graph", "counter", "শূন্য ডলার", "ফ্রি", "পরিসংখ্যান")):
        m_num = re.search(r"(\$?\d+[\d.,]*[%MKBmkb]?)", f"{head} {sub} {narr}")
        stat_txt = m_num.group(1) if m_num else ("$0" if ("$0" in low or "zero" in low or "শূন্য" in low) else ("100%" if "ফ্রি" in low else "+3X"))
        return LiveSceneRigSpec(
            order_no=order_no,
            rig="metric_impact_3d",
            action_badge=_trim_words(head_clean or ("লাইভ ডেটা" if language == "bn" else "IMPACT"), 22),
            center_stat=stat_txt[:14],
            nodes=[
                StoryNode3D(label=kws[0] if kws else head_clean, icon_key="zero_dollar" if "$0" in stat_txt else "chart_growth"),
                StoryNode3D(label=kws[1] if len(kws) > 1 else "", icon_key="wallet_crypto"),
            ],
        )

    # Default HERO storytelling rig: 3-node live animated 3D flow pipeline (WHO -> HOW -> RESULT)!
    if len(kws) >= 3:
        n_labels = kws[:3]
    elif len(kws) == 2:
        n_labels = [kws[0], head_clean, kws[1]]
    else:
        words = [w.strip(".,!।") for w in narr.split() if len(w.strip(".,!।")) >= 3]
        n_labels = [
            _trim_words(" ".join(words[:2]), 16) if words else head_clean,
            head_clean,
            _trim_words(" ".join(words[-2:]), 16) if len(words) >= 4 else ("ফলাফল" if language == "bn" else "RESULT"),
        ]
    icons = [
        detect_semantic_object(f"{vp} {n_labels[0]}"),
        detect_semantic_object(f"{head} {n_labels[1]}"),
        detect_semantic_object(f"{sub} {n_labels[2]}"),
    ]
    # Keep all 3 icons visibly varied when possible
    if icons[1] == icons[0]:
        icons[1] = "brain_ai" if icons[0] != "brain_ai" else "chip_cpu"
    if icons[2] in {icons[0], icons[1]}:
        icons[2] = "wallet_crypto" if ("ক্রিপ্টো" in low or "crypto" in low) else "warning_alert"

    return LiveSceneRigSpec(
        order_no=order_no,
        rig="story_flow_3d",
        action_badge=_trim_words(head_clean, 22),
        nodes=[
            StoryNode3D(label=n_labels[0], icon_key=icons[0]),
            StoryNode3D(label=n_labels[1], icon_key=icons[1]),
            StoryNode3D(label=n_labels[2], icon_key=icons[2]),
        ],
    )


def _build_storyboard_prompt(title: str, scenes: list[dict[str, Any]], language: str) -> str:
    lines = []
    for sc in scenes:
        lines.append(
            f"- order_no={sc['order_no']} | headline={str(sc.get('on_screen_headline') or '')[:60]} | "
            f"subtext={str(sc.get('on_screen_subtext') or '')[:60]} | "
            f"visual_prompt={str(sc.get('visual_prompt') or '')[:100]} | "
            f"narration={str(sc.get('narration_text') or '')[:160]}"
        )
    allowed = ", ".join(sorted(_VALID_ICONS))
    lang_rule = "Write ALL node labels, action_badge, dossier_lines, left_label, right_label strictly in NATURAL BANGLA (short 1-3 words; keep acronyms like WSJ/AI/$0 only if essential)." if language == "bn" else "Write ALL labels strictly in crisp English (1-3 words)."
    return (
        f"You are a Pixar / Kurzgesagt / Vox 3D motion-graphics director building REAL animated WebGL2 scenes for:\n"
        f"TITLE: {title}\n\n"
        "For EVERY scene, design a SPECIFIC, LIVE, MULTI-OBJECT 3D ACTION scene so the viewer LITERALLY SEES "
        "every actor/object/action the voice says — ZERO boring single static icons!\n"
        "Choose the BEST `rig` per scene (vary them naturally across scenes!):\n"
        "- `story_flow_3d`: 3 animated 3D nodes connected by glowing energy beams + traveling data packets (WHO -> HOW -> RESULT, e.g. 'হ্যাকাররা' -> 'আমেরিকান এআই' -> 'জাল মুখ ও ক্রিপ্টো'). Provide 3 crisp `nodes`!\n"
        "- `dossier_scan_3d`: 3D angled news report / document scanned live by a glowing laser beam + orbiting evidence chips (e.g. 'WSJ প্রতিবেদন', 3 crisp `dossier_lines`, 2-3 `nodes`).\n"
        "- `breach_vault_3d`: animated 3D vault + rotating key OR lifting red/white barrier gate (set `center_stat` to `'barrier'` for open access/gate OR `'key_vault'` for key/vault breach!).\n"
        "- `shield_intercept_3d`: 3D glowing shield deflecting live incoming attack projectiles with shockwave rings.\n"
        "- `metric_impact_3d`: big animated 3D stat slab + ascending bars ONLY if a real literal number/$/% exists in that scene's narration (NEVER invent fake numbers like '5X'!).\n"
        "- `verdict_debate_3d`: twin floating 3D choice slabs + glowing rotating `?` for ending question (`left_label` vs `right_label`).\n\n"
        f"Allowed `icon_key` values (pick exact matching icon per node): [{allowed}]\n"
        f"{lang_rule}\n"
        "Rules: short punchy labels (<= 18 chars each, whole words!), exact story fidelity (NO generic filler!), optional `alert_color` hex (e.g. `#F43F5E` for danger, `#10B981` for free/safe, `#38BDF8` for tech).\n\n"
        f"Scenes:\n" + "\n".join(lines)
    )


def _attach_svg_data_uris(spec: LiveSceneRigSpec, accent: str, accent2: str, is_light: bool) -> dict[str, Any]:
    """Inline clean crisp 512x512 SVG strings for every node so Three.js CanvasTexture draws them instantaneously offline."""
    data = spec.model_dump()
    for node in data.get("nodes") or []:
        ik = _pick_icon(str(node.get("icon_key") or ""), str(node.get("label") or ""))
        node["icon_key"] = ik
        node["svg_markup"] = build_semantic_svg(ik, accent=accent, accent2=accent2, is_light=is_light)
    return data


_FALLBACK_ICON_POOL = (
    "megaphone_alert",
    "official_stamp",
    "calendar_date",
    "fake_notice",
    "privacy_shield",
    "tablet_news",
    "search_lens",
    "comment_bubble",
    "brain_ai",
    "globe_network",
)

_ALT_RIGS: tuple[LiveRigType, ...] = (
    "story_flow_3d",
    "dossier_scan_3d",
    "breach_vault_3d",
    "shield_intercept_3d",
    "verdict_debate_3d",
)


def _is_date_only_scene(text: str) -> bool:
    low = str(text or "").lower()
    return any(k in low for k in ("calendar", "জানুয়ারি", "জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর", "তারিখ", "মঙ্গলবার", "সোমবার", "বুধবার", "শুক্রবার")) and not any(k in low for k in ("$", "%", "million", "billion", "মিলিয়ন", "বিলিয়ন", "শতাংশ", "ডলার", "কোটি"))


def _dedupe_node_icons(nodes: list[StoryNode3D], vp: str) -> None:
    """Ensure sibling 3D cards inside one scene never show duplicate identical icons."""
    used: set[str] = set()
    for nd in nodes:
        ik = _pick_icon(nd.icon_key, f"{nd.label} {vp}")
        if ik in used:
            alt = next((c for c in _FALLBACK_ICON_POOL if c not in used), ik)
            ik = alt
        nd.icon_key = ik
        used.add(ik)


def _cache_file(title: str, scenes: list[dict[str, Any]], language: str) -> Path:
    sig = json.dumps(
        {
            "v": "live_story_v2",
            "lang": language,
            "title": title,
            "scenes": [
                {"o": s.get("order_no"), "n": str(s.get("narration_text") or "")[:120], "v": str(s.get("visual_prompt") or "")[:90]}
                for s in scenes
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]
    d = settings.assets_dir / "generated_3d"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"live_story_{digest}.json"


def build_live_3d_storyboards(
    scenes: list[dict[str, Any]],
    title: str,
    language: str = "bn",
    *,
    mode: str = "auto",
) -> dict[int, LiveSceneRigSpec]:
    """Generate dynamic multi-object live-3D storyboards via Gemini (or Ollama / smart semantic fallback)."""
    if not scenes:
        return {}

    cf = _cache_file(title, scenes, language)
    if mode != "off" and cf.exists():
        try:
            raw_cached = json.loads(cf.read_text(encoding="utf-8"))
            parsed = LiveStoryBundle.model_validate(raw_cached)
            return {int(s.order_no): s for s in parsed.scenes}
        except Exception:
            pass

    bundle: LiveStoryBundle | None = None
    if mode in {"auto", "gemini"} and ai_router.has_gemini():
        prompt = _build_storyboard_prompt(title, scenes, language)
        for role in ("director", "fast"):
            try:
                bundle = ai_router.gemini_structured(
                    prompt=prompt,
                    schema_cls=LiveStoryBundle,
                    model=get_model(role),
                    system_instruction="Output ONLY valid JSON matching LiveStoryBundle. Make every scene literal, vivid, and tightly matched to narration.",
                )
                if bundle and bundle.scenes:
                    break
            except Exception:
                bundle = None

    if bundle is None and mode in {"auto", "ollama"}:
        prompt = _build_storyboard_prompt(title, scenes, language)
        raw_ol = ai_router.ollama_generate_json(
            prompt=prompt,
            system="Output ONLY valid JSON matching the schema. Short Bangla/English labels only.",
            json_schema=LiveStoryBundle.model_json_schema(),
            timeout=65.0,
            temperature=0.35,
        )
        if raw_ol:
            try:
                bundle = LiveStoryBundle.model_validate(raw_ol)
            except Exception:
                bundle = None

    by_order: dict[int, LiveSceneRigSpec] = {}
    if bundle and bundle.scenes:
        for item in bundle.scenes:
            if item.alert_color and not _SAFE_HEX.match(item.alert_color):
                item.alert_color = ""
            by_order[int(item.order_no)] = item
        try:
            cf.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
        except Exception:
            pass

    total = len(scenes)
    out: dict[int, LiveSceneRigSpec] = {}
    prev_rig = ""
    flow_count = 0
    for idx, sc in enumerate(scenes):
        ono = int(sc["order_no"])
        spec = by_order.get(ono) or _deterministic_rig_for_scene(sc, idx, total, language)
        # Anti-hallucination guard: NEVER display fabricated stats like "5X" in metric_impact_3d
        # and NEVER turn a calendar date ("১ জানুয়ারি") into a growth bar chart!
        src_nums = f"{sc.get('narration_text') or ''} {sc.get('on_screen_headline') or ''} {sc.get('on_screen_subtext') or ''}"
        has_real_num = bool(re.search(r"[\d০-৯$%]", src_nums))
        if spec.rig == "metric_impact_3d" and (not has_real_num or _is_date_only_scene(src_nums)):
            spec = _deterministic_rig_for_scene(sc, idx, total, language)
            if spec.rig == "metric_impact_3d":
                spec.rig = "dossier_scan_3d" if _is_date_only_scene(src_nums) else "story_flow_3d"
        # Prevent consecutive duplicate rigs & cap `story_flow_3d` to max 2 scenes per reel!
        if idx < total - 1 and (
            spec.rig == prev_rig
            or (spec.rig == "story_flow_3d" and flow_count >= 2)
        ):
            for cand in _ALT_RIGS:
                if cand != prev_rig and cand != "verdict_debate_3d" and not (cand == "story_flow_3d" and flow_count >= 2):
                    spec.rig = cand
                    break
        prev_rig = spec.rig
        if spec.rig == "story_flow_3d":
            flow_count += 1
        # Guarantee dossier_scan_3d always has a context-matched icon + populated multi-line Bangla facts!
        if spec.rig == "dossier_scan_3d":
            dossier_icon = detect_semantic_object(
                str(sc.get("visual_prompt") or ""),
                str(sc.get("narration_text") or ""),
                str(sc.get("on_screen_headline") or ""),
            )
            if dossier_icon in {"chart_growth", "brain_ai"} and _is_date_only_scene(src_nums):
                dossier_icon = "calendar_date"
            elif dossier_icon == "brain_ai":
                dossier_icon = "tablet_news"
            if not spec.nodes:
                spec.nodes = [StoryNode3D(label=spec.left_label or spec.action_badge, icon_key=dossier_icon)]
            else:
                spec.nodes[0].icon_key = dossier_icon
            if not spec.dossier_lines:
                raw_narr = str(sc.get("narration_text") or "").strip()
                parts = [_trim_words(s, 44) for s in re.split(r"[।.!?\n]+", raw_narr) if len(s.strip()) >= 8]
                if len(parts) < 2:
                    parts.extend([_trim_words(k, 38) for k in str(sc.get("on_screen_subtext") or "").split(",") if len(k.strip()) >= 3])
                spec.dossier_lines = [p for p in parts if p][:4]
            else:
                spec.dossier_lines = [_trim_words(ln, 48) for ln in spec.dossier_lines if _trim_words(ln, 48)][:4]
        spec.action_badge = _trim_words(spec.action_badge or str(sc.get("on_screen_headline") or ""), 24)
        spec.left_label = _trim_words(spec.left_label, 18)
        spec.right_label = _trim_words(spec.right_label, 18)
        for nd in spec.nodes:
            nd.label = _trim_words(nd.label, 18)
            nd.sub = _trim_words(nd.sub, 20)
        _dedupe_node_icons(spec.nodes, str(sc.get("visual_prompt") or ""))
        out[ono] = spec
    return out


def serialize_live_story(spec: LiveSceneRigSpec, accent: str, accent2: str, is_light: bool) -> dict[str, Any]:
    return _attach_svg_data_uris(spec, accent=accent, accent2=accent2, is_light=is_light)
