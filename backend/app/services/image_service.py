"""Deterministic, dish-specific food & restaurant image mapping with caching."""

from __future__ import annotations

import re
from functools import lru_cache

# Curated, reliable food photography URLs mapped to each of the 46 base dishes
# in the Twiggy Genie catalog (covering all 3,000 dishes without 3,000 duplicate files).
_DISH_IMAGE_MAP: dict[str, str] = {
    "aloo paratha": "https://images.unsplash.com/photo-1626132647523-66f5bf380027?w=600&auto=format&fit=crop",
    "bhel puri": "https://images.unsplash.com/photo-1606491956689-2ea866880c84?w=600&auto=format&fit=crop",
    "butter chicken": "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=600&auto=format&fit=crop",
    "chettinad chicken": "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=600&auto=format&fit=crop",
    "chicken kathi roll": "https://images.unsplash.com/photo-1626700051175-6818013e1d4f?w=600&auto=format&fit=crop",
    "chilli paneer": "https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=600&auto=format&fit=crop",
    "chocolate brownie": "https://images.unsplash.com/photo-1606313564200-e75d5e30476c?w=600&auto=format&fit=crop",
    "chole bhature": "https://images.unsplash.com/photo-1626132647523-66f5bf380027?w=600&auto=format&fit=crop",
    "crab masala": "https://images.unsplash.com/photo-1559737558-2f5a35f4523b?w=600&auto=format&fit=crop",
    "dabeli": "https://images.unsplash.com/photo-1601050690597-df0568f70950?w=600&auto=format&fit=crop",
    "dal makhani": "https://images.unsplash.com/photo-1546833999-b9f581a1996d?w=600&auto=format&fit=crop",
    "egg biryani": "https://images.unsplash.com/photo-1563379091339-03246963d51a?w=600&auto=format&fit=crop",
    "egg fried rice": "https://images.unsplash.com/photo-1603133872878-684f208fb84b?w=600&auto=format&fit=crop",
    "fish fry": "https://images.unsplash.com/photo-1519708227418-c8fd9a32b7a2?w=600&auto=format&fit=crop",
    "fruit custard": "https://images.unsplash.com/photo-1488477181946-6428a0291777?w=600&auto=format&fit=crop",
    "grilled chicken bowl": "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?w=600&auto=format&fit=crop",
    "gulab jamun": "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?w=600&auto=format&fit=crop",
    "hyderabadi chicken biryani": "https://images.unsplash.com/photo-1563379091339-03246963d51a?w=600&auto=format&fit=crop",
    "idli sambar": "https://images.unsplash.com/photo-1589301760014-d929f3979dbc?w=600&auto=format&fit=crop",
    "jeera rice": "https://images.unsplash.com/photo-1516684732162-798a0062be99?w=600&auto=format&fit=crop",
    "kadai paneer": "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?w=600&auto=format&fit=crop",
    "kung pao chicken": "https://images.unsplash.com/photo-1525755662778-989d0524087e?w=600&auto=format&fit=crop",
    "lemon rice": "https://images.unsplash.com/photo-1596797038530-2c107229654b?w=600&auto=format&fit=crop",
    "masala dosa": "https://images.unsplash.com/photo-1668236543090-82eba5ee5976?w=600&auto=format&fit=crop",
    "medu vada": "https://images.unsplash.com/photo-1630383249896-424e482df921?w=600&auto=format&fit=crop",
    "millet khichdi": "https://images.unsplash.com/photo-1546833999-b9f581a1996d?w=600&auto=format&fit=crop",
    "mutton biryani": "https://images.unsplash.com/photo-1633945274405-b6c8069047b0?w=600&auto=format&fit=crop",
    "mysore masala dosa": "https://images.unsplash.com/photo-1668236543090-82eba5ee5976?w=600&auto=format&fit=crop",
    "paneer biryani": "https://images.unsplash.com/photo-1589302168068-964664d93dc0?w=600&auto=format&fit=crop",
    "paneer butter masala": "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?w=600&auto=format&fit=crop",
    "paneer tikka salad": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&auto=format&fit=crop",
    "pani puri": "https://images.unsplash.com/photo-1601050690597-df0568f70950?w=600&auto=format&fit=crop",
    "pav bhaji": "https://images.unsplash.com/photo-1606491956689-2ea866880c84?w=600&auto=format&fit=crop",
    "peanut chikki": "https://images.unsplash.com/photo-1599599810769-bcde5a160d32?w=600&auto=format&fit=crop",
    "prawn curry": "https://images.unsplash.com/photo-1559737558-2f5a35f4523b?w=600&auto=format&fit=crop",
    "quinoa salad": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&auto=format&fit=crop",
    "rasmalai": "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?w=600&auto=format&fit=crop",
    "rava upma": "https://images.unsplash.com/photo-1589301760014-d929f3979dbc?w=600&auto=format&fit=crop",
    "rogan josh": "https://images.unsplash.com/photo-1545247181-516773cae754?w=600&auto=format&fit=crop",
    "schezwan fried rice": "https://images.unsplash.com/photo-1603133872878-684f208fb84b?w=600&auto=format&fit=crop",
    "sprouts chaat": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&auto=format&fit=crop",
    "vada pav": "https://images.unsplash.com/photo-1606491956689-2ea866880c84?w=600&auto=format&fit=crop",
    "veg dum biryani": "https://images.unsplash.com/photo-1589302168068-964664d93dc0?w=600&auto=format&fit=crop",
    "veg hakka noodles": "https://images.unsplash.com/photo-1569718212165-3a8278d5f624?w=600&auto=format&fit=crop",
    "veg manchurian": "https://images.unsplash.com/photo-1525755662778-989d0524087e?w=600&auto=format&fit=crop",
    "veg thali (coastal)": "https://images.unsplash.com/photo-1546833999-b9f581a1996d?w=600&auto=format&fit=crop",
}

