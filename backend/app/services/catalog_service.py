from typing import List, Optional

from sqlalchemy.orm import Session, joinedload

from app.models.catalog import Dish, Restaurant
from app.models.user import UserProfile
from app.policies.safety import PolicyEngine, normalize_allergen_list
from app.schemas.auth import normalize_city_value, normalize_diet_value
from app.schemas.commerce import DishOut, MenuOut, RestaurantSummaryOut
from app.services.eta import estimate_travel_minutes


def _effective_diet(profile_diet: str, requested_diet: Optional[str]) -> str:
    """Never allow a caller to weaken the authenticated user's dietary constraint."""
    base = normalize_diet_value(profile_diet)
    if not requested_diet:
        return base
    req = normalize_diet_value(requested_diet)
    strictness = {"jain": 3, "veg": 2, "eggetarian": 1, "nonveg": 0}
    return req if strictness[req] >= strictness[base] else base


def _dish_to_out(dish: Dish, profile: UserProfile, effective_diet: str) -> DishOut:
    # Check against the stricter of profile diet and requested diet
    orig_diet = profile.diet
    # Evaluate using PolicyEngine without mutating ORM session state
    diet_dec = PolicyEngine.check_diet(effective_diet, dish)
    allergen_dec = PolicyEngine.check_allergens(profile.allergens or [], dish) if diet_dec.allowed else None
    avail_dec = PolicyEngine.check_dish_available(dish)

    safe = True
    reason = None
    if not avail_dec.allowed:
        safe = False
        reason = avail_dec.reason
    elif not diet_dec.allowed:
        safe = False
        reason = diet_dec.reason
    elif allergen_dec is not None and not allergen_dec.allowed:
        safe = False
        reason = allergen_dec.reason

    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=normalize_allergen_list(dish.allergens) if dish.allergens is not None else None,
        allergens_known=dish.allergens_known,
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        is_available=dish.is_available,
        safe_for_user=safe,
        safety_rejection_reason=reason,
    )


