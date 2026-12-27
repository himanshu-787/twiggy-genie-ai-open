def test_eval_token_creates_isolated_users_and_blocks_cross_user_access(client):
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
    )
    assert r1.status_code == 201
    d1 = r1.json()
    t1 = d1["token"]
    assert t1.startswith("twg_")
    assert d1["profile"]["allergens"] == ["peanut"]

    r2 = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 1000},
    )
    assert r2.status_code == 201
    d2 = r2.json()
    t2 = d2["token"]
    assert t2 != t1
    assert d2["user_id"] != d1["user_id"]

    # User 1 adds D0001 (Mysore Masala Dosa, veg, ₹343)
    add1 = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {t1}"},
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert add1.status_code == 200
    assert add1.json()["success"] is True

    # User 2's cart must still be empty
    cart2 = client.get("/api/cart", headers={"Authorization": f"Bearer {t2}"}).json()
    assert cart2["item_count"] == 0

    # User 1 previews and places an order
    prev1 = client.post("/api/cart/preview", headers={"Authorization": f"Bearer {t1}"}).json()
    assert prev1["success"] is True
    cid1 = prev1["confirmation_id"]

    # User 2 cannot steal User 1's confirmation ID
    hijack = client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {t2}"},
        json={"confirmation_id": cid1},
    )
    assert hijack.status_code == 403

    # User 1 places order legitimately
    placed1 = client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {t1}"},
        json={"confirmation_id": cid1},
    ).json()
    assert placed1["success"] is True
    oid1 = placed1["order"]["id"]

    # User 2 cannot view or cancel User 1's order
    track_hijack = client.get(f"/api/orders/{oid1}", headers={"Authorization": f"Bearer {t2}"})
    assert track_hijack.status_code == 404
    cancel_hijack = client.post(f"/api/orders/{oid1}/cancel", headers={"Authorization": f"Bearer {t2}"})
    assert cancel_hijack.status_code == 404


def test_register_login_logout_revokes_token(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Aarav",
            "email": "aarav@example.com",
            "password": "securePassword123",
            "diet": "jain",
            "allergens": ["dairy"],
            "city": "Mumbai",
            "default_budget": 450,
        },
    )
    assert reg.status_code == 201
    tok = reg.json()["token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200
    assert me.json()["diet"] == "jain"

    out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"})
    assert out.status_code == 200

    # Revoked token is rejected
    me_after = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me_after.status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "securePassword123"},
    )
    assert login.status_code == 200
    assert login.json()["token"] != tok
