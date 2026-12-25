"""Content-matched animated 3D SVG icon library for vertical 1080x1920 Reels.

Every icon uses multi-layer radial gradients, specular glass highlights, metallic rim strokes,
ambient colored drop shadows, and smooth SMIL/CSS animations — crisp at any resolution, $0 local.
"""

from __future__ import annotations

from typing import Literal

Icon3DKey = Literal[
    "clock_3d",
    "brain_3d",
    "shield_3d",
    "phone_lock_3d",
    "dumbbell_3d",
    "terminal_3d",
    "rocket_3d",
    "globe_3d",
    "cable_3d",
    "warning_3d",
    "trophy_3d",
    "chat_3d",
]


def _wrap(inner: str, size: int, glow: str, uid: str) -> str:
    return (
        f'<svg class="icon-3d" width="{size}" height="{size}" viewBox="0 0 128 128" '
        f'fill="none" xmlns="http://www.w3.org/2000/svg" '
        f'style="filter:drop-shadow(0 14px 24px rgba(0,0,0,0.58)) drop-shadow(0 0 22px {glow});">'
        f"<defs>{inner.split('<!--END_DEFS-->')[0].replace('__ID__', uid)}</defs>"
        f"{inner.split('<!--END_DEFS-->')[1].replace('__ID__', uid)}"
        "</svg>"
    )


