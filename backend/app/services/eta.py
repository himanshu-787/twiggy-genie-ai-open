import math
from typing import Tuple

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(EARTH_RADIUS_KM * c, 2)


def estimate_travel_minutes(user_lat: float, user_lng: float, rest_lat: float, rest_lng: float) -> Tuple[float, int]:
    """
    Deterministic distance-based delivery travel model (not live traffic).
    Assumes ~24 km/h average urban two-wheeler courier speed (2.5 min/km) plus 3 min pickup handoff,
    clamped to a minimum of 4 minutes.
    """
    dist = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    travel = max(4, round(dist * 2.5 + 3))
    return dist, travel


def estimate_total_eta(prep_minutes: int, user_lat: float, user_lng: float, rest_lat: float, rest_lng: float) -> Tuple[float, int, int]:
    dist, travel = estimate_travel_minutes(user_lat, user_lng, rest_lat, rest_lng)
    return dist, travel, prep_minutes + travel
