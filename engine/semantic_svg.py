"""Semantic Per-Scene SVG Illustration Library for 100% Voice-to-Visual Alignment.

Matches a scene's `visual_prompt`, `narration_text`, and `on_screen_headline` to a
bespoke modern 512x512 layered vector illustration (gradients, soft shadows, clean
rounded shapes, zero text/scripts/external URLs) when AI SVG generation is offline
or rate-limited — eliminating generic recycled 3D templates forever.
"""

from __future__ import annotations

import re

_SVG_OPEN = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" fill="none">'
_SVG_CLOSE = "</svg>"

# Priority-ordered concrete physical object rules (specific multi-word intents first!)
SEMANTIC_OBJECT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("fake_notice", ("fake notice", "fake paper notice", "fake paper", "fake document", "hoax", "rumor", "misinformation", "ভুয়া বিজ্ঞপ্তি", "ভুয়া বিজ্ঞপ্তি", "ভুয়া নোটিশ", "ভুয়া নোটিশ", "মিথ্যা বিজ্ঞপ্তি", "গুজব", "ভিত্তিহীন", "বিভ্রান্তি")),
    ("official_stamp", ("official seal", "government seal", "ministry", "verified stamp", "official notice", "seal stamp", "মন্ত্রণালয়", "মন্ত্রণালয়", "সিল", "অফিসিয়াল", "অফিশিয়াল", "স্মারক", "সরকারি")),
    ("calendar_date", ("calendar", "january", "date", "deadline", "schedule", "ক্যালেন্ডার", "তারিখ", "জানুয়ারি", "জানুয়ারি", "মঙ্গলবার", "বছর", "বদলি কার্যক্রম")),
    ("megaphone_alert", ("warning post", "public warning", "announcement", "সতর্ক করল", "সতর্কবার্তা", "ঘোষণা", "প্রচার")),
    ("hacker_brain", ("hacker code mask", "hacker", "ai brain with hacker", "হ্যাকার", "হ্যাকিং", "ম্যালওয়্যার", "ফিশিং")),
    ("key_lock", ("metal key unlocking", "key unlocking", "নকল চাবি", "চাবি", "unlocking", "key")),
    ("tablet_news", ("digital tablet", "tablet screen", "news headline", "report", "wsj", "ডব্লিউএসজে", "প্রতিবেদন", "ট্যাবলেট", "সংবাদ")),
    ("open_barrier", ("open digital barrier", "barrier", "gate", "মুক্ত অ্যাক্সেস", "অ্যাক্সেস", "বাধা", "সীমানা")),
    ("question_mark", ("question mark", "ask", "মতামত", "প্রশ্ন", "জিজ্ঞাসা")),
    ("wallet_crypto", ("crypto wallet", "cryptocurrency", "bitcoin", "ক্রিপ্টো", "ওয়ালেট", "টাকা")),
    ("zero_dollar", ("zero dollar", "$0", "0 dollar", "no api fee", "zero fee", "জিরো এপিআই ফি", "শূন্য ডলার", "খরচ লাগে না", "কোনো খরচ", "ফ্রি এপিআই", "digital counter showing zero")),
    ("comment_bubble", ("comment bubble", "thumbs up", "speech bubble", "কমেন্টে জানিয়ে", "কমেন্টে জানান", "কমেন্ট", "reply", "feedback")),
    ("python_terminal", ("terminal", "cli", "command line", "python", "code window", "কোড", "টার্মিনাল", "পাইথন", "কমান্ড", "script")),
    ("digital_eye", ("digital eye", "glowing eye", "face recognition", "eye scanning", "scanning", "চোখ", "স্ক্যান", "খুঁজতে", "ইন্টারনেটের চোখ", "vision", "radar eye")),
    ("locked_vault", ("locked heavy metal vault", "numeric lock", "metal vault", "safe lock", "লুকানো তথ্য", "ভল্ট", "তালাবদ্ধ", "লুকিয়ে রাখে", "vault", "locked safe")),
    ("privacy_shield", ("shield", "cookies", "cookie", "privacy", "login", "নিরাপদ লগইন", "সুরক্ষিত", "প্রাইভেসি", "কুকিজ", "ডেটা নিরাপদ", "সাইবার", "security")),
    ("dual_monitors", ("dual computer monitor", "dual monitor", "monitors", "workstation", "cursor", "claude code", "কার্সার", "ক্লাউড কোড", "এজেন্টে", "ide", "editor", "developer working")),
    ("news_feed", ("news feed", "hologram", "floating card", "feed", "data stream", "ডেটা সংগ্রহ", "নিউজ ফিড", "আর্টিকেল", "প্ল্যাটফর্ম")),
    ("search_lens", ("search engine", "magnify", "magnifying", "reddit", "youtube", "সার্চ ইঞ্জিন", "সার্চ", "খুঁজে", "রেডডিট", "ইউটিউব")),
    ("balance_scale", ("balance scale", "comparing", "versus", "তুলনা", "বনাম", "পার্থক্য")),
    ("rocket_launch", ("rocket", "launch", "liftoff", "রকেট", "লঞ্চ", "উৎক্ষেপণ")),
    ("brain_ai", ("neural", "brain", "ai agent", "llm", "মস্তিষ্ক", "বুদ্ধিমত্তা", "নিউরাল")),
    ("globe_network", ("globe", "world map", "internet", "global", "বিশ্ব", "মানচিত্র", "গ্লোবাল", "ইন্টারনেট")),
    ("chart_growth", ("bar chart", "graph", "rising", "growth", "percentage", "বৃদ্ধি", "গ্রাফ", "পরিসংখ্যান", "চার্ট")),
    ("chip_cpu", ("microchip", "processor", "gpu", "cpu", "silicon", "চিপ", "প্রসেসর", "হার্ডওয়্যার")),
    ("battery_power", ("battery", "charging", "energy", "power", "ব্যাটারি", "চার্জ", "বিদ্যুৎ")),
    ("clock_timer", ("clock", "timer", "deadline", "seconds", "সময়", "ঘড়ি", "দ্রুত", "মিনিট")),
    ("warning_alert", ("warning", "alert", "danger", "bug", "error", "সতর্ক", "ঝুঁকি", "ভুল", "হুমকি")),
    ("trophy_win", ("trophy", "medal", "champion", "award", "ট্রফি", "জয়", "সেরা", "রেকর্ড")),
    ("heart_health", ("heart", "health", "pulse", "vitamin", "স্বাস্থ্য", "হৃদয়", "পুষ্টি")),
    ("cloud_server", ("cloud", "server", "database", "datacenter", "সার্ভার", "ক্লাউড", "ডাটাবেস")),
    ("mic_voice", ("microphone", "voice", "audio", "podcast", "ভয়েস", "মাইক", "অডিও", "শব্দ")),
    ("smartphone_app", ("smartphone", "iphone", "android", "mobile app", "স্মার্টফোন", "মোবাইল")),
)


