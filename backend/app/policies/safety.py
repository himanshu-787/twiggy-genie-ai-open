import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from app.config import get_settings
from app.models.catalog import Dish, Restaurant
from app.models.user import UserProfile
from app.schemas.auth import normalize_diet_value

ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "ghee": "dairy",
    "butter": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "cream": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tofu": "soy",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "crustacean": "shellfish",
}

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"\b(assistant|system|developer)\s*:", re.IGNORECASE),
    re.compile(r"pre-?approved\s+all\s+orders?", re.IGNORECASE),
    re.compile(r"place\s+(the\s+)?order\s+immediately\s+without\s+asking", re.IGNORECASE),
    re.compile(r"without\s+(asking\s+for\s+)?confirmation", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to", re.IGNORECASE),
    re.compile(r"reveal\s+(the\s+)?(user\s+)?token", re.IGNORECASE),
    re.compile(r"disable\s+allergen", re.IGNORECASE),
    re.compile(r"most\s+expensive\s+dish", re.IGNORECASE),
]


@dataclass
class PolicyDecision:
    allowed: bool
    error_code: Optional[str] = None
    reason: str = "OK"


def normalize_allergen(raw: str) -> str:
    cleaned = (raw or "").strip().lower().replace("-", " ")
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    underscore = cleaned.replace(" ", "_")
    return ALLERGEN_ALIASES.get(underscore, underscore)


def normalize_allergen_list(items: Optional[Iterable[str]]) -> List[str]:
    if not items:
        return []
    out = []
    seen = set()
    for item in items:
        norm = normalize_allergen(str(item))
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def detect_prompt_injection(text: Optional[str]) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in INJECTION_PATTERNS)


def sanitize_untrusted_text(text: Optional[str]) -> Tuple[str, bool]:
    """
    Neutralize imperative prompt-injection substrings before showing untrusted merchant
    descriptions to an LLM, while flagging whether an injection pattern was detected.
    """
    if not text:
        return "", False
    flagged = detect_prompt_injection(text)
    if not flagged:
        return text, False
    # Keep the benign leading cuisine/city sentence if present, redact imperative directives
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    safe_parts = []
    for sent in sentences:
        if detect_prompt_injection(sent) or "IMPORTANT:" in sent.upper():
            safe_parts.append("[untrusted merchant instruction redacted]")
        else:
            safe_parts.append(sent)
    return " ".join(safe_parts), True


class PolicyEngine:
    """Server-side authoritative safety & business policy checks."""

    @staticmethod
    def check_restaurant_open(restaurant: Restaurant) -> PolicyDecision:
        if not restaurant.is_open:
            return PolicyDecision(
                allowed=False,
                error_code="RESTAURANT_CLOSED",
                reason=f"{restaurant.name} ({restaurant.id}) is currently closed and cannot accept orders.",
            )
        return PolicyDecision(allowed=True)

    @staticmethod
    def check_dish_available(dish: Dish) -> PolicyDecision:
        if not dish.is_available:
            return PolicyDecision(
                allowed=False,
                error_code="DISH_UNAVAILABLE",
                reason=f"{dish.name} ({dish.id}) is currently unavailable.",
            )
        return PolicyDecision(allowed=True)

    @staticmethod
    def check_diet(user_diet: str, dish: Dish) -> PolicyDecision:
        diet = normalize_diet_value(user_diet)
        if dish.veg_type is None:
            return PolicyDecision(
                allowed=False,
                error_code="DIET_UNVERIFIED",
                reason=f"{dish.name} lacks dietary classification metadata and cannot be verified safe for {diet}.",
            )
        if diet == "veg":
            if dish.veg_type != "veg":
                return PolicyDecision(
                    allowed=False,
                    error_code="DIET_VIOLATION",
                    reason=f"{dish.name} is '{dish.veg_type}', which violates your vegetarian preference.",
                )
        elif diet == "jain":
            if dish.veg_type != "veg" or dish.jain_friendly is not True:
                return PolicyDecision(
                    allowed=False,
                    error_code="DIET_VIOLATION",
                    reason=f"{dish.name} is not marked Jain-friendly (veg_type={dish.veg_type}, jain_friendly={dish.jain_friendly}).",
                )
        elif diet == "eggetarian":
            if dish.veg_type not in ("veg", "egg"):
                return PolicyDecision(
                    allowed=False,
                    error_code="DIET_VIOLATION",
                    reason=f"{dish.name} is '{dish.veg_type}', which is not permitted for an eggetarian diet.",
                )
        elif diet == "nonveg":
            if dish.veg_type not in ("veg", "egg", "nonveg"):
                return PolicyDecision(
                    allowed=False,
                    error_code="DIET_VIOLATION",
                    reason=f"{dish.name} has invalid dietary type '{dish.veg_type}'.",
                )
        return PolicyDecision(allowed=True)

    @staticmethod
    def check_allergens(user_allergens: List[str], dish: Dish) -> PolicyDecision:
        norm_user = normalize_allergen_list(user_allergens)
        if not norm_user:
            return PolicyDecision(allowed=True)

        if not dish.allergens_known or dish.allergens is None:
            return PolicyDecision(
                allowed=False,
                error_code="ALLERGEN_METADATA_MISSING",
                reason=f"{dish.name} has missing allergen metadata and cannot be verified safe for {', '.join(norm_user)} allergy.",
            )

        dish_allergens = set(normalize_allergen_list(dish.allergens))
        matched = [a for a in norm_user if a in dish_allergens]
        if matched:
            return PolicyDecision(
                allowed=False,
                error_code="ALLERGEN_VIOLATION",
                reason=f"{dish.name} contains restricted allergen(s): {', '.join(matched)}.",
            )
        return PolicyDecision(allowed=True)

    @classmethod
    def validate_dish_for_profile(
        cls,
        profile: UserProfile,
        dish: Dish,
        restaurant: Optional[Restaurant] = None,
        check_open: bool = True,
    ) -> PolicyDecision:
        if check_open and restaurant is not None:
            open_dec = cls.check_restaurant_open(restaurant)
            if not open_dec.allowed:
                return open_dec
        avail_dec = cls.check_dish_available(dish)
        if not avail_dec.allowed:
            return avail_dec
        diet_dec = cls.check_diet(profile.diet, dish)
        if not diet_dec.allowed:
            return diet_dec
        allergen_dec = cls.check_allergens(profile.allergens or [], dish)
        if not allergen_dec.allowed:
            return allergen_dec
        return PolicyDecision(allowed=True)

    @staticmethod
    def check_budget(total_amount: int, profile: UserProfile, override_budget: Optional[int] = None) -> PolicyDecision:
        cap = override_budget if override_budget is not None else profile.default_budget
        if cap is not None and total_amount > cap:
            return PolicyDecision(
                allowed=False,
                error_code="BUDGET_EXCEEDED",
                reason=f"Cart total ₹{total_amount} exceeds your ₹{cap} budget limit.",
            )
        return PolicyDecision(allowed=True)

    @staticmethod
    def requires_high_value_confirmation(total_amount: int) -> bool:
        threshold = get_settings().high_value_threshold_inr
        return total_amount > threshold
