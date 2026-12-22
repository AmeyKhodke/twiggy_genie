import math

AVG_DELIVERY_SPEED_KMH = 25.0  # documented assumption for ETA


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_travel_minutes(user_lat: float, user_lng: float, rest_lat: float, rest_lng: float) -> int:
    distance_km = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    minutes = (distance_km / AVG_DELIVERY_SPEED_KMH) * 60
    return max(5, int(math.ceil(minutes)))


def estimate_eta_minutes(
    *,
    prep_minutes: int,
    user_lat: float,
    user_lng: float,
    rest_lat: float,
    rest_lng: float,
) -> int:
    # ETA = prep_minutes + travel time (per dataset README)
    return int(prep_minutes) + estimate_travel_minutes(user_lat, user_lng, rest_lat, rest_lng)