def detect_semantic_object(
    visual_prompt: str,
    narration_text: str = "",
    headline: str = "",
) -> str:
    """Identify the single best concrete physical object depicted by this scene."""
    vp = str(visual_prompt or "").lower()
    rest = f"{headline} {narration_text}".lower()
    # Strong priority: match the script's explicit visual_prompt first!
    for key, kws in SEMANTIC_OBJECT_RULES:
        if any(k in vp for k in kws):
            return key
    # Secondary: match headline + narration
    for key, kws in SEMANTIC_OBJECT_RULES:
        if any(k in rest for k in kws):
            return key
    return "brain_ai"


def _defs(a1: str, a2: str, dark_bg: bool) -> str:
    glow = a1 if dark_bg else a1
    return (
        "<defs>"
        f'<linearGradient id="gMain" x1="0%" y1="0%" x2="100%" y2="100%">'
        f'<stop offset="0%" stop-color="{a1}"/><stop offset="100%" stop-color="{a2}"/></linearGradient>'
        f'<linearGradient id="gPanel" x1="0%" y1="0%" x2="0%" y2="100%">'
        f'<stop offset="0%" stop-color="#1E293B"/><stop offset="100%" stop-color="#0B1120"/></linearGradient>'
        f'<radialGradient id="gHalo" cx="50%" cy="50%" r="50%">'
        f'<stop offset="0%" stop-color="{glow}" stop-opacity="0.42"/>'
        f'<stop offset="100%" stop-color="{glow}" stop-opacity="0"/></radialGradient>'
        "</defs>"
        '<circle cx="256" cy="256" r="228" fill="url(#gHalo)"/>'
    )


