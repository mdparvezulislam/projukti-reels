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
    "step_by_step_tutorial",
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
    "তাই সমাধান হিসেবে",
    "আসল ঝামেলা হলো",
    "সমস্যাটা হলো,",
    "উদাসীনরা এটি স্কিপ",
    "এটি স্কিপ করতে পারেন",
    "এটি স্কিপ করুন",
    "কার জন্য দরকারি?",
    "স্রেফ কল্পনাপ্রসূত",
    "কনফিউজড হয়ে যান",
    "কনফিউজড হয়ে যান",
    "সাধারণ মানুষ ও শিক্ষার্থীরা",
    "আসল বৈজ্ঞানিক সত্যতা",
    "কারা দেখবেন?",
    "এর মানে দাঁড়ায়",
    "এর মানে দাঁড়ায়",
    "বাস্তব পরিস্থিতি হলো",
    "কারণটা হলো",
    "আসল ঝামেলাটা হলো",
    "সোজা কথায়",
    "সোজা কথায়",
    "তবে হ্যাঁ,",
    "এক কথায়",
    "এক কথায়",
    "ফলাফলস্বরূপ",
    "পরিশেষে",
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
    "step_by_step_tutorial": (
        "STEP-BY-STEP TUTORIAL (Goal -> Mistake -> Exact Steps -> Caveat -> Action): "
        "Open with the concrete result viewers will get, expose the #1 beginner mistake, walk through crisp numbered actionable steps "
        "with real commands/settings/specs strictly from this topic, flag the honest caveat or requirement, end with a quick recap + 'লিংক প্রথম কমেন্টে' cue if a tool/repo exists."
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


_BN_DIGITS_TR = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_FACT_NUM_RE = re.compile(r"\b\d{2,6}(?:\.\d+)?\b")
_IGNORE_NUMS = {"10", "15", "20", "30", "45", "60", "80", "90", "100", "2024", "2025", "2026", "2027"}


def audit_script_facts(
    script: GeneratedScript,
    *,
    fact_sheet: FactSheet | None = None,
    source_text: str = "",
) -> dict[str, Any]:
    """Deterministically verify concrete multi-digit numbers in narration exist in source/FactSheet."""
    ref_parts = [source_text or ""]
    if fact_sheet:
        ref_parts.extend(fact_sheet.concrete_facts)
        ref_parts.append(fact_sheet.how_it_works_simply)
        ref_parts.append(fact_sheet.real_catch_or_limit)
    ref_norm = " ".join(ref_parts).translate(_BN_DIGITS_TR).replace(",", "")
    ref_nums = set(_FACT_NUM_RE.findall(ref_norm))

    script_blob = " ".join(
        f"{s.narration_text} {s.on_screen_headline} {s.on_screen_subtext}" for s in script.scenes
    ).translate(_BN_DIGITS_TR).replace(",", "")
    script_nums = sorted(set(_FACT_NUM_RE.findall(script_blob)))

    unverified: list[str] = []
    for n in script_nums:
        if n in _IGNORE_NUMS or n in ref_nums:
            continue
        if any(n in rn for rn in ref_nums) or n in ref_norm:
            continue
        unverified.append(n)

    passed = len(unverified) == 0 or not ref_nums
    return {
        "passed": passed,
        "verified_count": len(script_nums) - len(unverified),
        "unverified_numbers": unverified[:8],
    }


def find_duplicate_phrases(script: GeneratedScript) -> list[str]:
    """Detect repeated scene starter bridges and duplicate/near-duplicate scenes."""
    issues: list[str] = []
    starters: dict[str, list[int]] = {}
    token_sets: list[tuple[int, set[str]]] = []
    stop = {"এটি", "এবং", "কিন্তু", "তবে", "তার", "এই", "একটি", "জন্য", "করে", "হয়ে", "হয়ে", "নিয়ে", "নিয়ে", "থেকে", "যায়", "যায়", "আর", "ও", "the", "and", "for", "with", "that", "this"}
    for sc in script.scenes:
        words = [w.strip(".,!?;:|।—–-") for w in str(sc.narration_text or "").split() if w.strip()]
        if len(words) >= 2:
            st2 = f"{words[0]} {words[1]}".lower()
            starters.setdefault(st2, []).append(int(sc.order_no))
        toks = {w.lower() for w in words if len(w) >= 3 and w.lower() not in stop}
        for prev_no, prev_toks in token_sets:
            if toks and prev_toks:
                ov = len(toks & prev_toks) / max(1, min(len(toks), len(prev_toks)))
                if ov >= 0.45:
                    issues.append(f"Duplicate idea overlap ({int(ov*100)}%) between S{prev_no:02d} and S{int(sc.order_no):02d}")
        token_sets.append((int(sc.order_no), toks))
    for st2, nos in starters.items():
        if len(nos) >= 2:
            issues.append(f"Repeated starter '{st2}' in scenes {nos}")
    return issues[:6]


def find_long_screen_text(script: GeneratedScript) -> list[str]:
    """Enforce 90% 3D icons / 10% on-screen text by flagging cluttered headlines or subtexts."""
    cluttered: list[str] = []
    for sc in script.scenes:
        hw = len(str(sc.on_screen_headline or "").split())
        sw = len(str(sc.on_screen_subtext or "").split())
        if hw > 5:
            cluttered.append(f"S{int(sc.order_no):02d} headline too long ({hw} words, max 4)")
        if sw > 9:
            cluttered.append(f"S{int(sc.order_no):02d} subtext too cluttered ({sw} words, keep crisp)")
    return cluttered[:6]


def human_spoken_rules_block(language: Literal["bn", "en"], studio: str = "প্রযুক্তি রিলস") -> str:
    """Return universal De-AI human storyteller instructions for all video formats."""
    if language == "bn":
        return (
            "VOICE & STORYTELLING RULES (HUMAN DHAKA-BHAI CREATOR, ZERO AI-SLOP, ZERO DUPLICATES):\n"
            "- Speak like a warm, sharp Bangladeshi friend explaining something genuinely fascinating over tea — everyday natural spoken Dhaka Bangla that ANY viewer instantly understands on first listen.\n"
            "- MATCH STRUCTURE TO TOPIC (NO COOKBOOK TEMPLATES!):\n"
            "  * Science / Space / Wonder / News: Shocking hook -> What it actually is (exact name/data!) -> Everyday simple analogy -> How scientists saw/measured it -> Mind-blowing number/fact -> Warm ending + fun comment question. NEVER force fake 'সমস্যাটা হলো' or 'স্কিপ করতে পারেন' onto wonder/space/news stories!\n"
            "  * Tech / AI Tool: Direct pain/hook -> Exact capability -> Simple how-it-works -> Honest catch/limit -> Best practical use -> Specific A-vs-B debate question.\n"
            "  * Security / Scam Alert: Urgent hook -> Exact affected scale -> How it works -> 1-2 concrete safety steps -> Quick check question.\n"
            "- ZERO DUPLICATION: NEVER repeat the same sentence starter across scenes (no repeated 'সমস্যাটা হলো', 'আসল ঝামেলা হলো', 'কিন্তু আসল'). Every scene MUST introduce ONE fresh, distinct fact or step — zero rephrasing the previous scene!\n"
            "- 90% 3D ICONS / 10% TEXT: Keep `on_screen_headline` ultra-short (2-4 crisp Bangla words MAX) and `on_screen_subtext` tiny (1-2 short keywords, <= 38 chars). Bottom captions display the spoken narration, while animated 3D icons visualize EVERY spoken object!\n"
            "- HOOK DISCIPLINE (0-3s): Scene 1 MUST be <= 18 punchy words with a surprising fact, number, or visual image — zero warm-up!\n"
            "- CRISP NATURAL FLOW: Mix short 4-6 word punch lines with easy 10-14 word explanations. Zero typos (always 'ডেস্কটপ', 'সিকিউরিটি', 'প্ল্যাটফর্ম', 'ব্যবহার'). USD -> 'ডলার', never 'টাকা'.\n"
            "- STRICTLY BANNED AI CLICHÉS: NEVER use 'চলুন জেনে নেওয়া যাক', 'আজকের এই ভিডিওতে', 'আর দেরি না করে', 'আসল ঝামেলা হলো', 'সমস্যাটা হলো,', 'উদাসীনরা এটি স্কিপ', 'কনফিউজড হয়ে যান', 'সাধারণ মানুষ ও শিক্ষার্থীরা', 'স্রেফ কল্পনাপ্রসূত', 'গেম চেঞ্জার', 'বিপ্লব ঘটিয়ে'.\n"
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
        "- framework: pick best fit from but_therefore_tech, fireship_breakdown, mkbhd_verdict, cleo_wonder, pas_problem_fix, bab_before_after, step_by_step_tutorial, story_turn.\n"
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


def find_visual_readiness_issues(script: GeneratedScript) -> list[str]:
    """Flag scenes whose card text or visual prompt won't render cleanly on 3D/SVG templates."""
    issues: list[str] = []
    for s in script.scenes:
        head_words = s.on_screen_headline.split()
        if len(head_words) > 6:
            issues.append(f"S{s.order_no:02d}: headline too long ({len(head_words)} words) for crisp 3D card")
        sub = s.on_screen_subtext.strip()
        if s.template_type != "code_diff_card" and len(sub) > 72:
            issues.append(f"S{s.order_no:02d}: subtext too long ({len(sub)} chars); use 2-4 short comma-separated keywords")
        if len(s.visual_prompt.strip().split()) < 2:
            issues.append(f"S{s.order_no:02d}: visual_prompt lacks a concrete 3D/SVG object metaphor")
    return issues


def score_script_draft(
    script: GeneratedScript,
    fact_sheet: FactSheet | None = None,
    source_text: str = "",
) -> tuple[ScriptScorecard | None, list[str]]:
    """Stage 2a: Audit draft with Gemini Critic + deterministic cliché & visual-readiness scanner."""
    cliches = find_ai_cliches(script)
    dupes = find_duplicate_phrases(script)
    cluttered = find_long_screen_text(script)
    vis_issues = find_visual_readiness_issues(script)
    all_flags = [*cliches, *dupes, *cluttered, *vis_issues]
    if not ai_router.has_gemini():
        return None, all_flags

    lines = "\n".join(
        f"S{s.order_no:02d} [{s.on_screen_headline} | {s.on_screen_subtext}]: {s.narration_text}"
        for s in script.scenes
    )
    facts_ctx = format_fact_sheet_prompt_block(fact_sheet) if fact_sheet else (source_text[:1200] if source_text else "")
    prompt = (
        "You are a ruthless short-form video Script Doctor (in the style of Fireship, MKBHD, Cleo Abram & top Bangladeshi creators).\n"
        "Grade this draft HONESTLY from 1-10 on each metric (do NOT inflate scores — a vague AI draft deserves 4-6!):\n"
        "1. hook_power: Does Scene 1 stop scrolling in 0-3s with a sharp surprising fact, visual wonder, or pain point? Zero slow warm-up?\n"
        "2. fact_depth: Does EVERY scene add a NEW concrete detail (names, numbers, how it works, simple analogy) with ZERO fluff or repeated scenes?\n"
        "3. but_therefore_flow: Do scenes flow smoothly and logically with varied natural bridges suited to THIS topic (never forced 'স্কিপ করুন' on space/wonder news!)?\n"
        "4. human_spoken_flow: Does it sound like a real smart Bangladeshi friend speaking clearly & warmly out loud? Easy for anyone to understand?\n"
        "5. payoff_and_cta: Does it end memorably with ONE specific fun/debate question worth commenting on?\n"
        f"\nDetected Clichés (auto-scan): {cliches or 'none'}\n"
        f"Detected Duplicates / Repeated Starters: {dupes or 'none'}\n"
        f"Cluttered On-Screen Text (violates 90% Icons / 10% Text): {cluttered or 'none'}\n"
        "(STRICT RULE: if any cliché or duplicate is detected, human_spoken_flow MUST be <= 5!)\n"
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
            return card, all_flags
        except Exception:
            continue
    return None, all_flags


# Everyday spoken Bangladeshi Bangla replacements for stiff bookish / AI-translated phrasing
BOOKISH_TO_NATURAL_BN: tuple[tuple[str, str], ...] = (
    ("মিউজিক্যাল ট্র্যাক", "মিউজিক ট্র্যাক"),
    ("জেনারেট করতে সক্ষম", "বানাতে পারে"),
    ("তৈরি করতে সক্ষম", "বানাতে পারে"),
    ("প্রস্তুত করতে সক্ষম", "বানাতে পারে"),
    ("ব্যবহার করতে সক্ষম", "ব্যবহার করতে পারে"),
    ("করতে সক্ষম", "করতে পারে"),
    ("হতে সক্ষম", "হতে পারে"),
    ("স্বয়ংক্রিয়ভাবে", "নিজে নিজেই"),
    ("স্বয়ংক্রিয়ভাবে", "নিজে নিজেই"),
    ("অবিশ্বাস্যভাবে", "অবাক করার মতো"),
    ("উল্লেখযোগ্যভাবে", "অনেকটাই"),
    ("ক্রমবর্ধমান", "দিনে দিনে বাড়তে থাকা"),
    ("ব্যবহারকারীরা", "ইউজাররা"),
    ("ব্যবহারকারী", "ইউজার"),
    ("প্রক্রিয়াটি", "কাজটা"),
    ("প্রক্রিয়াটি", "কাজটা"),
    ("প্রক্রিয়া", "কাজ"),
    ("প্রক্রিয়া", "কাজ"),
    ("প্রতিবন্ধকতা", "বাধা"),
    ("বাস্তবায়ন", "কাজে লাগানো"),
    ("বাস্তবায়ন", "কাজে লাগানো"),
    ("পরবর্তীকালে", "পরে"),
    ("প্রারম্ভিক", "শুরুর"),
    ("পরিলক্ষিত", "দেখা যাচ্ছে"),
    ("উপলব্ধ", "পাওয়া যায়"),
    ("প্রদান করে", "দেয়"),
    ("গ্রহণ করে", "নেয়"),
    ("ব্যয় করে", "খরচ করে"),
    ("ব্যয় করে", "খরচ করে"),
    ("অভিনব", "একদম নতুন"),
    ("উদ্ভাবনী", "নতুন"),
    ("বৈপ্লবিক", "বড় বদল আনা"),
    ("যথার্থ", "সঠিক"),
    ("দূরবর্তী", "দূরের"),
    ("অত্যন্ত", "খুবই"),
    ("দীর্ঘ সময়", "অনেক সময়"),
    ("দীর্ঘ সময়", "অনেক সময়"),
    ("দীর্ঘ", "লম্বা"),
    ("সক্ষম", "পারে"),
)


def naturalize_bangla_script_text(text: str) -> str:
    """Convert stiff AI/bookish Bangla words into natural everyday Bangladeshi spoken Bangla."""
    out = str(text or "")
    for bad, good in BOOKISH_TO_NATURAL_BN:
        if bad in out:
            out = out.replace(bad, good)
    return re.sub(r"\s+", " ", out).strip()


def critique_and_upgrade_script(
    script: GeneratedScript,
    fact_sheet: FactSheet | None = None,
    source_text: str = "",
    genre: str = "tech",
    visual_style: str = "explainer_clone",
    min_accept_score: int = 45,
    max_rounds: int = 3,
) -> tuple[GeneratedScript, dict[str, Any]]:
    """Stage 2 (Iterative Critic -> Rewriter): Run up to 3 targeted passes chasing 45-50/50 quality."""
    best_script = script
    best_card, best_cliches = score_script_draft(script, fact_sheet=fact_sheet, source_text=source_text)
    audit: dict[str, Any] = {
        "before_score": best_card.total if best_card else None,
        "before_breakdown": best_card.model_dump() if best_card else None,
        "before_cliches": best_cliches,
        "rewritten": False,
        "rounds": 0,
        "after_score": best_card.total if best_card else None,
        "after_cliches": best_cliches,
    }

    if not ai_router.has_gemini():
        return script, audit

    def _is_good_enough(card: ScriptScorecard | None, cliches: list[str]) -> bool:
        if cliches or card is None:
            return False
        return (
            card.total >= min_accept_score
            and min(
                card.hook_power,
                card.fact_depth,
                card.but_therefore_flow,
                card.human_spoken_flow,
                card.payoff_and_cta,
            )
            >= 9
        )

    if _is_good_enough(best_card, best_cliches):
        return script, audit

    lang: Literal["bn", "en"] = "en" if script.language == "en" else "bn"
    fact_block = format_fact_sheet_prompt_block(fact_sheet)
    is_long = visual_style == "deep_dive_long"

    for round_no in range(1, max(1, max_rounds) + 1):
        flaws_txt = "\n".join(f"- {w}" for w in (best_card.weak_lines if best_card else []))
        cliche_txt = ", ".join(best_cliches) if best_cliches else "none"
        notes_txt = best_card.editor_notes if best_card else "Replace vague phrasing with crisp concrete value."
        score_line = f"{best_card.total}/50" if best_card else "unscored"

        rewrite_prompt = (
            f"You are a perfectionist, top-1% human scriptwriter & Script Doctor (Fireship + MKBHD + Ali Abdaal + best Dhaka tech creator).\n"
            f"ROUND {round_no}/{max_rounds} — Current score: {score_line}. Push this to 48-50/50!\n"
            f"Genre: {genre} | Style: {visual_style} | Language: {lang} | Exact scene count: {len(best_script.scenes)}\n"
            f"{human_spoken_rules_block(lang)}\n"
            f"{fact_block}\n"
            f"CRITICAL FLAWS TO ELIMINATE:\n"
            f"- AI clichés / stiff crutches to DELETE completely: {cliche_txt}\n"
            f"- Weak lines flagged by critic:\n{flaws_txt or '- Generic pacing & low fact density'}\n"
            f"- Critic notes: {notes_txt}\n\n"
            "PERFECTION CHECKLIST (HIT ALL 5 FOR 9-10/10 EACH):\n"
            f"1. Keep EXACTLY {len(best_script.scenes)} scenes (order_no 1..{len(best_script.scenes)}). Scene 1='hook_title_card', Final='cta_outro_card'.\n"
            "2. HOOK (<= 18 words): Hit a shocking contrast, dollar/number fact, or exact pain point at word 1. Zero intro throat-clearing!\n"
            "3. FACT DENSITY: Pack every distinct real spec/number/feature from the Fact Sheet (OS, limits, VRAM, languages, API, MCP, license, pricing) — ZERO vague hype & ZERO repeating S01!\n"
            "4. NATURAL SPOKEN FLOW: Sound effortless read aloud — mix 4-word punchlines with conversational clauses. NO formulaic 'সমস্যাটা হলো / তাই সমাধান হিসেবে / ফলে এটি / এর মানে দাঁড়ায়' chain!\n"
            "5. HONEST PAYOFF + DEBATE: Clearly state who benefits vs who should skip, then ask ONE sharp topic-specific debate question.\n"
            "6. STRICT TOPIC-ONLY: Zero invented commands, emails, cake businesses, or fake numbers. USD -> 'ডলার' (never 'টাকা'). Zero internal template names in headlines/subtexts.\n"
            "7. VISUAL-FIRST 3D/SVG READY TEXT: Keep `on_screen_headline` ultra-short (2-4 whole Bangla words MAX) and `on_screen_subtext` as 2-4 ULTRA-SHORT comma-separated Bangla keywords (1-2 words each, <= 45 chars total, e.g. 'ফ্রি, দ্রুত, স্মার্ট, সহজ') — NEVER put full sentences on cards; every `visual_prompt` must name 1 concrete physical 3D/SVG object metaphor (smartphone, balance scale, open vault, chart bars, neural orb, shield)!\n"
            f"8. COMFORTABLE SPOKEN PACE: Target {'~22-30 friendly words per scene (95-135s total)' if is_long else '~13-20 friendly words per scene (45-66s total)'} — 1 clear idea per scene, effortless for any everyday viewer to understand.\n\n"
            f"SOURCE CONTEXT:\n{source_text[:3000]}\n\n"
            f"DRAFT TO ELEVATE TO 50/50:\n{json.dumps(best_script.model_dump(), ensure_ascii=False)}"
        )

        upgraded: GeneratedScript | None = None
        for role in ("director", "script"):
            try:
                cand = ai_router.gemini_structured(
                    prompt=rewrite_prompt,
                    schema_cls=GeneratedScript,
                    model=get_model(role),
                )
                if cand and len(cand.scenes) >= max(2, len(best_script.scenes) - 1):
                    upgraded = cand
                    break
            except Exception as exc:
                logger.debug("Script Doctor round %d (%s) failed: %s", round_no, role, exc)

        if upgraded is None:
            break

        cand_card, cand_cliches = score_script_draft(upgraded, fact_sheet=fact_sheet, source_text=source_text)
        best_tot = best_card.total if best_card else 0
        cand_tot = cand_card.total if cand_card else best_tot
        if (
            best_card is None
            or cand_tot > best_tot
            or (cand_tot == best_tot and len(cand_cliches) < len(best_cliches))
        ):
            best_script = upgraded
            best_card = cand_card
            best_cliches = cand_cliches
            audit["rewritten"] = True
            audit["rounds"] = round_no
            audit["after_score"] = best_card.total if best_card else best_tot
            audit["after_breakdown"] = best_card.model_dump() if best_card else None
            audit["after_cliches"] = best_cliches

        if _is_good_enough(best_card, best_cliches):
            break

    for sc in best_script.scenes:
        sc.narration_text = naturalize_bangla_script_text(sc.narration_text)
        sc.on_screen_headline = naturalize_bangla_script_text(sc.on_screen_headline)
        sc.on_screen_subtext = naturalize_bangla_script_text(sc.on_screen_subtext)

    audit["fact_audit"] = audit_script_facts(best_script, fact_sheet=fact_sheet, source_text=source_text)
    audit["duplicate_flags"] = find_duplicate_phrases(best_script)
    audit["clutter_flags"] = find_long_screen_text(best_script)
    return best_script, audit
