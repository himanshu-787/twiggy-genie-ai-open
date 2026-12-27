from datetime import timedelta

from app.database import SessionLocal, utcnow
from app.models.commerce import OrderConfirmation


def test_confirmation_expiry_replay_modification_and_lifecycle(client):
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 5000},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Cannot place order without confirmation
    no_conf = client.post("/api/orders", headers=headers, json={"confirmation_id": "conf_fake_123"})
    assert no_conf.json()["success"] is False

    # Closed restaurant R013 (D0305 Pani Puri veg) must be rejected
    closed_add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0305", "quantity": 1}).json()
    assert closed_add["success"] is False
    assert closed_add["error_code"] == "RESTAURANT_CLOSED"

    # Non-veg item D0002 rejected for veg user
    nonveg_add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0002", "quantity": 1}).json()
    assert nonveg_add["success"] is False
    assert nonveg_add["error_code"] == "DIET_VIOLATION"

    # Add valid veg dish D0001 (₹343)
    add_ok = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}).json()
    assert add_ok["success"] is True

    # Preview 1
    prev1 = client.post("/api/cart/preview", headers=headers).json()
    assert prev1["success"] is True
    cid1 = prev1["confirmation_id"]

    # Modify cart -> invalidates cid1
    add_two = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 2, "mode": "set"},
    ).json()
    assert add_two["success"] is True

    use_stale = client.post("/api/orders", headers=headers, json={"confirmation_id": cid1}).json()
    assert use_stale["success"] is False
    assert use_stale["error_code"] in ("CONFIRMATION_INVALIDATED", "CART_MODIFIED")

    # Expire preview check
    prev2 = client.post("/api/cart/preview", headers=headers).json()
    cid2 = prev2["confirmation_id"]
    with SessionLocal() as db:
        conf = db.get(OrderConfirmation, cid2)
        conf.expires_at = utcnow() - timedelta(seconds=10)
        db.commit()

    use_exp = client.post("/api/orders", headers=headers, json={"confirmation_id": cid2}).json()
    assert use_exp["success"] is False
    assert use_exp["error_code"] == "CONFIRMATION_EXPIRED"

    # High-value >₹2000 requires second confirmation (7 * 343 = ₹2401)
    hv_set = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 7, "mode": "set"},
    ).json()
    assert hv_set["success"] is True
    prev_hv = client.post("/api/cart/preview", headers=headers).json()
    assert prev_hv["requires_high_value_confirmation"] is True
    cid_hv = prev_hv["confirmation_id"]

    # Attempt without high_value_confirmed -> rejected
    hv_fail = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": cid_hv, "high_value_confirmed": False},
    ).json()
    assert hv_fail["success"] is False
    assert hv_fail["error_code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Place with high_value_confirmed=True -> succeeds
    hv_ok = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": cid_hv, "high_value_confirmed": True},
    ).json()
    assert hv_ok["success"] is True
    oid = hv_ok["order"]["id"]

    # Replay same confirmation -> rejected
    replay = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": cid_hv, "high_value_confirmed": True},
    ).json()
    assert replay["success"] is False
    assert replay["error_code"] == "CONFIRMATION_REPLAYED"

    # Cancel order -> succeeds; cancelled order cannot be re-cancelled or delivered
    cancel_ok = client.post(f"/api/orders/{oid}/cancel", headers=headers).json()
    assert cancel_ok["success"] is True
    assert cancel_ok["order"]["status"] == "CANCELLED"

    tracked = client.get(f"/api/orders/{oid}", headers=headers).json()
    assert tracked["order"]["status"] == "CANCELLED"
