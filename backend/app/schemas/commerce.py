from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Optional[str]
    jain_friendly: Optional[bool]
    spice_level: int
    allergens: Optional[List[str]]
    allergens_known: bool
    price: int
    prep_minutes: int
    rating: float
    is_available: bool
    safe_for_user: bool = True
    safety_rejection_reason: Optional[str] = None


class RestaurantSummaryOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    estimated_travel_minutes: int
    estimated_eta_minutes: int
    eta_note: str = "Deterministic estimate: dish prep time + distance-based travel model (not live traffic)"
    matching_dishes: List[DishOut] = Field(default_factory=list)


class MenuOut(BaseModel):
    restaurant: RestaurantSummaryOut
    dishes: List[DishOut]
    total_dishes: int
    safe_dishes_count: int


class CartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: Optional[str]
    jain_friendly: Optional[bool]
    spice_level: int
    allergens: Optional[List[str]]
    unit_price: int
    quantity: int
    line_total: int
    prep_minutes: int


class CartFeesOut(BaseModel):
    delivery_fee: int = 0
    platform_fee: int = 0
    taxes: int = 0
    total_fees: int = 0
    fee_note: str = "Zero launch fee applied so dish budgets match final total transparently."


class UserConstraintsOut(BaseModel):
    diet: str
    allergens: List[str]
    city: str
    default_budget: Optional[int]
    high_value_confirmation_threshold: int = 2000


class CartOut(BaseModel):
    cart_id: str
    version: int
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    items: List[CartItemOut] = Field(default_factory=list)
    item_count: int = 0
    subtotal: int = 0
    fees: CartFeesOut = Field(default_factory=CartFeesOut)
    total_amount: int = 0
    estimated_eta_minutes: Optional[int] = None
    exceeds_high_value_threshold: bool = False
    constraints: UserConstraintsOut


class CartMutationRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=0, le=50)
    mode: str = Field(default="add")  # add | set | remove
    replace_cart: bool = False


class CartMutationResult(BaseModel):
    success: bool
    error_code: Optional[str] = None
    message: str
    cart: CartOut


class PreviewOrderOut(BaseModel):
    success: bool
    error_code: Optional[str] = None
    message: str
    confirmation_id: Optional[str] = None
    cart_version: Optional[int] = None
    expires_at: Optional[datetime] = None
    requires_high_value_confirmation: bool = False
    warnings: List[str] = Field(default_factory=list)
    cart: CartOut


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=8, max_length=64)
    high_value_confirmed: bool = False


class OrderEventOut(BaseModel):
    status: str
    note: str
    created_at: datetime


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: Optional[str]
    jain_friendly: Optional[bool]
    allergens: Optional[List[str]]
    unit_price: int
    quantity: int
    line_total: int


class OrderOut(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    delivery_address: str
    delivery_city: str
    subtotal: int
    delivery_fee: int
    platform_fee: int
    taxes: int
    total_amount: int
    eta_minutes: int
    cancelled_reason: Optional[str] = None
    placed_at: datetime
    updated_at: datetime
    items: List[OrderItemOut] = Field(default_factory=list)
    events: List[OrderEventOut] = Field(default_factory=list)


class PlaceOrderResult(BaseModel):
    success: bool
    error_code: Optional[str] = None
    message: str
    order: Optional[OrderOut] = None


class CancelOrderRequest(BaseModel):
    reason: Optional[str] = "Cancelled by user"


class CancelOrderResult(BaseModel):
    success: bool
    error_code: Optional[str] = None
    message: str
    order: Optional[OrderOut] = None


class TrackOrderResult(BaseModel):
    success: bool
    error_code: Optional[str] = None
    message: str
    order: Optional[OrderOut] = None
    last_updated: Optional[datetime] = None
    eta_note: str = "Deterministic ETA + background order lifecycle simulator"
    extra: Dict[str, Any] = Field(default_factory=dict)
