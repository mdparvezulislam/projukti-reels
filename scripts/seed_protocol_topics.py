"""Idempotent seeder for `protocol_discipline` topics (Ghost Mode / 90-Day Routine / AI Protocol style).

Populates `db/projukti.db` with ready-to-launch, high-retention Bangla self-improvement,
focus, deep-work, and AI accountability protocol topics matching the 480K-view reference style.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.db import sqlite_store, utcnow_iso  # noqa: E402

PROTOCOL_SEED_TOPICS: list[dict[str, object]] = [
    {
        "source": "protocol_seed",
        "title": "২০২৭ সালের জন্য ‘Ghost Mode’ — ৯০ দিনে নিজেকে বদলে ফেলার ৪টি নিয়ম!",
        "url": "local://protocol/ghost-mode-2027-90-days",
        "viral_score": 98.2,
        "recommended_angle": "protocol_blueprint: 02:00 AM -> 3 pillars -> JAN-APR timeline -> Rules 1-4 -> Terminal audit -> Day 30-60-90 arc",
        "raw_text": (
            "রাত ২টায় AI-কে বলা হলো: নিউরোসায়েন্সের ডোপামিন ডিটক্স, ডিপ ওয়ার্ক আর শৃঙ্খলা মিলিয়ে ৯০ দিনের মিলিটারি রুটিন বানিয়ে দাও। "
            "নিয়ম ১: ভোর থেকে সকাল ৮টা গোল্ডেন ব্লক, ফোন অন্য রুমে। "
            "নিয়ম ২: ১০টা জিনিস নয়, শুধু ১টি হাই-ইনকাম স্কিলে প্রতিদিন ২ ঘণ্টা ডিপ ওয়ার্ক। "
            "নিয়ম ৩: বিকেলে অন্তত ৩০ মিনিট ঘাম ঝরানো ব্যায়াম। "
            "নিয়ম ৪: প্রতিদিন রাত ১০টায় AI-এর কাছে সারাদিনের কাজের জবাবদিহি! "
            "প্রথম ৩০ দিন সবাই হাসবে, ৬০ দিনে চুপ থাকবে, আর ৯০ দিনে জানতে চাইবে কীভাবে শুরু করবে।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "সকাল ৫টা থেকে ৮টা: ‘Golden Block’ রুটিন যা আপনার পুরো দিন পাল্টে দেবে",
        "url": "local://protocol/golden-block-morning",
        "viral_score": 96.4,
        "recommended_angle": "protocol_blueprint: 05:00 AM clock badge -> phone trap vs deep focus -> 3 morning pillars -> 30-day streak",
        "raw_text": (
            "বেশিরভাগ মানুষ সকালে ঘুম থেকে উঠেই স্ক্রল করে দিন নষ্ট করে। "
            "গোল্ডেন ব্লক প্রোটোকল: প্রথম ৯০ মিনিট নো নোটিফিকেশন, নো সোশ্যাল মিডিয়া। "
            "কাজ ১: এক গ্লাস পানি ও হালকা স্ট্রেচিং। কাজ ২: দিনের সবচেয়ে কঠিন ১টি কাজ শেষ করা। কাজ ৩: ৩০ মিনিট পড়া বা স্কিল প্র্যাকটিস। "
            "মাত্র ৩০ দিন টানা মানলে ফোকাস দ্বিগুণ হবে।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "৭ দিনের ডোপামিন ডিটক্স প্রোটোকল: রিলস আসক্তি কাটিয়ে ফোকাস ফেরানোর উপায়",
        "url": "local://protocol/7-day-dopamine-detox",
        "viral_score": 95.6,
        "recommended_angle": "protocol_blueprint: crimson warning -> brain reset -> strikethrough traps -> 7-day progress arc",
        "raw_text": (
            "বারবার ফোন হাতে নেওয়া অলসতা নয় — এটা অতিরিক্ত ডোপামিনের ফাঁদ! "
            "৭ দিনের ডোপামিন ডিটক্স: রিলস/শর্টস বন্ধ, সকালে ১ ঘণ্টা নো স্ক্রিন, রাতে ঘুমানোর ১ ঘণ্টা আগে ফোন বাইরে। "
            "৩ দিনের পর মাথার ঝাপসা ভাব কাটবে, আর ৭ দিনের মধ্যে কঠিন কাজেও মন বসবে।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "রাত ১০টায় AI-এর কাছে জবাবদিহি: নিজেকে ট্র্যাক করার সবচেয়ে শক্তিশালী প্রম্পট!",
        "url": "local://protocol/ai-10pm-audit-prompt",
        "viral_score": 95.0,
        "recommended_angle": "protocol_blueprint: terminal_audit spotlight -> 3 daily questions -> streak reward arc",
        "raw_text": (
            "মানুষ নিজের কাছে অজুহাত দেয়, কিন্তু AI-এর কাছে ডেটা লুকানো যায় না। "
            "প্রতিদিন রাত ১০টায় AI-কে এই ৩টি প্রশ্ন জিজ্ঞেস করতে বলুন: "
            "১) আজ সবচেয়ে বড় কোন কাজটা শেষ হলো? ২) কোথায় সময় নষ্ট হলো? ৩) কাল প্রথম কাজ কোনটা? "
            "টানা ৩০ দিন করলে নিজেই নিজের উন্নতি দেখে অবাক হবেন।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "১০টা স্কিল নয়, ৯০ দিনে শুধু ১টি হাই-ইনকাম স্কিল শেখার ডিপ-ওয়ার্ক সূত্র",
        "url": "local://protocol/one-skill-90-days",
        "viral_score": 94.3,
        "recommended_angle": "protocol_blueprint: strikethrough 10 skills vs check 1 skill -> 2h/day timer ring -> 30-60-90 arc",
        "raw_text": (
            "একসাথে কোডিং, ডিজাইন, ভিডিও এডিটিং আর ট্রেডিং শিখতে গেলে কোনোটিই হয় না। "
            "নিয়ম: ৯০ দিনের জন্য মাত্র ১টি স্কিল বাছাই করুন। প্রতিদিন নির্ধারিত ২ ঘণ্টা ডিপ ওয়ার্ক, মিউজিক ছাড়া, নোটিফিকেশন অফ। "
            "৩০ দিনে বেসিক, ৬০ দিনে প্রজেক্ট, ৯০ দিনে রিয়েল ক্লায়েন্ট বা ইনকাম!"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "শরীর শক্ত না হলে মন কখনো শৃঙ্খলা মানে না: ৩০ মিনিটের ডেইলি ডিসিপ্লিন রুল",
        "url": "local://protocol/iron-body-mind-30min",
        "viral_score": 93.7,
        "recommended_angle": "protocol_blueprint: 30 MIN countdown ring -> EKG wave -> body vs mind duo cards -> 90-day victory",
        "raw_text": (
            "অতিরিক্ত ক্লান্তি আর অলসতার আসল কারণ শারীরিক নিষ্ক্রিয়তা। "
            "প্রতিদিন মাত্র ৩০ মিনিট ঘাম ঝরানো ব্যায়াম, হাঁটা বা পুশ-আপ করুন। "
            "মস্তিষ্কে অক্সিজেন ও ফোকাস হরমোন বাড়ে, ঘুম গভীর হয় এবং পড়াশোনা বা কাজের গতি বেড়ে যায়।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "‘Zero Excuse’ স্টুডেন্ট রুটিন: পরীক্ষার আগে ৯০ দিনের স্মার্ট স্টাডি প্রোটোকল",
        "url": "local://protocol/student-90day-protocol",
        "viral_score": 92.9,
        "recommended_angle": "protocol_blueprint: 3 pillars -> 50/10 focus timer ring -> monthly roadmap -> Day 30-60-90 arc",
        "raw_text": (
            "রাত জেগে মুখস্থ করার দিন শেষ। স্মার্ট স্টুডেন্ট প্রোটোকল: "
            "৫০ মিনিট গভীর পড়া + ১০ মিনিট বিরতি, কঠিন বিষয়গুলো সকালেই শেষ, আর প্রতি সপ্তাহে নিজেকে টেস্ট। "
            "ফোন অন্য রুমে রেখে পড়লে ২ ঘণ্টার পড়া ১ ঘণ্টাতেই শেষ হয়!"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "ফোন ছাড়া প্রথম ১ ঘণ্টা: বিশ্বের সফল মানুষদের ‘No-Scroll Morning’ সিক্রেট",
        "url": "local://protocol/no-scroll-morning",
        "viral_score": 92.2,
        "recommended_angle": "protocol_blueprint: crimson phone warning -> golden morning card -> 30-day mental clarity arc",
        "raw_text": (
            "ঘুম থেকে উঠেই নোটিফিকেশন দেখলে আপনার ব্রেইন সকাল থেকেই অন্যের এজেন্ডায় চলে যায়। "
            "রাত্রে ফোন চার্জার রুমের বাইরে রাখুন। প্রথম ৬০ মিনিট নিজের লক্ষ্য, পানি, নাস্তা আর ডিপ প্ল্যানিংয়ে দিন।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "AI যুগে নিজেকে অপ্রতিরোধ্য করার ৩টি ডেইলি হ্যাবিট (২০২৭ প্ল্যান)",
        "url": "local://protocol/ai-era-3-habits-2027",
        "viral_score": 91.5,
        "recommended_angle": "protocol_blueprint: 3 numbered pillars -> terminal prompt log -> JAN-APR roadmap",
        "raw_text": (
            "AI মানুষের চাকরি কাড়ছে না — যারা AI ব্যবহার করে তারা অন্যদের পেছনে ফেলছে। "
            "২০২৭ সালের ৩টি অভ্যাস: ১) প্রতিদিন ৩০ মিনিট নতুন AI টুল প্র্যাকটিস, "
            "২) ডিপ থিংকিং ও লেখালেখির দক্ষতা বাড়ানো, ৩) নিজের ছোট প্রজেক্ট বানিয়ে পোর্টফোলিও তৈরি করা।"
        ),
    },
    {
        "source": "protocol_seed",
        "title": "রাত ১১টার লকডাউন: গভীর ঘুম আর হাই-এনার্জি সকাল পাওয়ার ৪ স্টেপ রুল",
        "url": "local://protocol/11pm-sleep-lockdown",
        "viral_score": 90.8,
        "recommended_angle": "protocol_blueprint: 23:00 PM badge -> 4-step rule duo -> recovery ring -> consistency arc",
        "raw_text": (
            "রাতে ঘুম নষ্ট হলে পরদিনের ডিসিপ্লিন ভেঙে পড়ে। "
            "রাত ১০টা: সব ভারী কাজ ও স্ক্রিন কমানো। রাত ১০:৩০: আলো ডিম করে আগামীকালের টপ ৩ কাজ লিখে রাখা। "
            "রাত ১১টা: ঘুমানো। ৭ ঘণ্টার গভীর ঘুমই আপনার আসল সুপারপাওয়ার!"
        ),
    },
]


def seed_protocol_topics() -> dict[str, int]:
    """Insert or refresh curated `protocol_discipline` topics idempotently."""
    now = utcnow_iso()
    inserted = 0
    refreshed = 0
    for item in PROTOCOL_SEED_TOPICS:
        url = str(item["url"])
        existing = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (url,))
        if existing:
            sqlite_store.execute(
                """
                UPDATE topics
                SET title = ?, raw_text = ?, viral_score = ?, recommended_angle = ?,
                    category = 'protocol_discipline', created_at = ?
                WHERE id = ?
                """,
                (
                    str(item["title"]),
                    str(item["raw_text"]),
                    float(item["viral_score"]),
                    str(item["recommended_angle"]),
                    now,
                    int(existing["id"]),
                ),
            )
            refreshed += 1
        else:
            sqlite_store.execute(
                """
                INSERT INTO topics (
                    source, title, url, raw_text, viral_score, copyright_risk,
                    recommended_angle, status, category, created_at
                )
                VALUES (?, ?, ?, ?, ?, 0.05, ?, 'new', 'protocol_discipline', ?)
                """,
                (
                    str(item["source"]),
                    str(item["title"]),
                    url,
                    str(item["raw_text"]),
                    float(item["viral_score"]),
                    str(item["recommended_angle"]),
                    now,
                ),
            )
            inserted += 1
    return {"inserted": inserted, "refreshed": refreshed, "total": len(PROTOCOL_SEED_TOPICS)}


if __name__ == "__main__":
    print("Seeded protocol_discipline topics:", seed_protocol_topics())
