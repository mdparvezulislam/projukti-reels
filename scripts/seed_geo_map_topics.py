"""Idempotent seeder for viral `geo_map_whatif` topics (Country Skit + What-If World Map styles).

Populates `db/projukti.db` with ready-to-launch, policy-safe, high-retention Bangla & global
map-animation topics with full structured facts, viral scores, and recommended angles.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.db import sqlite_store, utcnow_iso  # noqa: E402

GEO_MAP_SEED_TOPICS: list[dict[str, object]] = [
    {
        "source": "geo_map_seed",
        "title": "যদি একদিন সকাল ৬টায় পৃথিবীর ১৯৫টা দেশ একসাথে যুদ্ধ শুরু করে — শেষে টিকে থাকবে কে?",
        "url": "local://geo-map/195-country-what-if",
        "viral_score": 98.5,
        "recommended_angle": "what_if_war_map: 3D globe intro -> countdown ১৯৫→১ -> Bangladesh rivers, monsoon mud & rice reserves -> globe victory climax",
        "raw_text": (
            "কাল্পনিক What-If ম্যাপ অ্যানিমেশন: সকাল ছয়টায় সব চুক্তি ভেঙে পৃথিবীর ১৯৫টি দেশ আলাদা লড়াইয়ে নামে। "
            "প্রথম দিনেই ছোট দেশগুলো মানচিত্র থেকে হারিয়ে যায়। ইউরোপে জার্মানি ও ব্রিটেন, দক্ষিণ আমেরিকায় ব্রাজিল, "
            "এবং দক্ষিণ এশিয়ায় চীন এগিয়ে আসে। কিন্তু ৭০ লাখের মতো মোট জনবল/রিজার্ভ কৌশল, শত শত নদী, বর্ষার কাদা "
            "আর গোলাভরা ধানের মজুতের কারণে বদ্বীপ বাংলাদেশ এক বছর পর শক্তি সঞ্চয় করে চূড়ান্ত চমক দেখায়। "
            "(শুধুমাত্র কাল্পনিক ও বিনোদনমূলক ম্যাপ অ্যানিমেশন।)"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "যদি পুরো পৃথিবীতে শুধু ইন্টারনেট ও সাবমেরিন ক্যাবল একদিনে বন্ধ হয়ে যায় — কোন দেশ টিকে থাকবে?",
        "url": "local://geo-map/submarine-cable-blackout",
        "viral_score": 96.0,
        "recommended_angle": "what_if_war_map: glowing cable arcs across oceans snapping red -> country countdown -> Bangladesh/USA/Japan backup bars",
        "raw_text": (
            "বিশ্বের ৯৮% ইন্টারনেট ডেটা সমুদ্রের নিচের সাবমেরিন ক্যাবল দিয়ে চলে। যদি একদিন সকাল ৬টায় সব ক্যাবল কেটে যায়, "
            "প্রথম ১ ঘণ্টায় আমেরিকা ও ইউরোপের ব্যাংকিং ও শেয়ার বাজার থমকে যাবে। চীন, জাপান ও বাংলাদেশ কীভাবে লোকাল নেটওয়ার্ক, "
            "স্যাটেলাইট এবং ক্যাশ অর্থনীতি দিয়ে টিকে থাকবে — ম্যাপ অ্যানিমেশনে দেখুন!"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "বাংলাদেশ বনাম ভারত বনাম চীন: নদী, জনসংখ্যা ও জমির ঘনত্বের অবিশ্বাস্য ম্যাপ তুলনা!",
        "url": "local://geo-map/bd-india-china-density-skit",
        "viral_score": 95.2,
        "recommended_angle": "country_skit: talking countries (BGD, IND, CHN) with speaker pills, animated emojis & fact cards",
        "raw_text": (
            "ফানি ম্যাপ স্কিট: চীন আর ভারত নিজেদের বিশাল আয়তন নিয়ে গর্ব করছে। হঠাৎ বাংলাদেশ হেসে বলে — "
            "আমার আয়তন তোমাদের চেয়ে অনেক ছোট, কিন্তু প্রতি বর্গকিলোমিটারে মানুষ, শত শত নদী আর ফসলের হিসাবে আমি কিন্তু সবাইকে চমকে দেবো! "
            "দেখুন তিন দেশের মজার তুলনা: আয়তন, নদী, জনসংখ্যা ও রাজধানী ঢাকা, দিল্লি, বেইজিং।"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "যদি সব AI সুপারকম্পিউটার একসাথে প্রতিযোগিতায় নামে — কোন দেশ বিশ্ব চালাবে?",
        "url": "local://geo-map/ai-race-world-map",
        "viral_score": 94.8,
        "recommended_angle": "what_if_war_map: 3D globe AI glow -> USA, China, Japan, Europe, Bangladesh talent bars & trajectory arcs",
        "raw_text": (
            "যদি ২০২৭ সালে চিপ, ডেটা সেন্টার ও AI ইঞ্জিনিয়ার নিয়ে পৃথিবীর দেশগুলোর মধ্যে টেক রেস শুরু হয়! "
            "আমেরিকার GPU শক্তি, চীনের বিশাল ডেটা, জাপানের রোবোটিক্স, ইউরোপের আইন এবং বাংলাদেশের তরুণ ফ্রিল্যান্সার ও ডেভেলপার বাহিনী — "
            "ম্যাপ অ্যানিমেশন ড্যাশবোর্ডে দেখুন কোন দেশ এগিয়ে থাকবে!"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "পৃথিবীর সবচেয়ে অদ্ভুত সীমান্ত! যে দেশে ঢুকলে এক পায়েই বদলে যায় টাইম জোন",
        "url": "local://geo-map/weird-borders-map-skit",
        "viral_score": 93.4,
        "recommended_angle": "country_skit: zoom-in location pins, bouncing emojis, speech bubbles between Russia, China, France & Brazil",
        "raw_text": (
            "ম্যাপে এমন কিছু দেশ আছে যাদের সীমান্ত শুনলে বিশ্বাস করতে পারবেন না! রাশিয়ায় ১১টি টাইম জোন, "
            "ফ্রান্সের সবচেয়ে বড় স্থল সীমান্ত কিন্তু ইউরোপে নয় — বরং দক্ষিণ আমেরিকার ব্রাজিলের সাথে! "
            "আর চীন বিশাল হলেও চলে মাত্র ১টি টাইম জোনে। ম্যাপে জুম করে মজার এই গল্পটি দেখুন।"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "যদি সমুদ্রপৃষ্ঠ ১০ মিটার বেড়ে যায় — পৃথিবীর কোন দেশ ও শহর আগে পানিতে তলিয়ে যাবে?",
        "url": "local://geo-map/sea-level-rise-10m",
        "viral_score": 93.0,
        "recommended_angle": "what_if_war_map: rain VFX + glowing blue rivers + coastal warning alerts across BGD, USA, NLD, JPN",
        "raw_text": (
            "যদি মেরু অঞ্চলের বরফ গলে সমুদ্রপৃষ্ঠ ১০ মিটার উঠে যায়, তবে বিশ্ব মানচিত্রের চেহারা কেমন হবে? "
            "বাংলাদেশের উপকূল, ভারতের কলকাতা, আমেরিকার ফ্লোরিডা ও জাপানের উপকূলীয় শহরগুলো কতটা ঝুঁকিতে থাকবে — "
            "নদী নেটওয়ার্ক ও বৃষ্টির VFX সহ ম্যাপ সিমুলেশন!"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "যদি বাংলাদেশ ও জাপান একে অপরের সাথে জায়গা বদল করে — তাহলে কী হবে?",
        "url": "local://geo-map/bd-japan-swap-whatif",
        "viral_score": 92.6,
        "recommended_angle": "country_skit: BGD and JPN swap talk with emoji expressions, volcano/monsoon/rice/tech fact cards",
        "raw_text": (
            "একটা মজার What-If: যদি বাংলাদেশ আর জাপান মানচিত্রে একে অপরের জায়গা বদল করে! "
            "জনসংখ্যা প্রায় কাছাকাছি, কিন্তু বাংলাদেশকে সামলাতে হবে প্রশান্ত মহাসাগরের টাইফুন ও ভূমিকম্প, "
            "আর জাপান পাবে পদ্মা-মেঘনা-যমুনার উর্বর মাটি ও বর্ষার বৃষ্টি! কে কীভাবে মানিয়ে নেবে?"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "রকেট ও স্যাটেলাইট রেসে কে জিতবে? আমেরিকা, চীন, ভারত নাকি ইউরোপ?",
        "url": "local://geo-map/space-race-world-map",
        "viral_score": 91.9,
        "recommended_angle": "what_if_war_map: globe intro + curved rocket launch arcs + launch counter bars",
        "raw_text": (
            "চাঁদে আর মঙ্গলে আগে ঘাঁটি গাড়বে কে? আমেরিকার SpaceX/NASA, চীনের তিয়ানগং স্টেশন, "
            "ভারতের চন্দ্রযান সাফল্য নাকি ইউরোপের Ariane রকেট? ম্যাপে রকেট ট্র্যাজেক্টরি ও শক্তির তুলনা!"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "গোল্ডেন রাইস থেকে টেক রপ্তানি: বাংলাদেশের ৫টি অজানা বিশ্ব রেকর্ড ম্যাপে দেখুন!",
        "url": "local://geo-map/bangladesh-5-world-records",
        "viral_score": 91.5,
        "recommended_angle": "country_skit: BGD speaking proudly with fact cards, animated crown/trophy emojis & river glow",
        "raw_text": (
            "অনেকেই জানে না, ছোট্ট এই বাংলাদেশ বেশ কিছু ক্ষেত্রে পৃথিবীতে শীর্ষের দিকে! "
            "ধান উৎপাদনে শীর্ষ ৩, পোশাক রপ্তানিতে শীর্ষ ২, মিঠাপানির মাছ ও সবজি উৎপাদনেও দারুণ অবস্থান — "
            "ম্যাপে ফ্যাক্ট কার্ড ও অ্যানিমেটেড বার চার্টে দেখে নিন বাংলাদেশের শক্তি।"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "যদি ইউরোপের সব দেশ আবার এক হয়ে যেত — আমেরিকা ও চীনের চেয়ে বড় সুপারপাওয়ার হতো?",
        "url": "local://geo-map/united-europe-superpower",
        "viral_score": 90.8,
        "recommended_angle": "what_if_war_map: Europe flag merge animation + GDP/population comparison bars against USA & China",
        "raw_text": (
            "জার্মানি, ফ্রান্স, ইতালি ও ব্রিটেন যদি একসাথে একটি সুপারপাওয়ার হতো, তবে তাদের অর্থনীতি ও প্রযুক্তি শক্তি "
            "আমেরিকা আর চীনের সাথে কীভাবে পাল্লা দিত? ম্যাপ অ্যানিমেশন ও ডেটা বারে দেখুন হিসাবটা।"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "পৃথিবীর সবচেয়ে ব্যস্ত ৫টি সমুদ্রপথ! একটা বন্ধ হলেই পুরো বিশ্বে দাম বেড়ে যায়!",
        "url": "local://geo-map/global-shipping-chokepoints",
        "viral_score": 90.2,
        "recommended_angle": "what_if_war_map: glowing curved trade routes through Bay of Bengal, Malacca, Suez & Panama + alert badge",
        "raw_text": (
            "মালাক্কা প্রণালি, সুয়েজ খাল, হরমুজ প্রণালি ও বঙ্গোপসাগর — মাত্র কয়েক কিলোমিটারের এই পথগুলো দিয়ে "
            "বিশ্বের বেশিরভাগ তেল, গ্যাস ও পণ্য যায়। কোনো একটা পথ বন্ধ হলে বাংলাদেশে আর বিশ্বে কী প্রভাব পড়ে?"
        ),
    },
    {
        "source": "geo_map_seed",
        "title": "যদি সব দেশ মিলে একটিমাত্র গ্লোবাল কারেন্সি চালু করতো — ডলার, ইউরো নাকি নতুন কিছু?",
        "url": "local://geo-map/single-world-currency-whatif",
        "viral_score": 89.6,
        "recommended_angle": "country_skit: USA, CHN, DEU, IND & BGD debating with speech bubbles, emojis & dashboard bars",
        "raw_text": (
            "মজার ম্যাপ ডিবেট: আমেরিকা বলছে ডলারই সেরা, চীন চাইছে ইউয়ান, ইউরোপ বলছে ইউরো — "
            "আর বাংলাদেশ বলছে যাই হোক, রেমিট্যান্স যেন দ্রুত ও কম খরচে আসে! ম্যাপে দেখুন কোন মুদ্রা কত শক্তিশালী।"
        ),
    },
]


def seed_geo_map_topics() -> dict[str, int]:
    """Insert/refresh curated `geo_map_whatif` topics without duplicating existing URLs."""
    now = utcnow_iso()
    inserted = 0
    refreshed = 0
    for item in GEO_MAP_SEED_TOPICS:
        url = str(item["url"])
        existing = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (url,))
        if existing:
            sqlite_store.execute(
                """
                UPDATE topics
                SET title = ?, raw_text = ?, viral_score = ?, recommended_angle = ?,
                    category = 'geo_map_whatif', created_at = ?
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
                VALUES (?, ?, ?, ?, ?, 0.05, ?, 'new', 'geo_map_whatif', ?)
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
    return {"inserted": inserted, "refreshed": refreshed, "total": len(GEO_MAP_SEED_TOPICS)}


if __name__ == "__main__":
    res = seed_geo_map_topics()
    print("Seeded geo_map_whatif topics:", res)
