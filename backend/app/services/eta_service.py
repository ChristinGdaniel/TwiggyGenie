"""Haversine distance and delivery ETA calculation service."""

import math
from typing import Optional

EARTH_RADIUS_KM = 6371.0
AVERAGE_DELIVERY_SPEED_KMPH = 25.0
DISPATCH_OVERHEAD_MINUTES = 5
DEFAULT_TRAVEL_MINUTES_FALLBACK = 15


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(d_lambda / 2.0) ** 2)
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(EARTH_RADIUS_KM * c, 2)


def estimate_travel_minutes(distance_km: Optional[float]) -> int:
    """Estimate road travel time in minutes from distance.

    Formula: round((distance_km / 25.0 km/h) * 60) + 5 min dispatch overhead.
    Falls back to 15 minutes when user coordinates are unavailable.
    """
    if distance_km is None:
        return DEFAULT_TRAVEL_MINUTES_FALLBACK
    ride_minutes = round((distance_km / AVERAGE_DELIVERY_SPEED_KMPH) * 60.0)
    return max(1, ride_minutes) + DISPATCH_OVERHEAD_MINUTES


def calculate_delivery_eta(
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: Optional[float],
    user_lng: Optional[float],
) -> tuple[Optional[float], int]:
    """Return (distance_km, total_eta_minutes) for a dish/restaurant."""
    if user_lat is not None and user_lng is not None:
        distance = haversine_km(user_lat, user_lng, restaurant_lat, restaurant_lng)
    else:
        distance = None
    travel = estimate_travel_minutes(distance)
    return distance, prep_minutes + travel