def render_3d_icon(key: Icon3DKey, *, size: int = 124, accent: str = "#10B981", bright: str = "#6EE7B7") -> str:
    """Return a crisp, glossy, animated 3D inline SVG icon matched to the requested semantic key."""
    uid = f"{key}_{size}"
    glow = "rgba(16,185,129,0.45)"

    if key == "clock_3d":
        glow = f"{accent}70"
        body = f"""
        <radialGradient id="cg___ID__" cx="35%" cy="28%" r="72%">
          <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.9"/>
          <stop offset="30%" stop-color="{bright}"/>
          <stop offset="78%" stop-color="{accent}"/>
          <stop offset="100%" stop-color="#041F19"/>
        </radialGradient>
        <linearGradient id="cb___ID__" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#1E293B"/><stop offset="100%" stop-color="#020617"/>
        </linearGradient>
        <!--END_DEFS-->
        <circle cx="64" cy="64" r="54" fill="{accent}" opacity="0.16">
          <animate attributeName="r" values="50;58;50" dur="2.6s" repeatCount="indefinite"/>
        </circle>
        <circle cx="64" cy="68" r="44" fill="#020617" opacity="0.65"/>
        <circle cx="64" cy="64" r="44" fill="url(#cg___ID__)" stroke="{bright}" stroke-width="2.5"/>
        <circle cx="64" cy="64" r="34" fill="url(#cb___ID__)" stroke="rgba(255,255,255,0.22)" stroke-width="1.5"/>
        <ellipse cx="52" cy="44" rx="18" ry="8" fill="#FFFFFF" opacity="0.22" transform="rotate(-18 52 44)"/>
        <line x1="64" y1="64" x2="64" y2="41" stroke="{bright}" stroke-width="4.5" stroke-linecap="round">
          <animateTransform attributeName="transform" type="rotate" from="0 64 64" to="360 64 64" dur="12s" repeatCount="indefinite"/>
        </line>
        <line x1="64" y1="64" x2="80" y2="64" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round">
          <animateTransform attributeName="transform" type="rotate" from="0 64 64" to="360 64 64" dur="36s" repeatCount="indefinite"/>
        </line>
        <circle cx="64" cy="64" r="5.5" fill="{bright}"/>
        """
        return _wrap(body, size, glow, uid)

    if key == "brain_3d":
        glow = f"{accent}72"
        body = f"""
        <radialGradient id="bg___ID__" cx="38%" cy="30%" r="70%">
          <stop offset="0%" stop-color="#E0F2FE"/><stop offset="45%" stop-color="{bright}"/>
          <stop offset="100%" stop-color="{accent}"/>
        </radialGradient>
        <!--END_DEFS-->
        <ellipse cx="64" cy="64" rx="54" ry="20" stroke="{bright}" stroke-width="1.8" opacity="0.48" transform="rotate(-16 64 64)">
          <animateTransform attributeName="transform" type="rotate" from="-16 64 64" to="344 64 64" dur="11s" repeatCount="indefinite"/>
        </ellipse>
        <path d="M64 28C47 28 34 40 34 55C34 62 37 68 41 72C40 75 39 78 39 81C39 91 47 98 57 98H64V28Z" fill="url(#bg___ID__)" fill-opacity="0.88" stroke="#FFFFFF" stroke-width="1.6"/>
        <path d="M64 28C81 28 94 40 94 55C94 62 91 68 87 72C88 75 89 78 89 81C89 91 81 98 71 98H64V28Z" fill="{accent}" stroke="{bright}" stroke-width="1.6"/>
        <circle cx="50" cy="54" r="5" fill="#FFFFFF"><animate attributeName="opacity" values="0.3;1;0.3" dur="1.7s" repeatCount="indefinite"/></circle>
        <circle cx="78" cy="58" r="5" fill="#E0F2FE"><animate attributeName="opacity" values="1;0.3;1" dur="2.1s" repeatCount="indefinite"/></circle>
        <circle cx="64" cy="76" r="4.5" fill="#FFFFFF"><animate attributeName="opacity" values="0.4;1;0.4" dur="1.5s" repeatCount="indefinite"/></circle>
        """
        return _wrap(body, size, glow, uid)

    if key == "warning_3d":
        glow = "rgba(244,63,94,0.52)"
        body = """
        <linearGradient id="wg___ID__" x1="0.2" y1="0" x2="0.8" y2="1">
          <stop offset="0%" stop-color="#FDE047"/><stop offset="45%" stop-color="#F97316"/><stop offset="100%" stop-color="#DC2626"/>
        </linearGradient>
        <!--END_DEFS-->
        <path d="M64 16L112 102H16L64 16Z" fill="#450A0A" transform="translate(0 5)" opacity="0.6"/>
        <path d="M64 16L112 102H16L64 16Z" fill="url(#wg___ID__)" stroke="#FEF08A" stroke-width="3" stroke-linejoin="round">
          <animate attributeName="opacity" values="0.9;1;0.9" dur="1.4s" repeatCount="indefinite"/>
        </path>
        <path d="M64 26L92 92H64V26Z" fill="#FFFFFF" opacity="0.16"/>
        <rect x="59" y="45" width="10" height="30" rx="5" fill="#FFFFFF"/>
        <circle cx="64" cy="86" r="6" fill="#FFFFFF"/>
        """
        return _wrap(body, size, glow, uid)

    if key == "phone_lock_3d":
        glow = "rgba(244,63,94,0.48)"
        body = """
        <linearGradient id="pg___ID__" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#334155"/><stop offset="100%" stop-color="#090D16"/>
        </linearGradient>
        <!--END_DEFS-->
        <g transform="rotate(-8 64 64)">
          <rect x="36" y="18" width="56" height="92" rx="14" fill="url(#pg___ID__)" stroke="#FDA4AF" stroke-width="2.5"/>
          <rect x="43" y="28" width="42" height="68" rx="8" fill="#1E070D"/>
          <rect x="52" y="56" width="24" height="20" rx="5" fill="#F43F5E"/>
          <path d="M56 56V50C56 45 72 45 72 50V56" stroke="#FDA4AF" stroke-width="3.5" stroke-linecap="round"/>
          <circle cx="64" cy="66" r="3" fill="#FFFFFF"/>
          <line x1="26" y1="26" x2="102" y2="102" stroke="#EF4444" stroke-width="7" stroke-linecap="round">
            <animate attributeName="opacity" values="0.7;1;0.7" dur="1.5s" repeatCount="indefinite"/>
          </line>
        </g>
        """
        return _wrap(body, size, glow, uid)

    if key == "terminal_3d":
        glow = "rgba(56,189,248,0.48)"
        body = """
        <linearGradient id="tg___ID__" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#0F172A"/><stop offset="100%" stop-color="#020617"/>
        </linearGradient>
        <!--END_DEFS-->
        <rect x="14" y="24" width="100" height="80" rx="16" fill="url(#tg___ID__)" stroke="#38BDF8" stroke-width="2.5"/>
        <rect x="14" y="24" width="100" height="22" rx="10" fill="#1E293B"/>
        <circle cx="30" cy="35" r="4" fill="#EF4444"/><circle cx="44" cy="35" r="4" fill="#F59E0B"/><circle cx="58" cy="35" r="4" fill="#10B981"/>
        <path d="M32 62L46 72L32 82" stroke="#7DD3FC" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
        <rect x="54" y="76" width="26" height="6" rx="3" fill="#34D399">
          <animate attributeName="opacity" values="1;0.2;1" dur="0.9s" repeatCount="indefinite"/>
        </rect>
        """
        return _wrap(body, size, glow, uid)

    if key == "trophy_3d":
        glow = "rgba(251,191,36,0.52)"
        body = """
        <linearGradient id="trg___ID__" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#FEF08A"/><stop offset="45%" stop-color="#F59E0B"/><stop offset="100%" stop-color="#92400E"/>
        </linearGradient>
        <!--END_DEFS-->
        <path d="M36 28H92V56C92 72 80 84 64 84C48 84 36 72 36 56V28Z" fill="url(#trg___ID__)" stroke="#FEF9C3" stroke-width="2"/>
        <path d="M36 36H22C22 52 28 60 36 60" stroke="#FBBF24" stroke-width="5" stroke-linecap="round"/>
        <path d="M92 36H106C106 52 100 60 92 60" stroke="#FBBF24" stroke-width="5" stroke-linecap="round"/>
        <rect x="56" y="82" width="16" height="16" fill="url(#trg___ID__)"/>
        <rect x="42" y="96" width="44" height="12" rx="6" fill="#B45309" stroke="#FDE68A" stroke-width="1.5"/>
        <circle cx="96" cy="24" r="5" fill="#FEF08A"><animate attributeName="r" values="3;6;3" dur="1.6s" repeatCount="indefinite"/></circle>
        """
        return _wrap(body, size, glow, uid)

    if key == "chat_3d":
        glow = "rgba(56,189,248,0.48)"
        body = """
        <linearGradient id="chg___ID__" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#7DD3FC"/><stop offset="55%" stop-color="#0EA5E9"/><stop offset="100%" stop-color="#0C4A6E"/>
        </linearGradient>
        <!--END_DEFS-->
        <path d="M20 34C20 25 27 18 36 18H92C101 18 108 25 108 34V74C108 83 101 90 92 90H54L30 110V90H36C27 90 20 83 20 74V34Z" fill="url(#chg___ID__)" stroke="#E0F2FE" stroke-width="2.5" stroke-linejoin="round"/>
        <ellipse cx="52" cy="34" rx="22" ry="6" fill="#FFFFFF" opacity="0.25"/>
        <circle cx="46" cy="54" r="6" fill="#FFFFFF"><animate attributeName="cy" values="54;48;54" dur="1.1s" repeatCount="indefinite"/></circle>
        <circle cx="64" cy="54" r="6" fill="#FFFFFF"><animate attributeName="cy" values="54;48;54" dur="1.1s" begin="0.18s" repeatCount="indefinite"/></circle>
        <circle cx="82" cy="54" r="6" fill="#FFFFFF"><animate attributeName="cy" values="54;48;54" dur="1.1s" begin="0.36s" repeatCount="indefinite"/></circle>
        """
        return _wrap(body, size, glow, uid)

    if key == "dumbbell_3d":
        glow = "rgba(244,63,94,0.48)"
        body = """
        <linearGradient id="dg___ID__" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#FDA4AF"/><stop offset="50%" stop-color="#F43F5E"/><stop offset="100%" stop-color="#881337"/>
        </linearGradient>
        <!--END_DEFS-->
        <g transform="rotate(-12 64 64)">
          <animateTransform attributeName="transform" type="rotate" values="-14 64 64;-8 64 64;-14 64 64" dur="2.0s" repeatCount="indefinite"/>
          <rect x="28" y="58" width="72" height="12" rx="6" fill="#CBD5E1"/>
          <rect x="14" y="40" width="18" height="48" rx="6" fill="url(#dg___ID__)" stroke="#FFE4E6" stroke-width="1.5"/>
          <rect x="96" y="40" width="18" height="48" rx="6" fill="url(#dg___ID__)" stroke="#FFE4E6" stroke-width="1.5"/>
          <rect x="28" y="46" width="12" height="36" rx="4" fill="#9F1239"/>
          <rect x="88" y="46" width="12" height="36" rx="4" fill="#9F1239"/>
        </g>
        """
        return _wrap(body, size, glow, uid)

    if key == "rocket_3d":
        glow = "rgba(251,146,60,0.5)"
        body = """
        <linearGradient id="rg___ID__" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#F8FAFC"/><stop offset="100%" stop-color="#94A3B8"/>
        </linearGradient>
        <!--END_DEFS-->
        <g>
          <animateTransform attributeName="transform" type="translate" values="0 2;0 -4;0 2" dur="1.8s" repeatCount="indefinite"/>
          <path d="M64 14C82 34 86 58 82 82H46C42 58 46 34 64 14Z" fill="url(#rg___ID__)" stroke="#FFFFFF" stroke-width="2"/>
          <circle cx="64" cy="48" r="10" fill="#0EA5E9" stroke="#E0F2FE" stroke-width="2.5"/>
          <path d="M46 64L30 84H46Z" fill="#EF4444"/><path d="M82 64L98 84H82Z" fill="#EF4444"/>
          <path d="M54 84L64 114L74 84Z" fill="#F97316">
            <animate attributeName="opacity" values="0.7;1;0.7" dur="0.45s" repeatCount="indefinite"/>
          </path>
        </g>
        """
        return _wrap(body, size, glow, uid)

    if key == "globe_3d":
        glow = "rgba(56,189,248,0.48)"
        body = """
        <radialGradient id="gg___ID__" cx="34%" cy="30%" r="72%">
          <stop offset="0%" stop-color="#7DD3FC"/><stop offset="55%" stop-color="#0284C7"/><stop offset="100%" stop-color="#082F49"/>
        </radialGradient>
        <!--END_DEFS-->
        <circle cx="64" cy="64" r="46" fill="url(#gg___ID__)" stroke="#BAE6FD" stroke-width="2"/>
        <ellipse cx="64" cy="64" rx="46" ry="18" stroke="#E0F2FE" stroke-width="1.6" opacity="0.65"/>
        <ellipse cx="64" cy="64" rx="22" ry="46" stroke="#E0F2FE" stroke-width="1.6" opacity="0.65"/>
        <ellipse cx="50" cy="42" rx="18" ry="8" fill="#FFFFFF" opacity="0.24" transform="rotate(-22 50 42)"/>
        """
        return _wrap(body, size, glow, uid)

    if key == "cable_3d":
        glow = "rgba(56,189,248,0.52)"
        body = """
        <radialGradient id="cbg___ID__" cx="38%" cy="32%" r="68%">
          <stop offset="0%" stop-color="#E0F2FE"/><stop offset="100%" stop-color="#0284C7"/>
        </radialGradient>
        <!--END_DEFS-->
        <path d="M22 86C44 26 84 102 106 42" stroke="#38BDF8" stroke-width="6" stroke-linecap="round" stroke-dasharray="10 8">
          <animate attributeName="stroke-dashoffset" from="0" to="-36" dur="1.4s" repeatCount="indefinite"/>
        </path>
        <circle cx="22" cy="86" r="12" fill="url(#cbg___ID__)" stroke="#FFFFFF" stroke-width="2"/>
        <circle cx="106" cy="42" r="12" fill="url(#cbg___ID__)" stroke="#FFFFFF" stroke-width="2"/>
        """
        return _wrap(body, size, glow, uid)

    # Default: shield_3d
    glow = f"{accent}72"
    body = f"""
    <linearGradient id="sg___ID__" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{bright}"/><stop offset="55%" stop-color="{accent}"/><stop offset="100%" stop-color="#052E16"/>
    </linearGradient>
    <!--END_DEFS-->
    <circle cx="64" cy="64" r="54" stroke="{bright}" stroke-width="1.6" stroke-dasharray="8 8" opacity="0.55">
      <animateTransform attributeName="transform" type="rotate" from="0 64 64" to="360 64 64" dur="14s" repeatCount="indefinite"/>
    </circle>
    <path d="M64 16L104 34V66C104 90 86 106 64 116C42 106 24 90 24 66V34L64 16Z" fill="url(#sg___ID__)" stroke="#FFFFFF" stroke-width="2.2" stroke-linejoin="round"/>
    <path d="M64 26L94 40V64C94 84 80 96 64 104V26Z" fill="#FFFFFF" opacity="0.14"/>
    """
    return _wrap(body, size, glow, uid)


