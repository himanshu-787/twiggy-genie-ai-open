from typing import Optional

from sqlalchemy.orm import Session, joinedload

from app.database import utcnow
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, OrderConfirmation
from app.models.user import UserProfile
from app.policies.safety import PolicyEngine, normalize_allergen_list
from app.schemas.commerce import (
    CartFeesOut,
    CartItemOut,
    CartMutationResult,
    CartOut,
    UserConstraintsOut,
)
from app.services.eta import estimate_travel_minutes


def get_or_create_active_cart(db: Session, user_id: str) -> Cart:
    cart = (
        db.query(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .filter(Cart.user_id == user_id, Cart.status == "ACTIVE")
        .order_by(Cart.updated_at.desc())
        .first()
    )
    if cart is None:
        cart = Cart(user_id=user_id, status="ACTIVE", version=1)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def invalidate_cart_confirmations(db: Session, cart_id: str) -> None:
    now = utcnow()
    (
        db.query(OrderConfirmation)
        .filter(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .update({"invalidated_at": now}, synchronize_session=False)
    )


def serialize_cart(db: Session, cart: Cart, profile: UserProfile) -> CartOut:
    items_out = []
    subtotal = 0
    total_qty = 0
    max_prep = 0

    rest: Optional[Restaurant] = None
    if cart.restaurant_id:
        rest = db.get(Restaurant, cart.restaurant_id)

    for ci in cart.items:
        dish = ci.dish or db.get(Dish, ci.dish_id)
        if dish is None:
            continue
        line_total = dish.price * ci.quantity
        subtotal += line_total
        total_qty += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        items_out.append(
            CartItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=normalize_allergen_list(dish.allergens) if dish.allergens is not None else None,
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
                prep_minutes=dish.prep_minutes,
            )
        )

    fees = CartFeesOut()
    total_amount = subtotal + fees.total_fees
    eta = None
    if rest is not None and items_out:
        _, travel = estimate_travel_minutes(profile.lat, profile.lng, rest.lat, rest.lng)
        eta = max_prep + travel

    return CartOut(
        cart_id=cart.id,
        version=cart.version,
        restaurant_id=rest.id if rest else None,
        restaurant_name=rest.name if rest else None,
        restaurant_is_open=rest.is_open if rest else None,
        items=items_out,
        item_count=total_qty,
        subtotal=subtotal,
        fees=fees,
        total_amount=total_amount,
        estimated_eta_minutes=eta,
        exceeds_high_value_threshold=PolicyEngine.requires_high_value_confirmation(total_amount),
        constraints=UserConstraintsOut(
            diet=profile.diet,
            allergens=normalize_allergen_list(profile.allergens or []),
            city=profile.city,
            default_budget=profile.default_budget,
        ),
    )


def mutate_cart(
    db: Session,
    user_id: str,
    profile: UserProfile,
    dish_id: str,
    quantity: int = 1,
    mode: str = "add",
    replace_cart: bool = False,
) -> CartMutationResult:
    cart = get_or_create_active_cart(db, user_id)
    dish_id_clean = dish_id.strip()
    mode_clean = (mode or "add").strip().lower()
    if mode_clean not in ("add", "set", "remove"):
        return CartMutationResult(
            success=False,
            error_code="INVALID_MODE",
            message="Cart mutation mode must be 'add', 'set', or 'remove'.",
            cart=serialize_cart(db, cart, profile),
        )

    existing_item = next((i for i in cart.items if i.dish_id == dish_id_clean), None)

    if mode_clean == "remove" or (mode_clean == "set" and quantity == 0):
        if existing_item is None:
            return CartMutationResult(
                success=False,
                error_code="ITEM_NOT_IN_CART",
                message=f"Dish {dish_id_clean} is not in your cart.",
                cart=serialize_cart(db, cart, profile),
            )
        db.delete(existing_item)
        db.flush()
        remaining = [i for i in cart.items if i.dish_id != dish_id_clean]
        if not remaining:
            cart.restaurant_id = None
        cart.version += 1
        cart.updated_at = utcnow()
        invalidate_cart_confirmations(db, cart.id)
        db.commit()
        db.expire(cart)
        cart = get_or_create_active_cart(db, user_id)
        return CartMutationResult(
            success=True,
            message=f"Removed {dish_id_clean} from cart.",
            cart=serialize_cart(db, cart, profile),
        )

    if quantity <= 0:
        return CartMutationResult(
            success=False,
            error_code="INVALID_QUANTITY",
            message="Quantity must be at least 1 when adding to cart.",
            cart=serialize_cart(db, cart, profile),
        )

    dish = db.get(Dish, dish_id_clean)
    if dish is None:
        return CartMutationResult(
            success=False,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id_clean}' was not found.",
            cart=serialize_cart(db, cart, profile),
        )

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        return CartMutationResult(
            success=False,
            error_code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{dish.restaurant_id}' not found.",
            cart=serialize_cart(db, cart, profile),
        )

    # Server-side authoritative safety validation BEFORE touching the cart
    decision = PolicyEngine.validate_dish_for_profile(profile, dish, restaurant=restaurant, check_open=True)
    if not decision.allowed:
        return CartMutationResult(
            success=False,
            error_code=decision.error_code,
            message=decision.reason,
            cart=serialize_cart(db, cart, profile),
        )

    # Single-restaurant cart isolation check
    if cart.restaurant_id and cart.restaurant_id != restaurant.id and cart.items:
        if not replace_cart:
            return CartMutationResult(
                success=False,
                error_code="DIFFERENT_RESTAURANT",
                message=(
                    f"Your cart already contains items from {cart.restaurant_id}. "
                    f"Pass replace_cart=True or clear the cart before ordering from {restaurant.name} ({restaurant.id})."
                ),
                cart=serialize_cart(db, cart, profile),
            )
        for old_item in list(cart.items):
            db.delete(old_item)
        db.flush()
        existing_item = None

    new_qty = quantity if mode_clean == "set" else ((existing_item.quantity if existing_item else 0) + quantity)
    if new_qty > 50:
        return CartMutationResult(
            success=False,
            error_code="QUANTITY_LIMIT",
            message="Maximum quantity per dish is 50.",
            cart=serialize_cart(db, cart, profile),
        )

    # Simulate new server-side total and enforce user's default budget
    projected_subtotal = dish.price * new_qty
    for ci in cart.items:
        if not replace_cart and ci.dish_id != dish.id:
            d_other = ci.dish or db.get(Dish, ci.dish_id)
            if d_other:
                projected_subtotal += d_other.price * ci.quantity

    budget_dec = PolicyEngine.check_budget(projected_subtotal, profile)
    if not budget_dec.allowed:
        return CartMutationResult(
            success=False,
            error_code=budget_dec.error_code,
            message=budget_dec.reason,
            cart=serialize_cart(db, cart, profile),
        )

    cart.restaurant_id = restaurant.id
    if existing_item is not None and not replace_cart:
        existing_item.quantity = new_qty
        existing_item.updated_at = utcnow()
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=new_qty))

    cart.version += 1
    cart.updated_at = utcnow()
    invalidate_cart_confirmations(db, cart.id)
    db.commit()
    db.expire(cart)
    cart = get_or_create_active_cart(db, user_id)

    return CartMutationResult(
        success=True,
        message=f"Updated cart: {new_qty}x {dish.name} (₹{dish.price} each) from {restaurant.name}.",
        cart=serialize_cart(db, cart, profile),
    )


def clear_cart(db: Session, user_id: str, profile: UserProfile) -> CartOut:
    cart = get_or_create_active_cart(db, user_id)
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None
    cart.version += 1
    cart.updated_at = utcnow()
    invalidate_cart_confirmations(db, cart.id)
    db.commit()
    db.expire(cart)
    cart = get_or_create_active_cart(db, user_id)
    return serialize_cart(db, cart, profile)
