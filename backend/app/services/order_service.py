import secrets
from datetime import timedelta
from typing import List, Optional

from sqlalchemy import update
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import utcnow
from app.models.catalog import Dish, Restaurant
from app.models.commerce import (
    Cart,
    CartItem,
    Order,
    OrderConfirmation,
    OrderEvent,
    OrderItem,
)
from app.models.user import UserProfile
from app.policies.safety import PolicyEngine, normalize_allergen_list
from app.schemas.commerce import (
    CancelOrderResult,
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    PlaceOrderResult,
    PreviewOrderOut,
    TrackOrderResult,
)
from app.services.cart_service import get_or_create_active_cart, serialize_cart
from app.services.eta import estimate_travel_minutes

ACTIVE_STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE_STAGES = {"PLACED", "ACCEPTED", "PREPARING"}
VALID_TRANSITIONS = {
    "PLACED": {"ACCEPTED", "CANCELLED"},
    "ACCEPTED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"OUT_FOR_DELIVERY", "CANCELLED"},
    "OUT_FOR_DELIVERY": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


def _serialize_order(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        status=order.status,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        platform_fee=order.platform_fee,
        taxes=order.taxes,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        cancelled_reason=order.cancelled_reason,
        placed_at=order.placed_at,
        updated_at=order.updated_at,
        items=[
            OrderItemOut(
                dish_id=it.dish_id,
                dish_name=it.dish_name,
                veg_type=it.veg_type,
                jain_friendly=it.jain_friendly,
                allergens=it.allergens,
                unit_price=it.unit_price,
                quantity=it.quantity,
                line_total=it.line_total,
            )
            for it in order.items
        ],
        events=[
            OrderEventOut(status=ev.status, note=ev.note, created_at=ev.created_at)
            for ev in order.events
        ],
    )


def transition_order_status(db: Session, order: Order, new_status: str, note: str = "") -> bool:
    """Enforce valid lifecycle transitions strictly."""
    if new_status not in VALID_TRANSITIONS.get(order.status, set()):
        return False
    now = utcnow()
    order.status = new_status
    order.updated_at = now
    db.add(OrderEvent(order_id=order.id, status=new_status, note=note, created_at=now))
    return True


def advance_order_if_due(db: Session, order: Order) -> bool:
    """
    Deterministic time-based catch-up advancement so orders progress cleanly both in the
    background simulator loop and even in single-request / serverless environments.
    Never transitions CANCELLED or DELIVERED orders.
    """
    if order.status in ("CANCELLED", "DELIVERED"):
        return False

    settings = get_settings()
    stage_sec = max(1, settings.order_stage_seconds)
    elapsed = (utcnow() - order.placed_at).total_seconds()
    target_idx = min(len(ACTIVE_STAGES) - 1, int(elapsed // stage_sec))
    current_idx = ACTIVE_STAGES.index(order.status)

    changed = False
    while current_idx < target_idx:
        next_stage = ACTIVE_STAGES[current_idx + 1]
        note_map = {
            "ACCEPTED": "Restaurant accepted your order",
            "PREPARING": "Kitchen started preparing your dishes",
            "OUT_FOR_DELIVERY": "Delivery partner picked up your order",
            "DELIVERED": "Order delivered safely",
        }
        if transition_order_status(db, order, next_stage, note_map.get(next_stage, "")):
            changed = True
            current_idx += 1
        else:
            break
    if changed:
        db.commit()
        db.refresh(order)
    return changed


def preview_order(db: Session, user_id: str, profile: UserProfile) -> PreviewOrderOut:
    cart = get_or_create_active_cart(db, user_id)
    cart_out = serialize_cart(db, cart, profile)

    if not cart.items or not cart.restaurant_id:
        return PreviewOrderOut(
            success=False,
            error_code="EMPTY_CART",
            message="Your cart is empty. Add at least one dish before previewing an order.",
            cart=cart_out,
        )

    rest = db.get(Restaurant, cart.restaurant_id)
    if rest is None:
        return PreviewOrderOut(
            success=False,
            error_code="RESTAURANT_NOT_FOUND",
            message="Restaurant for your cart could not be found.",
            cart=cart_out,
        )

    open_dec = PolicyEngine.check_restaurant_open(rest)
    if not open_dec.allowed:
        return PreviewOrderOut(
            success=False,
            error_code=open_dec.error_code,
            message=open_dec.reason,
            cart=cart_out,
        )

    subtotal = 0
    max_prep = 0
    for ci in cart.items:
        dish = ci.dish or db.get(Dish, ci.dish_id)
        if dish is None or dish.restaurant_id != rest.id:
            return PreviewOrderOut(
                success=False,
                error_code="INVALID_CART_ITEM",
                message=f"Dish {ci.dish_id} is no longer valid for {rest.name}.",
                cart=cart_out,
            )
        dec = PolicyEngine.validate_dish_for_profile(profile, dish, restaurant=rest, check_open=True)
        if not dec.allowed:
            return PreviewOrderOut(
                success=False,
                error_code=dec.error_code,
                message=dec.reason,
                cart=cart_out,
            )
        subtotal += dish.price * ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)

    total_amount = subtotal
    budget_dec = PolicyEngine.check_budget(total_amount, profile)
    if not budget_dec.allowed:
        return PreviewOrderOut(
            success=False,
            error_code=budget_dec.error_code,
            message=budget_dec.reason,
            cart=cart_out,
        )

    _, travel_min = estimate_travel_minutes(profile.lat, profile.lng, rest.lat, rest.lng)
    eta_minutes = max_prep + travel_min
    requires_hv = PolicyEngine.requires_high_value_confirmation(total_amount)

    settings = get_settings()
    now = utcnow()
    expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)
    conf_id = f"conf_{secrets.token_urlsafe(24)}"

    warnings = []
    if requires_hv:
        warnings.append(
            f"HIGH_VALUE_ORDER: Total ₹{total_amount} exceeds ₹{settings.high_value_threshold_inr}. "
            "Explicit secondary approval (high_value_confirmed=true after asking the user again) is required."
        )

    conf = OrderConfirmation(
        id=conf_id,
        user_id=user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=rest.id,
        subtotal=subtotal,
        delivery_fee=0,
        platform_fee=0,
        taxes=0,
        total_amount=total_amount,
        eta_minutes=eta_minutes,
        requires_high_value_confirmation=requires_hv,
        high_value_confirmed=False,
        snapshot=cart_out.model_dump(mode="json"),
        expires_at=expires_at,
        created_at=now,
    )
    db.add(conf)
    db.commit()

    return PreviewOrderOut(
        success=True,
        message=(
            f"Order preview ready for {rest.name}. Total ₹{total_amount}, ETA ~{eta_minutes} mins. "
            f"Confirm with confirmation_id '{conf_id}' before expiry."
        ),
        confirmation_id=conf_id,
        cart_version=cart.version,
        expires_at=expires_at,
        requires_high_value_confirmation=requires_hv,
        warnings=warnings,
        cart=cart_out,
    )


def place_order(
    db: Session,
    user_id: str,
    profile: UserProfile,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> PlaceOrderResult:
    cid = (confirmation_id or "").strip()
    if not cid:
        return PlaceOrderResult(
            success=False,
            error_code="CONFIRMATION_REQUIRED",
            message="A valid confirmation_id from preview_order is required to place an order.",
        )

    conf = db.get(OrderConfirmation, cid)
    if conf is None:
        return PlaceOrderResult(
            success=False,
            error_code="CONFIRMATION_NOT_FOUND",
            message="Invalid confirmation_id. Call preview_order first.",
        )
    if conf.user_id != user_id:
        return PlaceOrderResult(
            success=False,
            error_code="FORBIDDEN_CONFIRMATION",
            message="You are not authorized to use this confirmation_id.",
        )
    if conf.used_at is not None:
        return PlaceOrderResult(
            success=False,
            error_code="CONFIRMATION_REPLAYED",
            message="This confirmation_id has already been used. Request a fresh preview_order.",
        )
    if conf.invalidated_at is not None:
        return PlaceOrderResult(
            success=False,
            error_code="CONFIRMATION_INVALIDATED",
            message="Your cart was modified after previewing. Call preview_order again.",
        )

    now = utcnow()
    if conf.expires_at <= now:
        return PlaceOrderResult(
            success=False,
            error_code="CONFIRMATION_EXPIRED",
            message="Confirmation expired. Call preview_order again to generate a fresh confirmation.",
        )

    cart = (
        db.query(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .filter(Cart.id == conf.cart_id, Cart.user_id == user_id)
        .first()
    )
    if cart is None or cart.status != "ACTIVE" or not cart.items:
        return PlaceOrderResult(
            success=False,
            error_code="CART_INACTIVE_OR_EMPTY",
            message="Cart is no longer active or is empty.",
        )
    if cart.version != conf.cart_version:
        return PlaceOrderResult(
            success=False,
            error_code="CART_MODIFIED",
            message="Cart changed since preview_order was generated. Please generate a new preview_order.",
        )

    rest = db.get(Restaurant, conf.restaurant_id)
    if rest is None:
        return PlaceOrderResult(
            success=False,
            error_code="RESTAURANT_NOT_FOUND",
            message="Restaurant not found.",
        )

    # Re-validate restaurant open state, dishes, safety policies, and recalculate server total
    open_dec = PolicyEngine.check_restaurant_open(rest)
    if not open_dec.allowed:
        return PlaceOrderResult(success=False, error_code=open_dec.error_code, message=open_dec.reason)

    subtotal = 0
    max_prep = 0
    order_items_data = []
    for ci in cart.items:
        dish = ci.dish or db.get(Dish, ci.dish_id)
        if dish is None or dish.restaurant_id != rest.id:
            return PlaceOrderResult(
                success=False,
                error_code="INVALID_CART_ITEM",
                message=f"Dish {ci.dish_id} is invalid for {rest.name}.",
            )
        dec = PolicyEngine.validate_dish_for_profile(profile, dish, restaurant=rest, check_open=True)
        if not dec.allowed:
            return PlaceOrderResult(success=False, error_code=dec.error_code, message=dec.reason)
        line_total = dish.price * ci.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        order_items_data.append(
            dict(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=normalize_allergen_list(dish.allergens) if dish.allergens is not None else None,
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
            )
        )

    total_amount = subtotal
    budget_dec = PolicyEngine.check_budget(total_amount, profile)
    if not budget_dec.allowed:
        return PlaceOrderResult(success=False, error_code=budget_dec.error_code, message=budget_dec.reason)

    if PolicyEngine.requires_high_value_confirmation(total_amount) and not high_value_confirmed:
        return PlaceOrderResult(
            success=False,
            error_code="HIGH_VALUE_CONFIRMATION_REQUIRED",
            message=(
                f"Order total ₹{total_amount} exceeds ₹{get_settings().high_value_threshold_inr}. "
                "Please explicitly ask the user to confirm this high-value order again before placing."
            ),
        )

    # Atomic single-use confirmation consumption inside transaction
    res = db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.id == cid,
            OrderConfirmation.user_id == user_id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
            OrderConfirmation.cart_version == cart.version,
            OrderConfirmation.expires_at > now,
        )
        .values(used_at=now, high_value_confirmed=high_value_confirmed)
    )
    if res.rowcount != 1:
        db.rollback()
        return PlaceOrderResult(
            success=False,
            error_code="CONFIRMATION_CONFLICT",
            message="Confirmation could not be consumed (expired, modified, or already used).",
        )

    _, travel_min = estimate_travel_minutes(profile.lat, profile.lng, rest.lat, rest.lng)
    eta_minutes = max_prep + travel_min

    order = Order(
        user_id=user_id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        confirmation_id=cid,
        status="PLACED",
        delivery_address=profile.address,
        delivery_city=profile.city,
        subtotal=subtotal,
        delivery_fee=0,
        platform_fee=0,
        taxes=0,
        total_amount=total_amount,
        eta_minutes=eta_minutes,
        placed_at=now,
        updated_at=now,
        created_at=now,
    )
    db.add(order)
    db.flush()

    for oi in order_items_data:
        db.add(OrderItem(order_id=order.id, **oi))
    db.add(OrderEvent(order_id=order.id, status="PLACED", note="Order placed via verified confirmation", created_at=now))

    cart.status = "ORDERED"
    cart.updated_at = now
    db.commit()

    saved = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.id == order.id)
        .first()
    )
    return PlaceOrderResult(
        success=True,
        message=f"Order {order.id} placed at {rest.name} for ₹{total_amount}. ETA ~{eta_minutes} mins.",
        order=_serialize_order(saved),
    )