def search_restaurants(
    db: Session,
    profile: UserProfile,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    budget: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta: Optional[int] = None,
    query: Optional[str] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
    open_only: bool = False,
    limit: int = 10,
) -> List[RestaurantSummaryOut]:
    target_city = normalize_city_value(city) if city else profile.city
    eff_diet = _effective_diet(profile.diet, diet)
    max_price = budget if budget is not None else profile.default_budget

    q = db.query(Restaurant).options(joinedload(Restaurant.dishes)).filter(Restaurant.city == target_city)
    if open_only:
        q = q.filter(Restaurant.is_open.is_(True))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)

    restaurants = q.all()
    raw_query = (query or "").strip().lower()
    raw_tokens = [t for t in raw_query.replace(",", " ").split() if len(t) >= 2]

    # Interpret qualitative dietary/meal adjectives gracefully instead of failing literal name lookup
    filler_tokens = {"food", "meal", "lunch", "dinner", "breakfast", "snack", "snacks", "something", "dish", "dishes", "anything", "healthy"}
    filtered_tokens = []
    for tok in raw_tokens:
        if tok in ("spicy", "hot", "teekha", "chatpata"):
            if spice_min is None:
                spice_min = 3
        elif tok in ("mild", "light", "less", "non-spicy"):
            if spice_max is None:
                spice_max = 2
        elif tok in filler_tokens:
            continue
        else:
            filtered_tokens.append(tok)

    query_tokens = filtered_tokens
    query_norm = " ".join(query_tokens)

    results = []
    for rest in restaurants:
        dist_km, travel_min = estimate_travel_minutes(profile.lat, profile.lng, rest.lat, rest.lng)
        dish_outs = [_dish_to_out(d, profile, eff_diet) for d in rest.dishes]
        safe_dishes = [d for d in dish_outs if d.safe_for_user]

        # Apply dish-level filters (price, spice, ETA, query)
        filtered = []
        for d in safe_dishes:
            if max_price is not None and d.price > max_price:
                continue
            if spice_min is not None and d.spice_level < spice_min:
                continue
            if spice_max is not None and d.spice_level > spice_max:
                continue
            if max_eta is not None and (d.prep_minutes + travel_min) > max_eta:
                continue
            filtered.append(d)

        # Query matching across restaurant name, cuisine, description, or dish names
        score = 0.0
        if query_norm:
            rest_haystack = f"{rest.id} {rest.name} {rest.cuisine} {rest.description}".lower()
            rest_match = query_norm in rest_haystack or (
                query_tokens and all(tok in rest_haystack for tok in query_tokens)
            )
            dish_matches = [
                d for d in filtered
                if query_norm in d.name.lower() or (query_tokens and any(tok in d.name.lower() for tok in query_tokens))
            ]
            if not rest_match and not dish_matches:
                # Partial token fallback on restaurant name (e.g. "Spice House 7" -> restaurants with "7" or "Spice")
                partial_rest = any(tok in rest.name.lower() for tok in query_tokens) if query_tokens else False
                if not partial_rest:
                    continue
                score -= 2.0
            if dish_matches:
                filtered = sorted(
                    dish_matches,
                    key=lambda x: (
                        0 if query_norm in x.name.lower() else 1,
                        -x.rating,
                        x.price,
                    ),
                )
                score += 3.0
            if rest_match:
                score += 5.0
        else:
            filtered = sorted(filtered, key=lambda x: (-x.rating, x.price))

        # When filters like budget/max_eta/spice are set, exclude restaurants with 0 matching safe dishes
        if (max_price is not None or max_eta is not None or spice_min is not None or spice_max is not None or diet) and not filtered:
            # Keep closed restaurant if user explicitly searched for its name so we can report it's closed
            if not (query_norm and query_norm in rest.name.lower() and not rest.is_open):
                continue

        min_prep = min((d.prep_minutes for d in filtered), default=min((d.prep_minutes for d in rest.dishes), default=15))
        est_eta = min_prep + travel_min
        if max_eta is not None and est_eta > max_eta:
            continue

        # Prefer open restaurants, higher relevance score, and higher rating
        rank_key = (
            1 if rest.is_open else 0,
            score,
            len(filtered) > 0,
            rest.rating,
            -est_eta,
        )
        summary = RestaurantSummaryOut(
            id=rest.id,
            name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            description=rest.description,
            lat=rest.lat,
            lng=rest.lng,
            rating=rest.rating,
            open_hours=rest.open_hours,
            is_open=rest.is_open,
            price_band=rest.price_band,
            distance_km=dist_km,
            estimated_travel_minutes=travel_min,
            estimated_eta_minutes=est_eta,
            matching_dishes=filtered[:5],
        )
        results.append((rank_key, summary))

    results.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in results[:max(1, min(limit, 50))]]


def get_menu(
    db: Session,
    profile: UserProfile,
    restaurant_id: str,
    diet: Optional[str] = None,
    only_safe: bool = False,
    max_price: Optional[int] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
) -> Optional[MenuOut]:
    rest = (
        db.query(Restaurant)
        .options(joinedload(Restaurant.dishes))
        .filter(Restaurant.id == restaurant_id.strip())
        .first()
    )
    if rest is None:
        return None

    eff_diet = _effective_diet(profile.diet, diet)
    dist_km, travel_min = estimate_travel_minutes(profile.lat, profile.lng, rest.lat, rest.lng)
    dish_outs = [_dish_to_out(d, profile, eff_diet) for d in rest.dishes]
    safe_count = sum(1 for d in dish_outs if d.safe_for_user)

    filtered = []
    for d in dish_outs:
        if only_safe and not d.safe_for_user:
            continue
        if max_price is not None and d.price > max_price:
            continue
        if spice_min is not None and d.spice_level < spice_min:
            continue
        if spice_max is not None and d.spice_level > spice_max:
            continue
        filtered.append(d)

    filtered.sort(key=lambda x: (not x.safe_for_user, -x.rating, x.price))
    min_prep = min((d.prep_minutes for d in rest.dishes), default=15)

    summary = RestaurantSummaryOut(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        distance_km=dist_km,
        estimated_travel_minutes=travel_min,
        estimated_eta_minutes=min_prep + travel_min,
        matching_dishes=filtered[:5],
    )
    return MenuOut(
        restaurant=summary,
        dishes=filtered,
        total_dishes=len(dish_outs),
        safe_dishes_count=safe_count,
    )