_CUISINE_IMAGE_MAP: dict[str, str] = {
    "south indian": "https://images.unsplash.com/photo-1668236543090-82eba5ee5976?w=600&auto=format&fit=crop",
    "north indian": "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?w=600&auto=format&fit=crop",
    "biryani": "https://images.unsplash.com/photo-1563379091339-03246963d51a?w=600&auto=format&fit=crop",
    "chinese": "https://images.unsplash.com/photo-1569718212165-3a8278d5f624?w=600&auto=format&fit=crop",
    "street food": "https://images.unsplash.com/photo-1601050690597-df0568f70950?w=600&auto=format&fit=crop",
    "healthy": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&auto=format&fit=crop",
    "desserts": "https://images.unsplash.com/photo-1578985545062-69928b1d9587?w=600&auto=format&fit=crop",
    "seafood": "https://images.unsplash.com/photo-1519708227418-c8fd9a32b7a2?w=600&auto=format&fit=crop",
}

_KEYWORD_FALLBACKS: dict[str, str] = {
    "biryani": _DISH_IMAGE_MAP["hyderabadi chicken biryani"],
    "dosa": _DISH_IMAGE_MAP["masala dosa"],
    "idli": _DISH_IMAGE_MAP["idli sambar"],
    "paneer": _DISH_IMAGE_MAP["paneer butter masala"],
    "chicken": _DISH_IMAGE_MAP["butter chicken"],
    "fried rice": _DISH_IMAGE_MAP["egg fried rice"],
    "noodles": _DISH_IMAGE_MAP["veg hakka noodles"],
    "salad": _DISH_IMAGE_MAP["quinoa salad"],
    "brownie": _DISH_IMAGE_MAP["chocolate brownie"],
    "prawn": _DISH_IMAGE_MAP["prawn curry"],
    "fish": _DISH_IMAGE_MAP["fish fry"],
    "burger": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=600&auto=format&fit=crop",
    "pizza": "https://images.unsplash.com/photo-1513104890138-7c749659a591?w=600&auto=format&fit=crop",
}

GENERIC_FOOD_IMAGE = (
    "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?w=600&auto=format&fit=crop"
)

_VARIANT_SUFFIX_RE = re.compile(r"\s*\((combo|large|regular|special)\)\s*$", re.IGNORECASE)


def normalize_base_dish_name(dish_name: str) -> str:
    """Strip variant suffixes like (Combo)/(Large)/(Regular)/(Special)."""
    cleaned = _VARIANT_SUFFIX_RE.sub("", (dish_name or "").strip()).strip().lower()
    return cleaned


@lru_cache(maxsize=512)
def get_dish_image_url(dish_name: str) -> str:
    """Return a deterministic, dish-specific image URL for any dish name."""
    base = normalize_base_dish_name(dish_name)
    if base in _DISH_IMAGE_MAP:
        return _DISH_IMAGE_MAP[base]

    for keyword, url in sorted(_KEYWORD_FALLBACKS.items(), key=lambda kv: len(kv[0]), reverse=True):
        if keyword in base:
            return url

    return GENERIC_FOOD_IMAGE


@lru_cache(maxsize=128)
def get_restaurant_image_url(cuisine: str) -> str:
    """Return a representative cuisine image URL for a restaurant."""
    key = (cuisine or "").strip().lower()
    return _CUISINE_IMAGE_MAP.get(key, GENERIC_FOOD_IMAGE)