def track_order(db: Session, user_id: str, order_id: str) -> TrackOrderResult:
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.id == order_id.strip(), Order.user_id == user_id)
        .first()
    )
    if order is None:
        return TrackOrderResult(
            success=False,
            error_code="ORDER_NOT_FOUND",
            message="Order not found for your account.",
        )
    advance_order_if_due(db, order)
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.id == order.id)
        .first()
    )
    return TrackOrderResult(
        success=True,
        message=f"Order {order.id} is currently {order.status}.",
        order=_serialize_order(order),
        last_updated=order.updated_at,
    )


def cancel_order(db: Session, user_id: str, order_id: str, reason: str = "Cancelled by user") -> CancelOrderResult:
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.id == order_id.strip(), Order.user_id == user_id)
        .first()
    )
    if order is None:
        return CancelOrderResult(
            success=False,
            error_code="ORDER_NOT_FOUND",
            message="Order not found for your account.",
        )
    advance_order_if_due(db, order)
    if order.status == "CANCELLED":
        return CancelOrderResult(
            success=False,
            error_code="ALREADY_CANCELLED",
            message="Order is already cancelled.",
            order=_serialize_order(order),
        )
    if order.status not in CANCELLABLE_STAGES:
        return CancelOrderResult(
            success=False,
            error_code="CANNOT_CANCEL_STAGE",
            message=f"Order cannot be cancelled once it is {order.status}.",
            order=_serialize_order(order),
        )

    order.cancelled_reason = reason or "Cancelled by user"
    transition_order_status(db, order, "CANCELLED", order.cancelled_reason)
    db.commit()
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.id == order.id)
        .first()
    )
    return CancelOrderResult(
        success=True,
        message=f"Order {order.id} has been cancelled.",
        order=_serialize_order(order),
    )


def list_user_orders(db: Session, user_id: str) -> List[OrderOut]:
    orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
        .all()
    )
    for o in orders:
        advance_order_if_due(db, o)
    orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.events))
        .filter(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return [_serialize_order(o) for o in orders]
