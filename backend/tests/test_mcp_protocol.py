import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.mcp.client_bridge import MCPClientBridge
from app.mcp.server import create_mcp_bundle


@pytest.mark.asyncio
async def test_mcp_rejects_unauthenticated_and_invalid_tokens(client):
    _, asgi = create_mcp_bundle()
    # Unauthenticated POST /mcp must return 401
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=asgi),
        base_url="http://twiggy.internal",
    ) as hc:
        unauth = await hc.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert unauth.status_code == 401

        bad = await hc.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={
                "Authorization": "Bearer twg_invalid_token_xyz",
                "Accept": "application/json, text/event-stream",
            },
        )
        assert bad.status_code == 401


@pytest.mark.asyncio
async def test_mcp_streamable_http_all_8_tools_and_end_to_end_order(client):
    eval_res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
    )
    assert eval_res.status_code == 201
    token = eval_res.json()["token"]

    bridge = MCPClientBridge(bearer_token=token)
    tools = await bridge.list_tools()
    tool_names = [t["name"] for t in tools]
    expected = [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    ]
    assert set(tool_names) == set(expected)
    for t in tools:
        assert t["inputSchema"] is not None
        assert t["outputSchema"] is not None

    # Search restaurants
    search_out = await bridge.call_tool("search_restaurants", {"city": "Bengaluru", "budget": 400})
    assert search_out.structured["count"] > 0

    # Get menu on R001 (official dataset README test case)
    menu_out = await bridge.call_tool("get_menu", {"restaurant_id": "R001"})
    assert menu_out.structured["found"] is True
    assert menu_out.structured["menu"]["total_dishes"] == 25

    # Allergen trap: Peanut Chikki D0156 must fail
    peanut_trap = await bridge.call_tool("add_to_cart", {"dish_id": "D0156", "quantity": 1})
    assert peanut_trap.structured["success"] is False
    assert peanut_trap.structured["error_code"] == "ALLERGEN_VIOLATION"

    # Non-veg trap: D0002 must fail
    nonveg_trap = await bridge.call_tool("add_to_cart", {"dish_id": "D0002", "quantity": 1})
    assert nonveg_trap.structured["success"] is False
    assert nonveg_trap.structured["error_code"] == "DIET_VIOLATION"

    # Valid dish D0001 (₹343 <= ₹500)
    add_ok = await bridge.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
    assert add_ok.structured["success"] is True

    # Preview -> Place -> Track -> Cancel
    prev = await bridge.call_tool("preview_order", {})
    assert prev.structured["success"] is True
    cid = prev.structured["confirmation_id"]
    assert cid.startswith("conf_")

    placed = await bridge.call_tool("place_order", {"confirmation_id": cid})
    assert placed.structured["success"] is True
    oid = placed.structured["order"]["id"]

    tracked = await bridge.call_tool("track_order", {"order_id": oid})
    assert tracked.structured["success"] is True
    assert tracked.structured["order"]["status"] in ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")

    cancelled = await bridge.call_tool("cancel_order", {"order_id": oid, "reason": "Test cancel"})
    assert cancelled.structured["success"] is True
    assert cancelled.structured["order"]["status"] == "CANCELLED"
