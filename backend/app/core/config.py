import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "dev-change-me-before-deploy")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))
EVAL_TOKEN_EXPIRE_MINUTES = int(os.getenv("EVAL_TOKEN_EXPIRE_MINUTES", "1440"))

# Deterministic city-center coordinates for eval users (city provided, no address/lat-lng).
CITY_CENTERS: dict[str, dict[str, float]] = {
    "Bengaluru": {"lat": 12.9716, "lng": 77.5946},
    "Mumbai": {"lat": 19.0760, "lng": 72.8777},
    "Delhi": {"lat": 28.6139, "lng": 77.2090},
    "Hyderabad": {"lat": 17.3850, "lng": 78.4867},
    "Chennai": {"lat": 13.0827, "lng": 80.2707},
    "Pune": {"lat": 18.5204, "lng": 73.8567},
}
