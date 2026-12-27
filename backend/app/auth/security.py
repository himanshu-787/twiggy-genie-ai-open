import hashlib
import secrets
from datetime import timedelta
from typing import Tuple

import bcrypt

from app.config import get_settings
from app.database import utcnow

CITY_COORDINATES = {
    "Bengaluru": (12.9680, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.0590, 72.8782),
    "Pune": (18.5116, 73.8745),
}


def get_city_coordinates(city: str) -> Tuple[float, float]:
    return CITY_COORDINATES.get(city, CITY_COORDINATES["Bengaluru"])


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def generate_bearer_token() -> str:
    return f"twg_{secrets.token_urlsafe(32)}"


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def token_expiry():
    settings = get_settings()
    return utcnow() + timedelta(hours=settings.token_ttl_hours)
