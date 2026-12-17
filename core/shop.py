"""Generalized e-commerce shop configuration.

Resolves shop/brand identity from SQLite settings (editable in the dashboard)
with .env/config fallbacks, so the studio is not hard-coded to a single brand.
"""

from __future__ import annotations

import re

from core.config import settings
from core.runtime import get_runtime_setting


def get_studio_name(default: str = "") -> str:
    return get_runtime_setting("STUDIO_NAME", settings.studio_name) or default or "Projukti Reels"


def get_shop_name(default: str = "") -> str:
    return get_runtime_setting("SHOP_NAME", settings.shop_name) or default or "My Shop"


def get_shop_url(default: str = "") -> str:
    return get_runtime_setting("SHOP_URL", settings.shop_url) or default or ""


def get_default_cta_keyword() -> str:
    return get_runtime_setting("DEFAULT_CTA_KEYWORD", settings.default_cta_keyword)


def get_default_hashtags() -> str:
    return get_runtime_setting("DEFAULT_HASHTAGS", settings.default_hashtags)


def parse_hashtags(raw: str) -> list[str]:
    """Parse a space/comma separated hashtag string into cleaned '#tag' items."""
    tags: list[str] = []
    for part in re.split(r"[\s,]+", raw):
        part = part.strip()
        if not part:
            continue
        tag = part if part.startswith("#") else f"#{part.lstrip('#')}"
        if tag not in tags:
            tags.append(tag)
    return tags