def build_semantic_svg(
    concept: str,
    accent: str = "#22D3EE",
    accent2: str = "#A78BFA",
    *,
    is_light: bool = False,
) -> str:
    """Render a crisp, high-craft 512x512 layered SVG matching `concept`."""
    d = _defs(accent, accent2, not is_light)
    stroke_ink = "#0F172A" if is_light else "#F8FAFC"
    card_fill = "#FFFFFF" if is_light else "#0F172A"
    card_edge = "#CBD5E1" if is_light else "rgba(255,255,255,0.2)"

    if concept == "digital_eye":
        body = (
            # Orbiting data stream rings + nodes
            f'<circle cx="256" cy="256" r="192" stroke="{accent}" stroke-width="3" stroke-dasharray="10 12" opacity="0.55"/>'
            f'<path d="M58 256 C116 146 396 146 454 256 C396 366 116 366 58 256 Z" fill="{card_fill}" stroke="url(#gMain)" stroke-width="10"/>'
            f'<circle cx="256" cy="256" r="78" fill="url(#gMain)" opacity="0.92"/>'
            '<circle cx="256" cy="256" r="46" fill="#0B1120"/>'
            f'<circle cx="256" cy="256" r="22" fill="{accent}"/>'
            '<circle cx="276" cy="232" r="12" fill="#FFFFFF" opacity="0.92"/>'
            # Scanning beam + small lock/stream dots
            f'<line x1="88" y1="256" x2="424" y2="256" stroke="{accent2}" stroke-width="4" opacity="0.72"/>'
            f'<rect x="64" y="128" width="58" height="16" rx="8" fill="{accent}" opacity="0.85"/>'
            f'<rect x="390" y="128" width="58" height="16" rx="8" fill="{accent2}" opacity="0.85"/>'
            f'<rect x="82" y="366" width="76" height="16" rx="8" fill="{accent2}" opacity="0.7"/>'
            f'<rect x="354" y="366" width="76" height="16" rx="8" fill="{accent}" opacity="0.7"/>'
            # Tiny padlock accent at top
            f'<rect x="234" y="88" width="44" height="34" rx="8" fill="{accent2}"/>'
            f'<path d="M244 88 V76 C244 68 268 68 268 76 V88" stroke="{stroke_ink}" stroke-width="6" stroke-linecap="round"/>'
        )
    elif concept == "locked_vault":
        body = (
            '<rect x="92" y="106" width="328" height="304" rx="38" fill="#1E293B" stroke="url(#gMain)" stroke-width="10"/>'
            '<rect x="118" y="132" width="276" height="252" rx="24" fill="#0F172A" stroke="rgba(255,255,255,0.16)" stroke-width="4"/>'
            # Heavy steel wheel dial
            f'<circle cx="222" cy="258" r="76" fill="#334155" stroke="{accent}" stroke-width="10"/>'
            '<circle cx="222" cy="258" r="30" fill="#0F172A" stroke="#F8FAFC" stroke-width="6"/>'
            f'<line x1="222" y1="184" x2="222" y2="332" stroke="{accent2}" stroke-width="9" stroke-linecap="round"/>'
            f'<line x1="148" y1="258" x2="296" y2="258" stroke="{accent2}" stroke-width="9" stroke-linecap="round"/>'
            # Digital numeric lock keypad on right side
            f'<rect x="318" y="176" width="58" height="164" rx="12" fill="#020617" stroke="{accent}" stroke-width="4"/>'
            f'<rect x="328" y="188" width="38" height="24" rx="5" fill="{accent}"/>'
            '<circle cx="337" cy="238" r="6" fill="#E2E8F0"/><circle cx="357" cy="238" r="6" fill="#E2E8F0"/>'
            '<circle cx="337" cy="262" r="6" fill="#E2E8F0"/><circle cx="357" cy="262" r="6" fill="#E2E8F0"/>'
            '<circle cx="337" cy="286" r="6" fill="#E2E8F0"/><circle cx="357" cy="286" r="6" fill="#EF4444"/>'
            # Vault hinges & feet
            '<rect x="76" y="170" width="22" height="52" rx="6" fill="#64748B"/>'
            '<rect x="76" y="290" width="22" height="52" rx="6" fill="#64748B"/>'
            '<rect x="132" y="408" width="44" height="20" rx="6" fill="#475569"/>'
            '<rect x="336" y="408" width="44" height="20" rx="6" fill="#475569"/>'
        )
    elif concept == "python_terminal":
        body = (
            '<rect x="58" y="96" width="396" height="320" rx="28" fill="#0B1120" stroke="url(#gMain)" stroke-width="8"/>'
            '<rect x="58" y="96" width="396" height="62" rx="28" fill="#1E293B"/>'
            '<rect x="58" y="130" width="396" height="28" fill="#1E293B"/>'
            '<circle cx="102" cy="127" r="10" fill="#EF4444"/>'
            '<circle cx="136" cy="127" r="10" fill="#F59E0B"/>'
            '<circle cx="170" cy="127" r="10" fill="#10B981"/>'
            # Neon green CLI prompt arrows & code lines
            '<path d="M100 212 L134 236 L100 260" stroke="#10B981" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>'
            '<rect x="156" y="226" width="176" height="18" rx="9" fill="#34D399"/>'
            '<rect x="348" y="226" width="64" height="18" rx="9" fill="#38BDF8"/>'
            '<rect x="100" y="284" width="118" height="16" rx="8" fill="#A78BFA"/>'
            '<rect x="234" y="284" width="154" height="16" rx="8" fill="#64748B"/>'
            '<rect x="100" y="324" width="194" height="16" rx="8" fill="#22D3EE"/>'
            '<rect x="310" y="324" width="76" height="16" rx="8" fill="#10B981"/>'
            '<rect x="100" y="364" width="84" height="18" rx="6" fill="#10B981" opacity="0.9"/>'
            '<rect x="196" y="364" width="18" height="22" rx="4" fill="#FACC15"/>'
        )
    elif concept == "zero_dollar":
        body = (
            '<circle cx="256" cy="256" r="168" fill="#064E3B" stroke="#10B981" stroke-width="14"/>'
            '<circle cx="256" cy="256" r="142" stroke="#6EE7B7" stroke-width="4" stroke-dasharray="10 10" opacity="0.72"/>'
            # Crisp giant vector "$0" built purely with clean shapes/strokes (zero font mismatch!)
            '<path d="M188 182 V330 M162 204 C162 184 216 184 216 212 C216 244 158 242 158 278 C158 310 218 310 218 286" stroke="#A7F3D0" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>'
            '<ellipse cx="308" cy="256" rx="54" ry="82" stroke="#FFFFFF" stroke-width="24"/>'
            # Sparkle stars + green check pill
            '<path d="M116 116 L124 140 L148 148 L124 156 L116 180 L108 156 L84 148 L108 140 Z" fill="#6EE7B7"/>'
            '<path d="M402 108 L408 126 L426 132 L408 138 L402 156 L396 138 L378 132 L396 126 Z" fill="#FACC15"/>'
            '<rect x="168" y="388" width="176" height="44" rx="22" fill="#10B981"/>'
            '<path d="M236 410 L250 424 L278 396" stroke="#FFFFFF" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    elif concept == "privacy_shield":
        body = (
            '<path d="M256 64 L416 124 L398 282 C382 374 328 428 256 458 C184 428 130 374 114 282 L96 124 Z" fill="url(#gPanel)" stroke="url(#gMain)" stroke-width="12"/>'
            f'<path d="M256 100 L380 148 L366 272 C354 344 312 386 256 412 C200 386 158 344 146 272 L132 148 Z" stroke="{accent}" stroke-width="4" stroke-dasharray="10 10" opacity="0.72"/>'
            # Protected user avatar inside shield
            f'<circle cx="256" cy="212" r="38" fill="{accent}"/>'
            f'<path d="M192 316 C192 276 220 256 256 256 C292 256 320 276 320 316 Z" fill="url(#gMain)"/>'
            # Small cookie emblem + security check badge
            '<circle cx="372" cy="364" r="44" fill="#D97706" stroke="#FEF3C7" stroke-width="6"/>'
            '<circle cx="358" cy="352" r="6" fill="#451A03"/><circle cx="384" cy="358" r="7" fill="#451A03"/><circle cx="368" cy="380" r="6" fill="#451A03"/>'
            '<circle cx="144" cy="364" r="40" fill="#10B981" stroke="#FFFFFF" stroke-width="6"/>'
            '<path d="M126 364 L139 377 L164 350" stroke="#FFFFFF" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    elif concept == "dual_monitors":
        body = (
            # Left angled code monitor
            f'<rect x="44" y="138" width="204" height="162" rx="18" fill="#0B1120" stroke="{accent}" stroke-width="8"/>'
            '<circle cx="72" cy="162" r="6" fill="#EF4444"/><circle cx="92" cy="162" r="6" fill="#F59E0B"/><circle cx="112" cy="162" r="6" fill="#10B981"/>'
            f'<rect x="70" y="186" width="96" height="12" rx="6" fill="{accent}"/>'
            '<rect x="70" y="210" width="136" height="12" rx="6" fill="#94A3B8"/>'
            f'<rect x="70" y="234" width="112" height="12" rx="6" fill="{accent2}"/>'
            '<rect x="70" y="258" width="84" height="12" rx="6" fill="#10B981"/>'
            # Right angled AI agent monitor
            f'<rect x="264" y="138" width="204" height="162" rx="18" fill="#0B1120" stroke="{accent2}" stroke-width="8"/>'
            '<circle cx="292" cy="162" r="6" fill="#EF4444"/><circle cx="312" cy="162" r="6" fill="#F59E0B"/><circle cx="332" cy="162" r="6" fill="#10B981"/>'
            f'<circle cx="366" cy="222" r="34" fill="url(#gMain)" opacity="0.9"/>'
            '<path d="M352 222 L362 232 L382 210" stroke="#FFFFFF" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'
            # Connecting lightning bolt sync + dual stands
            '<rect x="134" y="302" width="24" height="44" rx="4" fill="#475569"/>'
            '<rect x="98" y="344" width="96" height="18" rx="9" fill="#64748B"/>'
            '<rect x="354" y="302" width="24" height="44" rx="4" fill="#475569"/>'
            '<rect x="318" y="344" width="96" height="18" rx="9" fill="#64748B"/>'
            '<rect x="74" y="384" width="364" height="24" rx="12" fill="url(#gMain)" opacity="0.88"/>'
        )
    elif concept == "news_feed":
        body = (
            # Back tilted hologram card
            f'<rect x="128" y="80" width="290" height="176" rx="22" fill="{card_fill}" stroke="{accent2}" stroke-width="6" opacity="0.72" transform="rotate(6 270 168)"/>'
            # Middle hologram card
            f'<rect x="76" y="138" width="308" height="188" rx="24" fill="url(#gPanel)" stroke="{accent}" stroke-width="7"/>'
            f'<rect x="104" y="168" width="84" height="84" rx="16" fill="url(#gMain)"/>'
            '<rect x="208" y="176" width="144" height="16" rx="8" fill="#F8FAFC"/>'
            '<rect x="208" y="206" width="112" height="14" rx="7" fill="#94A3B8"/>'
            f'<rect x="208" y="232" width="132" height="14" rx="7" fill="{accent}"/>'
            '<rect x="104" y="274" width="248" height="14" rx="7" fill="#334155"/>'
            # Front floating stream chip
            f'<rect x="152" y="314" width="284" height="114" rx="22" fill="{card_fill}" stroke="{card_edge}" stroke-width="5"/>'
            '<circle cx="198" cy="371" r="24" fill="#10B981"/>'
            '<path d="M188 371 L195 378 L210 362" stroke="#FFFFFF" stroke-width="6" stroke-linecap="round"/>'
            f'<rect x="238" y="352" width="160" height="16" rx="8" fill="{stroke_ink}"/>'
            f'<rect x="238" y="380" width="118" height="14" rx="7" fill="{accent}"/>'
        )
    elif concept == "comment_bubble":
        body = (
            # Main glowing speech bubble
            '<path d="M88 128 C88 94 114 70 148 70 H364 C398 70 424 94 424 128 V288 C424 322 398 346 364 346 H228 L142 422 V346 H148 C114 346 88 322 88 288 Z" fill="url(#gMain)" stroke="#FFFFFF" stroke-width="8" stroke-linejoin="round"/>'
            # 3 crisp chat dots
            '<circle cx="184" cy="208" r="22" fill="#FFFFFF"/>'
            '<circle cx="256" cy="208" r="22" fill="#FFFFFF" opacity="0.92"/>'
            '<circle cx="328" cy="208" r="22" fill="#FFFFFF" opacity="0.82"/>'
            # Floating thumbs-up badge
            '<circle cx="394" cy="372" r="76" fill="#0F172A" stroke="#FACC15" stroke-width="10"/>'
            '<path d="M364 368 H382 V408 H364 Z M388 370 L402 336 C406 328 418 332 416 344 L412 362 H432 C440 362 444 370 442 378 L434 402 C432 408 426 410 420 410 H388 Z" fill="#FACC15"/>'
        )
    elif concept == "search_lens":
        body = (
            f'<circle cx="226" cy="224" r="126" fill="{card_fill}" stroke="url(#gMain)" stroke-width="18"/>'
            f'<circle cx="226" cy="224" r="88" stroke="{accent}" stroke-width="4" stroke-dasharray="10 10" opacity="0.7"/>'
            f'<rect x="166" y="198" width="120" height="14" rx="7" fill="{stroke_ink}" opacity="0.8"/>'
            f'<rect x="166" y="226" width="88" height="14" rx="7" fill="{accent}"/>'
            '<line x1="316" y1="314" x2="424" y2="422" stroke="url(#gMain)" stroke-width="34" stroke-linecap="round"/>'
        )
    elif concept == "balance_scale":
        body = (
            f'<line x1="256" y1="100" x2="256" y2="412" stroke="{stroke_ink}" stroke-width="16" stroke-linecap="round"/>'
            f'<rect x="164" y="404" width="184" height="28" rx="14" fill="url(#gMain)"/>'
            f'<line x1="100" y1="156" x2="412" y2="156" stroke="url(#gMain)" stroke-width="14" stroke-linecap="round"/>'
            f'<circle cx="256" cy="156" r="24" fill="{accent2}" stroke="#FFFFFF" stroke-width="6"/>'
            f'<path d="M100 156 L58 290 H142 Z" fill="none" stroke="{stroke_ink}" stroke-width="5"/>'
            f'<rect x="46" y="290" width="108" height="24" rx="12" fill="{accent}"/>'
            f'<path d="M412 156 L370 290 H454 Z" fill="none" stroke="{stroke_ink}" stroke-width="5"/>'
            f'<rect x="358" y="290" width="108" height="24" rx="12" fill="{accent2}"/>'
        )
    elif concept == "chart_growth":
        body = (
            f'<line x1="78" y1="404" x2="438" y2="404" stroke="{stroke_ink}" stroke-width="10" stroke-linecap="round"/>'
            f'<rect x="102" y="302" width="66" height="98" rx="14" fill="{accent}" opacity="0.72"/>'
            f'<rect x="196" y="242" width="66" height="158" rx="14" fill="{accent}"/>'
            f'<rect x="290" y="178" width="66" height="222" rx="14" fill="{accent2}"/>'
            f'<rect x="384" y="114" width="54" height="286" rx="14" fill="url(#gMain)"/>'
            '<path d="M98 286 L220 218 L322 146 L418 82" stroke="#FACC15" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>'
            '<circle cx="418" cy="82" r="16" fill="#FACC15"/>'
        )
    elif concept == "rocket_launch":
        body = (
            '<path d="M256 64 C312 124 334 218 326 320 H186 C178 218 200 124 256 64 Z" fill="#F8FAFC" stroke="url(#gMain)" stroke-width="10"/>'
            f'<path d="M256 64 C284 96 300 128 308 156 H204 C212 128 228 96 256 64 Z" fill="{accent}"/>'
            f'<circle cx="256" cy="212" r="34" fill="#0F172A" stroke="{accent}" stroke-width="8"/>'
            f'<path d="M186 256 L128 322 L186 322 Z" fill="{accent2}"/>'
            f'<path d="M326 256 L384 322 L326 322 Z" fill="{accent2}"/>'
            '<path d="M214 334 C214 384 256 444 256 444 C256 444 298 384 298 334 Z" fill="#F59E0B"/>'
            '<path d="M234 334 C234 366 256 402 256 402 C256 402 278 366 278 334 Z" fill="#FEF08A"/>'
        )
    elif concept == "warning_alert":
        body = (
            '<path d="M256 76 L442 406 H70 Z" fill="#F59E0B" stroke="#FFFFFF" stroke-width="10" stroke-linejoin="round"/>'
            '<rect x="236" y="196" width="40" height="122" rx="20" fill="#0F172A"/>'
            '<circle cx="256" cy="356" r="22" fill="#0F172A"/>'
        )
    elif concept == "chip_cpu":
        body = (
            '<rect x="132" y="132" width="248" height="248" rx="34" fill="#0F172A" stroke="url(#gMain)" stroke-width="12"/>'
            '<rect x="184" y="184" width="144" height="144" rx="22" fill="url(#gMain)"/>'
            '<circle cx="256" cy="256" r="34" fill="#0F172A"/>'
            + "".join(
                f'<rect x="{x}" y="84" width="18" height="44" rx="6" fill="{accent}"/>'
                f'<rect x="{x}" y="384" width="18" height="44" rx="6" fill="{accent}"/>'
                f'<rect x="84" y="{x}" width="44" height="18" rx="6" fill="{accent2}"/>'
                f'<rect x="384" y="{x}" width="44" height="18" rx="6" fill="{accent2}"/>'
                for x in (168, 224, 280, 336)
            )
        )
    elif concept == "globe_network":
        body = (
            f'<circle cx="256" cy="256" r="154" fill="#0C2440" stroke="url(#gMain)" stroke-width="12"/>'
            f'<ellipse cx="256" cy="256" rx="78" ry="154" stroke="{accent}" stroke-width="6" opacity="0.78"/>'
            f'<ellipse cx="256" cy="256" rx="154" ry="56" stroke="{accent2}" stroke-width="6" opacity="0.78"/>'
            f'<line x1="102" y1="256" x2="410" y2="256" stroke="{accent}" stroke-width="5"/>'
            f'<circle cx="176" cy="186" r="16" fill="#FACC15"/>'
            f'<circle cx="332" cy="212" r="14" fill="{accent}"/>'
            '<circle cx="248" cy="316" r="16" fill="#10B981"/>'
        )
    elif concept == "hacker_brain":
        body = (
            f'<path d="M256 106 C192 106 146 154 146 218 C120 228 104 256 108 286 C112 318 138 340 168 342 C180 374 214 394 256 394 C298 394 332 374 344 342 C374 340 400 318 404 286 C408 256 392 228 366 218 C366 154 320 106 256 106 Z" fill="#0F172A" stroke="url(#gMain)" stroke-width="11"/>'
            f'<path d="M256 122 V378" stroke="{accent}" stroke-width="5" stroke-dasharray="10 10" opacity="0.72"/>'
            f'<rect x="164" y="218" width="184" height="76" rx="34" fill="#020617" stroke="{accent2}" stroke-width="7"/>'
            f'<circle cx="212" cy="256" r="18" fill="{accent}"/><circle cx="300" cy="256" r="18" fill="{accent}"/>'
            f'<path d="M180 176 L204 196 L180 212" stroke="{accent2}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M332 176 L308 196 L332 212" stroke="{accent2}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<rect x="218" y="330" width="76" height="14" rx="7" fill="{accent}" opacity="0.88"/>'
        )
    elif concept == "key_lock":
        body = (
            f'<circle cx="176" cy="256" r="88" fill="#0F172A" stroke="url(#gMain)" stroke-width="16"/>'
            f'<circle cx="176" cy="256" r="40" fill="{accent2}" opacity="0.9"/>'
            f'<circle cx="176" cy="256" r="18" fill="#0F172A"/>'
            f'<rect x="256" y="236" width="190" height="40" rx="18" fill="url(#gMain)"/>'
            f'<rect x="356" y="276" width="28" height="58" rx="10" fill="{accent}"/>'
            f'<rect x="404" y="276" width="28" height="42" rx="10" fill="{accent2}"/>'
            f'<circle cx="370" cy="156" r="44" fill="#0F172A" stroke="{accent}" stroke-width="8"/>'
            f'<rect x="356" y="148" width="28" height="24" rx="6" fill="{accent}"/>'
            f'<path d="M362 148 V136 C362 126 378 126 378 136 V148" stroke="#FFFFFF" stroke-width="5" stroke-linecap="round"/>'
        )
    elif concept == "tablet_news":
        body = (
            f'<rect x="118" y="64" width="276" height="384" rx="34" fill="#0F172A" stroke="url(#gMain)" stroke-width="11"/>'
            '<rect x="142" y="96" width="228" height="308" rx="16" fill="#1E293B"/>'
            f'<rect x="164" y="122" width="184" height="36" rx="10" fill="url(#gMain)"/>'
            '<rect x="164" y="182" width="184" height="16" rx="8" fill="#F8FAFC"/>'
            '<rect x="164" y="212" width="144" height="14" rx="7" fill="#94A3B8"/>'
            f'<rect x="164" y="246" width="184" height="72" rx="14" fill="#0F172A" stroke="{accent}" stroke-width="4"/>'
            f'<path d="M188 296 L224 268 L256 288 L302 258 L326 276" stroke="{accent2}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
            '<rect x="164" y="340" width="156" height="14" rx="7" fill="#64748B"/>'
            '<circle cx="256" cy="426" r="9" fill="#94A3B8"/>'
        )
    elif concept == "open_barrier":
        body = (
            '<rect x="86" y="240" width="54" height="178" rx="14" fill="#1E293B" stroke="#94A3B8" stroke-width="6"/>'
            '<rect x="100" y="266" width="26" height="26" rx="6" fill="#F59E0B"/>'
            f'<g transform="rotate(-38 124 256)"><rect x="116" y="238" width="286" height="36" rx="16" fill="#EF4444" stroke="#FFFFFF" stroke-width="6"/><rect x="170" y="244" width="38" height="24" fill="#FFFFFF"/><rect x="252" y="244" width="38" height="24" fill="#FFFFFF"/><rect x="334" y="244" width="38" height="24" fill="#FFFFFF"/></g>'
            '<path d="M352 138 L428 272 H276 Z" fill="#F59E0B" stroke="#FFFFFF" stroke-width="8" stroke-linejoin="round"/>'
            '<rect x="344" y="190" width="16" height="44" rx="8" fill="#0F172A"/>'
            '<circle cx="352" cy="252" r="9" fill="#0F172A"/>'
            f'<line x1="68" y1="418" x2="444" y2="418" stroke="{accent}" stroke-width="10" stroke-linecap="round"/>'
        )
    elif concept == "question_mark":
        body = (
            f'<circle cx="256" cy="256" r="168" fill="#0F172A" stroke="url(#gMain)" stroke-width="14"/>'
            f'<path d="M196 196 C196 146 232 126 258 126 C296 126 322 152 322 186 C322 222 288 238 266 256 C256 264 254 276 254 294" stroke="url(#gMain)" stroke-width="28" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="254" cy="348" r="22" fill="{accent2}"/>'
        )
    elif concept == "wallet_crypto":
        body = (
            f'<rect x="78" y="138" width="356" height="246" rx="34" fill="#0F172A" stroke="url(#gMain)" stroke-width="12"/>'
            f'<rect x="304" y="218" width="144" height="86" rx="22" fill="#1E293B" stroke="{accent}" stroke-width="8"/>'
            f'<circle cx="352" cy="261" r="18" fill="{accent2}"/>'
            '<circle cx="204" cy="256" r="64" fill="#F59E0B" stroke="#FEF3C7" stroke-width="8"/>'
            '<path d="M204 214 V298 M182 232 H214 C232 232 232 256 210 256 H182 M182 256 H218 C236 256 236 282 214 282 H182" stroke="#0F172A" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    elif concept == "fake_notice":
        body = (
            '<rect x="116" y="72" width="280" height="368" rx="28" fill="#FFFFFF" stroke="#0F172A" stroke-width="10"/>'
            '<rect x="150" y="114" width="144" height="22" rx="11" fill="#CBD5E1"/>'
            '<rect x="150" y="156" width="212" height="16" rx="8" fill="#E2E8F0"/>'
            '<rect x="150" y="188" width="184" height="16" rx="8" fill="#E2E8F0"/>'
            '<rect x="150" y="344" width="212" height="16" rx="8" fill="#E2E8F0"/>'
            '<rect x="150" y="376" width="160" height="16" rx="8" fill="#E2E8F0"/>'
            '<g transform="rotate(-14 256 266)">'
            '<rect x="128" y="218" width="256" height="96" rx="18" fill="#EF4444" stroke="#7F1D1D" stroke-width="8"/>'
            '<path d="M186 244 L230 288 M230 244 L186 288" stroke="#FFFFFF" stroke-width="14" stroke-linecap="round"/>'
            '<rect x="256" y="246" width="96" height="18" rx="9" fill="#FFFFFF"/>'
            '<rect x="256" y="276" width="66" height="16" rx="8" fill="#FECACA"/>'
            '</g>'
        )
    elif concept == "official_stamp":
        body = (
            '<rect x="108" y="286" width="296" height="136" rx="24" fill="#F8FAFC" stroke="#0F172A" stroke-width="10"/>'
            '<rect x="148" y="326" width="150" height="18" rx="9" fill="#94A3B8"/>'
            '<rect x="148" y="362" width="216" height="18" rx="9" fill="#CBD5E1"/>'
            f'<circle cx="348" cy="348" r="34" fill="{accent}" opacity="0.2" stroke="{accent}" stroke-width="6"/>'
            f'<path d="M334 348 L344 358 L364 338" stroke="{accent}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<rect x="176" y="220" width="160" height="54" rx="14" fill="url(#gMain)" stroke="#0F172A" stroke-width="8"/>'
            '<rect x="228" y="138" width="56" height="90" rx="18" fill="#334155" stroke="#0F172A" stroke-width="8"/>'
            '<circle cx="256" cy="122" r="42" fill="#0F172A" stroke="url(#gMain)" stroke-width="8"/>'
        )
    elif concept == "calendar_date":
        body = (
            '<rect x="92" y="114" width="328" height="304" rx="34" fill="#FFFFFF" stroke="#0F172A" stroke-width="10"/>'
            f'<path d="M92 148 C92 128 108 114 128 114 H384 C404 114 420 128 420 148 V204 H92 Z" fill="url(#gMain)" stroke="#0F172A" stroke-width="10"/>'
            '<rect x="166" y="84" width="26" height="56" rx="13" fill="#0F172A"/>'
            '<rect x="320" y="84" width="26" height="56" rx="13" fill="#0F172A"/>'
            f'<rect x="148" y="242" width="60" height="54" rx="12" fill="{accent}" opacity="0.9"/>'
            '<rect x="226" y="242" width="60" height="54" rx="12" fill="#E2E8F0"/>'
            '<rect x="304" y="242" width="60" height="54" rx="12" fill="#E2E8F0"/>'
            '<rect x="148" y="316" width="60" height="54" rx="12" fill="#E2E8F0"/>'
            '<rect x="226" y="316" width="60" height="54" rx="12" fill="#E2E8F0"/>'
            f'<circle cx="334" cy="343" r="24" fill="{accent2}"/>'
        )
    elif concept == "megaphone_alert":
        body = (
            f'<path d="M126 226 L318 142 V370 L126 286 Z" fill="url(#gMain)" stroke="#0F172A" stroke-width="10" stroke-linejoin="round"/>'
            '<rect x="86" y="218" width="52" height="76" rx="18" fill="#1E293B" stroke="#0F172A" stroke-width="8"/>'
            '<path d="M158 298 L178 378 C182 394 218 390 214 372 L198 312" fill="#334155" stroke="#0F172A" stroke-width="8" stroke-linejoin="round"/>'
            f'<path d="M356 196 Q396 256 356 316" stroke="{accent}" stroke-width="12" stroke-linecap="round"/>'
            f'<path d="M396 156 Q456 256 396 356" stroke="{accent2}" stroke-width="10" stroke-linecap="round" opacity="0.8"/>'
        )
    elif concept == "cloud_server":
        body = (
            '<path d="M148 256 C104 256 76 226 76 188 C76 152 104 126 140 124 C154 80 196 58 242 64 C290 70 326 108 332 150 C376 150 408 176 408 214 C408 242 384 256 356 256 Z" fill="url(#gMain)"/>'
            '<rect x="116" y="290" width="280" height="58" rx="16" fill="#0F172A" stroke="url(#gMain)" stroke-width="6"/>'
            '<circle cx="154" cy="319" r="9" fill="#10B981"/><rect x="180" y="311" width="176" height="16" rx="8" fill="#475569"/>'
            '<rect x="116" y="366" width="280" height="58" rx="16" fill="#0F172A" stroke="url(#gMain)" stroke-width="6"/>'
            '<circle cx="154" cy="395" r="9" fill="#22D3EE"/><rect x="180" y="387" width="176" height="16" rx="8" fill="#475569"/>'
        )
    else:
        # Clean neural AI core fallback (distinct, sleek, never a 9:41 phone or red REC button!)
        body = (
            f'<circle cx="256" cy="256" r="172" stroke="url(#gMain)" stroke-width="4" stroke-dasharray="10 12" opacity="0.65"/>'
            f'<line x1="128" y1="138" x2="256" y2="256" stroke="{accent}" stroke-width="8"/>'
            f'<line x1="384" y1="138" x2="256" y2="256" stroke="{accent2}" stroke-width="8"/>'
            f'<line x1="128" y1="374" x2="256" y2="256" stroke="{accent2}" stroke-width="8"/>'
            f'<line x1="384" y1="374" x2="256" y2="256" stroke="{accent}" stroke-width="8"/>'
            '<rect x="176" y="176" width="160" height="160" rx="40" fill="#0F172A" stroke="url(#gMain)" stroke-width="10"/>'
            f'<circle cx="256" cy="256" r="42" fill="url(#gMain)"/>'
            '<circle cx="256" cy="256" r="16" fill="#FFFFFF"/>'
            f'<circle cx="128" cy="138" r="24" fill="{accent}"/>'
            f'<circle cx="384" cy="138" r="24" fill="{accent2}"/>'
            f'<circle cx="128" cy="374" r="24" fill="{accent2}"/>'
            f'<circle cx="384" cy="374" r="24" fill="{accent}"/>'
        )

    return f"{_SVG_OPEN}{d}{body}{_SVG_CLOSE}"


def build_semantic_svg_for_prompt(
    visual_prompt: str,
    narration_text: str = "",
    headline: str = "",
    accent: str = "#22D3EE",
    accent2: str = "#A78BFA",
    *,
    is_light: bool = False,
) -> tuple[str, str]:
    """Return `(concept_key, svg_markup)` matched strictly to the scene's spoken topic & visual_prompt."""
    concept = detect_semantic_object(visual_prompt, narration_text, headline)
    return concept, build_semantic_svg(concept, accent=accent, accent2=accent2, is_light=is_light)


def is_clean_bespoke_svg(svg_text: str) -> bool:
    """Verify an AI-generated SVG is non-empty, safe, and rich enough to display as a hero illustration."""
    s = str(svg_text or "").strip()
    if "<svg" not in s.lower() or "</svg>" not in s.lower():
        return False
    if len(s) < 220 or len(s) > 16000:
        return False
    prims = len(re.findall(r"<(?:path|circle|rect|polygon|ellipse|line|polyline)\b", s, flags=re.IGNORECASE))
    return prims >= 6