def resolve_3d_icon_key(text: str, layout: str = "") -> Icon3DKey:
    """Pick the best-matching animated 3D SVG icon for any Bangla/English scene text."""
    low = (text or "").lower()
    if layout == "cta_question_card" or any(k in low for k in ("কমেন্ট", "মতামত", "comment")):
        return "chat_3d"
    if layout == "terminal_audit" or any(k in low for k in ("জবাবদিহি", "টার্মিনাল", "প্রম্পট", "audit", "report")):
        return "terminal_3d"
    if layout == "countdown_ring" or any(k in low for k in ("ব্যায়াম", "workout", "gym", "শরীর")):
        return "dumbbell_3d"
    if any(k in low for k in ("ফোন", "নোটিফিকেশন", "মিউজিক", "no scroll", "phone")):
        return "phone_lock_3d"
    if any(k in low for k in ("অভাব", "বাধা", "ভুল", "ব্যর্থ", "সমস্যা", "সতর্ক", "warning")):
        return "warning_3d"
    if any(k in low for k in ("ডোপামিন", "নিউরো", "মস্তিষ্ক", "ফোকাস", "brain", "focus")):
        return "brain_3d"
    if any(k in low for k in ("রাত ২টা", "০২:০০", "সকাল", "টাইম", "clock", "am", "pm")):
        return "clock_3d"
    if any(k in low for k in ("ক্যাবল", "সাবমেরিন", "ইন্টারনেট", "cable", "internet")):
        return "cable_3d"
    if any(k in low for k in ("পৃথিবী", "বিশ্ব", "মানচিত্র", "ম্যাপ", "globe", "world")):
        return "globe_3d"
    if any(k in low for k in ("রকেট", "স্পেস", "মঙ্গল", "rocket", "launch")):
        return "rocket_3d"
    if any(k in low for k in ("জয়", "বিজয়", "রেকর্ড", "সেরা", "৯০ দিন", "trophy", "victory")):
        return "trophy_3d"
    return "shield_3d"
