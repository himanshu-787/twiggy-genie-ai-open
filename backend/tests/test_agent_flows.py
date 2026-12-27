from app.agent.graph import is_explicit_order_confirmation
from app.agent.state import GenieSessionState


def test_agent_confirmation_gate_in_code():
    state = GenieSessionState(
        stage="AWAITING_CONFIRMATION",
        pending_confirmation_id="conf_abc",
        pending_cart_version=2,
        requires_high_value_confirmation=False,
    )
    cart = {"version": 2, "items": [{"dish_id": "D0001", "quantity": 1}]}

    assert is_explicit_order_confirmation("yes", state, cart) is True
    assert is_explicit_order_confirmation("Confirm order", state, cart) is True
    # Ambiguous or modifying answers must NOT trigger place_order
    assert is_explicit_order_confirmation("yes make it two", state, cart) is False
    assert is_explicit_order_confirmation("no cancel it", state, cart) is False
    # Stale cart version must NOT trigger place_order
    assert is_explicit_order_confirmation("yes", state, {"version": 3, "items": cart["items"]}) is False
    # High-value order (>2000) without warning shown yet must NOT allow placement
    hv_state = GenieSessionState(
        stage="AWAITING_CONFIRMATION",
        pending_confirmation_id="conf_hv",
        pending_cart_version=2,
        requires_high_value_confirmation=True,
        high_value_warning_shown=False,
    )
    assert is_explicit_order_confirmation("yes", hv_state, cart) is False
    hv_state.high_value_warning_shown = True
    assert is_explicit_order_confirmation("yes", hv_state, cart) is True


def test_live_genie_multi_turn_clarify_preview_and_confirm(client):
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 1. Ambiguous request asks clarifying question without ordering
    t1 = client.post("/api/chat/sync", headers=headers, json={"message": "something nice"})
    assert t1.status_code == 200
    d1 = t1.json()
    cid = d1["conversation_id"]
    assert d1["cart"]["item_count"] == 0
    assert "?" in d1["reply"]

    # 2. Specific ordering request adds safe item and previews WITHOUT placing order yet
    t2 = client.post(
        "/api/chat/sync",
        headers=headers,
        json={"conversation_id": cid, "message": "order something spicy under 350, no peanuts"},
    )
    assert t2.status_code == 200
    d2 = t2.json()
    assert d2["cart"]["item_count"] >= 1
    assert d2["cart"]["total_amount"] <= 350
    for it in d2["cart"]["items"]:
        assert it["veg_type"] == "veg"
        assert "peanut" not in (it.get("allergens") or [])
    # Ensure no order was placed before user explicitly says yes
    orders_before = client.get("/api/orders", headers=headers).json()
    assert len(orders_before) == 0

    # 3. User explicitly confirms -> order placed!
    t3 = client.post(
        "/api/chat/sync",
        headers=headers,
        json={"conversation_id": cid, "message": "yes"},
    )
    assert t3.status_code == 200
    orders_after = client.get("/api/orders", headers=headers).json()
    assert len(orders_after) == 1
    assert orders_after[0]["total_amount"] <= 350
