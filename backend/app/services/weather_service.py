"""Live weather service using Open-Meteo with TTL caching and graceful fallback."""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import BaseModel

from app.models.user import UserProfile

_WEATHER_CACHE_TTL_SECONDS = 600.0
_WEATHER_CACHE: Dict[tuple[float, float], tuple[float, "WeatherInfo"]] = {}

_CITY_COORDS: Dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


class WeatherInfo(BaseModel):
    city: str
    temperature_c: Optional[float] = None
    condition: str
    icon: str
    description: str
    suggested_foods: List[str]
    available: bool = True


def _interpret_wmo_weather(code: int, temp_c: float, is_day: int) -> tuple[str, str, str, List[str]]:
    """Map Open-Meteo WMO weather code & temperature to condition, icon, description, and food ideas."""
    if code in (95, 96, 99):
        return (
            "Thunderstorm",
            "⛈️",
            "Stormy weather — stay cozy indoors",
            ["Hot Biryani", "Masala Dosa", "Hot Chaat", "Warm Curries"],
        )
    if code in (51, 53, 55, 61, 63, 65, 80, 81, 82):
        return (
            "Rainy",
            "🌧️",
            "Rainy weather — great time for warm comfort food",
            ["Hot Biryani", "Masala Dosa", "Pav Bhaji", "Warm Curries"],
        )
    if code in (71, 73, 75, 77, 85, 86) or temp_c < 18.0:
        return (
            "Cold",
            "❄️",
            "Chilly weather — warm up with hearty meals",
            ["Hot Biryani", "Dal Makhani", "Butter Chicken", "Rogan Josh"],
        )
    if temp_c >= 31.0:
        return (
            "Hot",
            "🔥",
            "Hot weather — cool down with light, refreshing choices",
            ["Quinoa Salad", "Fruit Custard", "Sprouts Chaat", "Rasmalai"],
        )
    if code in (0, 1):
        return (
            "Sunny" if is_day else "Clear Night",
            "☀️" if is_day else "🌙",
            "Clear skies — fresh and light dishes fit great",
            ["Paneer Tikka Salad", "Idli Sambar", "Fruit Custard", "Dosa"],
        )
    return (
        "Partly Cloudy",
        "⛅",
        "Pleasant weather — anything from light snacks to biryani",
        ["Masala Dosa", "Paneer Butter Masala", "Biryani", "Chaat"],
    )


def _fetch_open_meteo(lat: float, lng: float) -> Dict[str, Any]:
    params = urlencode(
        {
            "latitude": lat,
            "longitude": lng,
            "current": "temperature_2m,weather_code,is_day",
            "timezone": "auto",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    req = Request(url, headers={"User-Agent": "TwiggyGenie/1.0"})
    with urlopen(req, timeout=4) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_weather_for_profile(profile: Optional[UserProfile]) -> WeatherInfo:
    """Fetch live weather for the user's city/coordinates with safe fallback."""
    city = (profile.city if profile and profile.city else "Bengaluru").strip()
    if profile and profile.latitude is not None and profile.longitude is not None:
        lat, lng = float(profile.latitude), float(profile.longitude)
    else:
        lat, lng = _CITY_COORDS.get(city.lower(), (12.9716, 77.5946))

    cache_key = (round(lat, 2), round(lng, 2))
    now = time.monotonic()
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _WEATHER_CACHE_TTL_SECONDS:
        return cached[1].model_copy(update={"city": city})

    try:
        raw = _fetch_open_meteo(lat, lng)
        current = raw.get("current") or {}
        temp_c = float(current["temperature_2m"])
        code = int(current.get("weather_code", 0))
        is_day = int(current.get("is_day", 1))
        condition, icon, desc, suggestions = _interpret_wmo_weather(code, temp_c, is_day)
        info = WeatherInfo(
            city=city,
            temperature_c=round(temp_c, 1),
            condition=condition,
            icon=icon,
            description=desc,
            suggested_foods=suggestions,
            available=True,
        )
        _WEATHER_CACHE[cache_key] = (now, info)
        return info
    except Exception:
        return WeatherInfo(
            city=city,
            temperature_c=None,
            condition="Unavailable",
            icon="🌤️",
            description="Live weather is currently unavailable.",
            suggested_foods=[],
            available=False,
        )
