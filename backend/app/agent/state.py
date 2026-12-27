from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class GenieSessionState(BaseModel):
    """Structured persistent state tracked across conversation turns."""

    stage: str = "DISCOVERY"  # DISCOVERY | CART_BUILDING | AWAITING_CONFIRMATION | AWAITING_HIGH_VALUE_CONFIRMATION | ORDERED
    pending_confirmation_id: Optional[str] = None
    pending_cart_version: Optional[int] = None
    pending_total_amount: Optional[int] = None
    requires_high_value_confirmation: bool = False
    high_value_warning_shown: bool = False
    last_restaurant_id: Optional[str] = None
    last_restaurant_name: Optional[str] = None
    last_order_id: Optional[str] = None
    active_budget_override: Optional[int] = None
    last_clarification_question: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "GenieSessionState":
        if not data:
            return cls()
        return cls.model_validate(data)
