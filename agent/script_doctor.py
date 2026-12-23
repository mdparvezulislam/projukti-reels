"""Research-backed 3-stage Script Doctor: FactSheet extraction + BUT/THEREFORE spine + De-AI Critic/Rewriter.

Synthesizes proven open-source frameworks:
- Spotlight-Revenue/short-form-video-script-writer (0-3s hook, open loop, 5-7s re-hooks, PAS/BAB/HVC)
- Trey Parker's "BUT / THEREFORE" causal storytelling (Fireship / Cleo Abram / MKBHD / Ali Abdaal)
- smixs/visual-skills + naqashafzal/AI-Content-Studio (Two-Pass Writer -> Ruthless Critic/Editor loop)
- artemnovitckii/content-skills (De-AI humanizer, cliché blacklist, sentence burstiness)
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.ai_router import ai_router
from core.model_registry import get_model
from core.models import GeneratedScript

logger = logging.getLogger(__name__)

NarrativeFramework = Literal[
    "but_therefore_tech",
    "fireship_breakdown",
    "mkbhd_verdict",
    "cleo_wonder",
    "pas_problem_fix",
    "bab_before_after",
    "story_turn",
]

# Statistical AI-slop clichés commonly emitted in Bangla & English tech scripts
BANNED_BN_AI_CLICHES: tuple[str, ...] = (
    "চলুন জেনে নেওয়া যাক",
    "চলুন জেনে নেওয়া যাক",
    "আজকের এই ভিডিওতে",
    "আর দেরি না করে",
    "দারুণ একটি আশীর্বাদ",
    "অবিশ্বাস্য পরিবর্তন",
    "নিমেষেই কমিয়ে দেবে",
    "নিমেষেই কমিয়ে দেবে",
    "দেখলে অবাক হবেন",
    "এক ছাদের নিচে",
    "সংক্ষেপে বলতে গেলে",
    "সব মিলিয়ে যারা নিয়মিত",
    "সব মিলিয়ে যারা নিয়মিত",
    "সেই ধারাবাহিকতায়",
    "সেই ধারাবাহিকতায়",
    "এমনভাবে সাজানো হয়েছে",
    "এমনভাবে সাজানো হয়েছে",
    "কিন্তু এর পেছনের মূল রহস্য কী",
    "মূল রহস্য কী",
    "বাস্তবে এর মানে কী দাঁড়ায়",
    "প্রযুক্তি দুনিয়ায় বড় পরিবর্তন",
    "প্রযুক্তি দুনিয়ায় বড় পরিবর্তন",
    "নির্দিষ্ট হার্ডওয়্যার কনফিগারেশন",
    "ডিসেন্ট জিপিইউ",
    "গেম চেঞ্জার",
    "বিপ্লব ঘটিয়ে",
    "বিপ্লব ঘটিয়ে",
)

BANNED_EN_AI_CLICHES: tuple[str, ...] = (
    "game-changer",
    "game changer",
    "revolutionize",
    "delve",
    "tapestry",
    "in conclusion",
    "it's important to note",
    "let's dive in",
    "without further ado",
    "at the end of the day",
    "here's the thing",
    "needless to say",
)

FRAMEWORK_GUIDES: dict[NarrativeFramework, str] = {
    "but_therefore_tech": (
        "BUT/THEREFORE TECH (Trey Parker + Fireship): "
        "[Status quo/Hook] -> BUT [exact pain/bottleneck] -> THEREFORE [what this tool/update actually does] -> "
        "HOW [real mechanism/spec/number] -> BUT [honest catch/limit] -> THEREFORE [clear verdict + who should care]."
    ),
    "fireship_breakdown": (
        "FIRESHIP HIGH-VELOCITY: Fast deadpan precision. Open with a sharp contrast, explain the real technical win "
        "with concrete numbers/commands/benchmarks, expose the real trade-off without hype, end with a witty honest takeaway."
    ),
    "mkbhd_verdict": (
        "MKBHD HONEST VERDICT: Lead with what actually stands out in real use, test hype against price/specs/caveats, "
        "separate 'Worth it for X' vs 'Skip if Y', close with one sharp buyer/user question."
    ),
    "cleo_wonder": (
        "CLEO ABRAM WONDER: Start with ONE vivid curiosity hook, explain the science/engineering simply using ONE "
        "everyday analogy, show what changed right now, reveal the real-world bottleneck, end on the concrete future impact."
    ),
    "pas_problem_fix": (
        "PAS (Problem -> Agitate -> Solution): Name the exact frustrating problem in sentence 1, sharpen what it costs "
        "in time/money/errors, reveal the exact practical solution step-by-step with proof/caveat, end with action."
    ),
    "bab_before_after": (
        "BAB (Before -> After -> Bridge): Show the messy slow 'Before', flash the fast clean 'After' with real numbers, "
        "walk through the concrete 'Bridge' (exact steps/mechanism + caveat), end with a crisp comparison question."
    ),
    "story_turn": (
        "STORY TURN: Open mid-action with stakes, build tension using BUT (obstacle) -> THEREFORE (clever choice), "
        "deliver a genuine twist or realization, close with an earned human moral/reflection."
    ),
}


class FactSheet(BaseModel):
    """Concrete verified insight sheet extracted from source content before drafting a script."""

    framework: NarrativeFramework = "but_therefore_tech"
    core_hook_angle: str = Field(min_length=8, max_length=180)
    pain_or_problem: str = Field(min_length=8, max_length=200)
    how_it_works_simply: str = Field(min_length=10, max_length=260)
    concrete_facts: list[str] = Field(min_length=1, max_length=7)
    real_catch_or_limit: str = Field(min_length=5, max_length=200)
    who_benefits: str = Field(min_length=5, max_length=160)
    who_should_skip: str = Field(min_length=5, max_length=160)
    everyday_analogy: str = Field(default="", max_length=180)
    specific_debate_question: str = Field(min_length=8, max_length=160)


class ScriptScorecard(BaseModel):
    """Objective 5-dimension editorial scorecard (50 points total)."""

    hook_power: int = Field(ge=1, le=10)
    fact_depth: int = Field(ge=1, le=10)
    but_therefore_flow: int = Field(ge=1, le=10)
    human_spoken_flow: int = Field(ge=1, le=10)
    payoff_and_cta: int = Field(ge=1, le=10)
    weak_lines: list[str] = Field(default_factory=list, max_length=12)
    editor_notes: str = Field(default="", max_length=800)

    @property
    def total(self) -> int:
        return (
            self.hook_power
            + self.fact_depth
            + self.but_therefore_flow
            + self.human_spoken_flow
            + self.payoff_and_cta
        )


def find_ai_cliches(script: GeneratedScript) -> list[str]:
    """Deterministically detect robotic AI-slop clichés in Bangla or English narration."""
    blob = " ".join(s.narration_text for s in script.scenes)
    low = blob.lower()
    hits: list[str] = []
    for phrase in BANNED_BN_AI_CLICHES:
        if phrase in blob:
            hits.append(phrase)
    for phrase in BANNED_EN_AI_CLICHES:
        if re.search(rf"\b{re.escape(phrase)}\b", low):
            hits.append(phrase)
    return hits


def human_spoken_rules_block(language: Literal["bn", "en"], studio: str = "প্রযুক্তি রিলস") -> str:
    """Return universal De-AI human storyteller instructions for all video formats."""
    if language == "bn":
        return (
            "VOICE & STORYTELLING RULES (HUMAN DHAKA-BHAI CREATOR, ZERO AI-SLOP):\n"
            "- Speak like a smart, calm Bangladeshi friend explaining a genuinely useful discovery over tea — natural everyday spoken Dhaka Bangla, NEVER textbook news-reader prose or robotic translation.\n"
            "- BUT / THEREFORE SPINE (Trey Parker / Fireship / MKBHD): Connect every scene to the next with CONFLICT ('কিন্তু...', 'সমস্যাটা হলো...', 'আসল টুইস্ট হলো...') or CONSEQUENCE ('তাই...', 'ফলে...', 'এর মানে দাঁড়ায়...'). NEVER write an 'এবং তারপর...' feature list!\n"
            "- VARY SENTENCE LENGTH (BURSTINESS): Mix crisp 3-6 word punch lines with natural 10-16 word explanations. Keep sentences tight for easy breathing & natural TTS cadence (use commas/periods, avoid '...' drag).\n"
            "- CONCRETE > VAGUE: Name exact numbers, specs, prices (USD -> 'ডলার', never 'টাকা'), OS/limits, real trade-offs, and who benefits vs who should skip! NEVER say vague fluff like 'ডিসেন্ট জিপিইউ', 'নির্দিষ্ট কনফিগারেশন', or 'বড় পরিবর্তন আনবে'.\n"
            "- STRICTLY BANNED AI CLICHÉS: NEVER use 'চলুন জেনে নেওয়া যাক', 'আজকের এই ভিডিওতে', 'আর দেরি না করে', 'দারুণ একটি আশীর্বাদ', 'দেখলে অবাক হবেন', 'এক ছাদের নিচে', 'নিমেষেই কমিয়ে দেবে', 'সংক্ষেপে বলতে গেলে', 'সব মিলিয়ে যারা নিয়মিত', 'কিন্তু এর পেছনের মূল রহস্য কী', 'গেম চেঞ্জার', 'বিপ্লব ঘটিয়ে'.\n"
            f"- BRANDING: Only mention '{studio}' naturally if needed — never invent third-party channels."
        )
    return (
        "VOICE & STORYTELLING RULES (HUMAN CREATOR, ZERO AI-SLOP):\n"
        "- Sound like a sharp friend speaking directly into a mic, not an essay or press release.\n"
        "- BUT / THEREFORE SPINE: Link scenes via conflict ('But...', 'The catch is...') or consequence ('So...', 'Which means...'). Never write an 'And then...' feature list.\n"
        "- Vary sentence length dramatically (short 3-6 word punches mixed with clean explanations).\n"
        "- Ground every claim in exact numbers, specs, prices, real limitations, and who should use vs skip it.\n"
        "- BANNED: 'game-changer', 'revolutionize', 'delve', 'tapestry', 'in conclusion', 'let's dive in', 'without further ado', 'at the end of the day'."
    )


def extract_fact_sheet(
    title: str,
    raw_text: str,
    genre: str = "tech",
    language: Literal["bn", "en"] = "bn",
) -> FactSheet | None:
    """Stage 0: Extract concrete verified facts, catch, analogy & narrative framework before drafting."""
    if not ai_router.has_gemini():
        return None
    src = (raw_text or "").strip()[:5000]
    prompt = (
        f"You are a senior tech research editor preparing a BRIEF for a human short-form scriptwriter.\n"
        f"Title: {title}\nGenre: {genre}\nTarget Language: {language}\n"
        f"Source Text:\n{src}\n\n"
        "Extract ONLY verified, concrete information from the source (never invent fake specs or unrelated examples!):\n"
        "- framework: pick best fit from but_therefore_tech, fireship_breakdown, mkbhd_verdict, cleo_wonder, pas_problem_fix, bab_before_after, story_turn.\n"
        "- core_hook_angle: the #1 scroll-stopping surprising truth or pain point.\n"
        "- pain_or_problem: what real problem or cost viewers face right now.\n"
        "- how_it_works_simply: 1-2 crisp sentences explaining HOW it actually works in plain words.\n"
        "- concrete_facts: 3-7 exact facts, numbers, languages, prices, limits, license, OS, platforms, or commands FROM the source.\n"
        "- real_catch_or_limit: the honest downside, requirement, cost, or caveat (be specific!).\n"
        "- who_benefits & who_should_skip: crisp practical guidance.\n"
        "- everyday_analogy: one simple real-life comparison strictly matching this topic.\n"
        "- specific_debate_question: one sharp topic-specific question worth commenting on (NOT generic 'আপনার মতামত কী?')."
    )
    try:
        return ai_router.gemini_structured(
            prompt=prompt,
            schema_cls=FactSheet,
            model=get_model("fast"),
        )
    except Exception as exc:
        logger.debug("FactSheet extraction skipped: %s", exc)
        return None


def format_fact_sheet_prompt_block(fs: FactSheet | None) -> str:
    """Format an extracted FactSheet into a tight writer-brief block."""
    if fs is None:
        return ""
    guide = FRAMEWORK_GUIDES.get(fs.framework, FRAMEWORK_GUIDES["but_therefore_tech"])
    facts_txt = "\n".join(f"  - {f}" for f in fs.concrete_facts)
    return (
        f"\nVERIFIED FACT SHEET (USE THESE EXACT FACTS — ZERO VAGUE FILLER!):\n"
        f"- Narrative Framework: {guide}\n"
        f"- #1 Hook Angle: {fs.core_hook_angle}\n"
        f"- Real Problem: {fs.pain_or_problem}\n"
        f"- How It Works Simply: {fs.how_it_works_simply}\n"
        f"- Concrete Facts & Numbers:\n{facts_txt}\n"
        f"- Honest Catch / Limit: {fs.real_catch_or_limit}\n"
        f"- Who Benefits: {fs.who_benefits}\n"
        f"- Who Should Skip: {fs.who_should_skip}\n"
        f"- Simple Analogy: {fs.everyday_analogy}\n"
        f"- Ending Debate Question: {fs.specific_debate_question}\n"
    )


def score_script_draft(
    script: GeneratedScript,
    fact_sheet: FactSheet | None = None,
    source_text: str = "",
) -> tuple[ScriptScorecard | None, list[str]]:
    """Stage 2a: Audit draft with Gemini Critic + deterministic cliché scanner."""
    cliches = find_ai_cliches(script)
    if not ai_router.has_gemini():
        return None, cliches

    lines = "\n".join(
        f"S{s.order_no:02d} [{s.on_screen_headline} | {s.on_screen_subtext}]: {s.narration_text}"
        for s in script.scenes
    )
    facts_ctx = format_fact_sheet_prompt_block(fact_sheet) if fact_sheet else (source_text[:1200] if source_text else "")
    prompt = (
        "You are a ruthless short-form video Script Doctor (in the style of Fireship, MKBHD, Ali Abdaal & top Bangladeshi tech creators).\n"
        "Grade this draft HONESTLY from 1-10 on each metric (do NOT inflate scores — a vague AI draft deserves 4-6!):\n"
        "1. hook_power: Does Scene 1 stop scrolling in 0-3s with a sharp pain/contrast/curiosity gap? Zero slow warm-up?\n"
        "2. fact_depth: Does EVERY scene pack real value, exact numbers/specs/caveats, and teach something genuinely useful (no empty hype)?\n"
        "3. but_therefore_flow: Do scenes connect logically via BUT/THEREFORE (conflict -> consequence), NOT an 'And then...' list?\n"
        "4. human_spoken_flow: Does it sound like a real smart Bangladeshi friend speaking smoothly out loud? Zero robotic clichés, varied sentence lengths?\n"
        "5. payoff_and_cta: Does it end with a crisp honest verdict (who should use vs skip) + ONE specific debate question?\n"
        f"\nDetected Clichés (auto-scan): {cliches or 'none'}\n"
        "(STRICT RULE: if any cliché is detected, human_spoken_flow MUST be <= 5; if vague filler replaces exact specs, fact_depth MUST be <= 6!)\n"
        f"\nSource Fact Brief:\n{facts_ctx}\n"
        f"\nDRAFT SCRIPT ({script.title}):\n{lines}\n"
        "Return honest integer scores, list up to 6 specific weak lines/flaws, and give concrete rewrite notes."
    )
    for role in ("director", "fast"):
        try:
            card = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=ScriptScorecard,
                model=get_model(role),
            )
            return card, cliches
        except Exception:
            continue
    return None, cliches


def critique_and_upgrade_script(
    script: GeneratedScript,
    fact_sheet: FactSheet | None = None,
    source_text: str = "",
    genre: str = "tech",
    visual_style: str = "explainer_clone",
    min_accept_score: int = 43,
) -> tuple[GeneratedScript, dict[str, Any]]:
    """Stage 2 (Critic -> Rewriter): Automatically rewrite weak drafts until human, sharp & deeply helpful."""
    before_card, before_cliches = score_script_draft(script, fact_sheet=fact_sheet, source_text=source_text)
    audit: dict[str, Any] = {
        "before_score": before_card.total if before_card else None,
        "before_breakdown": before_card.model_dump() if before_card else None,
        "before_cliches": before_cliches,
        "rewritten": False,
        "after_score": before_card.total if before_card else None,
        "after_cliches": before_cliches,
    }

    if not ai_router.has_gemini():
        return script, audit

    needs_rewrite = (
        bool(before_cliches)
        or before_card is None
        or before_card.total < min_accept_score
        or min(
            before_card.hook_power,
            before_card.fact_depth,
            before_card.but_therefore_flow,
            before_card.human_spoken_flow,
            before_card.payoff_and_cta,
        )
        < 8
    )
    if not needs_rewrite:
        return script, audit

    lang: Literal["bn", "en"] = "en" if script.language == "en" else "bn"
    flaws_txt = "\n".join(f"- {w}" for w in (before_card.weak_lines if before_card else []))
    cliche_txt = ", ".join(before_cliches) if before_cliches else "none"
    notes_txt = before_card.editor_notes if before_card else "Replace vague phrasing with crisp concrete value."
    fact_block = format_fact_sheet_prompt_block(fact_sheet)
    is_long = visual_style == "deep_dive_long"

    rewrite_prompt = (
        f"You are an elite human scriptwriter & Script Doctor rewriting a weak AI draft into a 46+/50 viral, genuinely HELPFUL short-form video script!\n"
        f"Genre: {genre} | Style: {visual_style} | Language: {lang} | Exact scene count: {len(script.scenes)}\n"
        f"{human_spoken_rules_block(lang)}\n"
        f"{fact_block}\n"
        f"CRITICAL FLAWS TO FIX RIGHT NOW:\n"
        f"- Detected AI clichés to DELETE completely: {cliche_txt}\n"
        f"- Weak lines flagged by editor:\n{flaws_txt or '- Generic pacing & low fact density'}\n"
        f"- Editor notes: {notes_txt}\n\n"
        "REWRITE REQUIREMENTS:\n"
        f"1. Keep EXACTLY {len(script.scenes)} scenes (order_no 1..{len(script.scenes)}). Preserve template_type='hook_title_card' on Scene 1 and 'cta_outro_card' on final scene.\n"
        "2. Scene 1 MUST hit the viewer with an immediate surprising fact, contrast, or sharp pain point in the first sentence.\n"
        "3. Every single scene MUST deliver a NEW concrete point (no repeating S01 in S06/S07!). Connect scenes smoothly via 'কিন্তু...', 'সমস্যাটা হলো...', 'তাই...', 'ফলে...' (BUT / THEREFORE flow!).\n"
        "4. Include the REAL catch/limitation & exact specs/numbers/pricing (USD -> 'ডলার', never 'টাকা') — NEVER vague placeholders!\n"
        "5. STRICT TOPIC-ONLY: Do NOT invent unrelated commands, emails, cake examples, or fake numbers not in the source/draft.\n"
        "6. NEVER write internal template names (`hook_title_card`, `comparison_split_card`, etc.) in `on_screen_headline` or `on_screen_subtext`.\n"
        "7. Keep on_screen_headline ultra-short (2-5 crisp words) and on_screen_subtext concise (2-3 real fact fragments).\n"
        f"8. Target {'~24-34 words per scene (95-145s total)' if is_long else '~16-24 crisp words per scene (45-70s total)'} so voiceover feels effortless & punchy.\n"
        "9. End with ONE honest verdict + ONE sharp debate question directly tied to this topic.\n\n"
        f"SOURCE CONTEXT (for grounding facts):\n{source_text[:2800]}\n\n"
        f"WEAK DRAFT TO UPGRADE:\n{json.dumps(script.model_dump(), ensure_ascii=False)}"
    )

    upgraded: GeneratedScript | None = None
    for role in ("director", "script"):
        try:
            cand = ai_router.gemini_structured(
                prompt=rewrite_prompt,
                schema_cls=GeneratedScript,
                model=get_model(role),
            )
            if cand and len(cand.scenes) >= max(2, len(script.scenes) - 1):
                upgraded = cand
                break
        except Exception as exc:
            logger.debug("Script Doctor rewrite (%s) failed: %s", role, exc)

    if upgraded is None:
        return script, audit

    after_card, after_cliches = score_script_draft(upgraded, fact_sheet=fact_sheet, source_text=source_text)
    before_tot = before_card.total if before_card else 0
    after_tot = after_card.total if after_card else before_tot

    # Accept rewrite if it improved score, removed clichés, or had no prior baseline score
    if (
        before_card is None
        or after_tot >= before_tot
        or len(after_cliches) < len(before_cliches)
    ):
        audit["rewritten"] = True
        audit["after_score"] = after_tot
        audit["after_breakdown"] = after_card.model_dump() if after_card else None
        audit["after_cliches"] = after_cliches
        return upgraded, audit

    return script, audit
