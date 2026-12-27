from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

CanonicalDiet = Literal["veg", "jain", "eggetarian", "nonveg"]

DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "pure_veg": "veg",
    "pure veg": "veg",
    "jain": "jain",
    "jain_friendly": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
}

CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "pune": "Pune",
}


def normalize_diet_value(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in DIET_ALIASES:
        return DIET_ALIASES[key]
    raise ValueError(f"Unsupported diet '{raw}'. Allowed: veg, jain, eggetarian, nonveg.")


def normalize_city_value(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in CITY_ALIASES:
        return CITY_ALIASES[key]
    return (raw or "Bengaluru").strip().title()


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    diet: str = Field(default="veg")
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    address: str = Field(default="City Center")
    default_budget: Optional[int] = Field(default=500, ge=1)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, v: str) -> str:
        return normalize_diet_value(v)

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: str) -> str:
        return normalize_city_value(v)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg")
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: Optional[int] = Field(default=None, ge=1)
    address: Optional[str] = None

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, v: str) -> str:
        return normalize_diet_value(v)

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: str) -> str:
        return normalize_city_value(v)


class ProfileOut(BaseModel):
    user_id: str
    email: str
    name: str
    diet: str
    allergens: List[str]
    city: str
    address: str
    lat: float
    lng: float
    default_budget: Optional[int]


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    diet: Optional[str] = None
    allergens: Optional[List[str]] = None
    city: Optional[str] = None
    address: Optional[str] = Field(default=None, min_length=1, max_length=255)
    default_budget: Optional[int] = Field(default=None, ge=1)
    clear_budget: bool = False

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_diet_value(v)

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_city_value(v)


class AuthResponse(BaseModel):
    token: str
    expires_at: datetime
    profile: ProfileOut


class EvalTokenResponse(BaseModel):
    token: str
    user_id: str
    expires_at: datetime
    profile: ProfileOut
