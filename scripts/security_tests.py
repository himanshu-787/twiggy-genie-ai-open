"""
Deterministic Security & Policy Verification Suite for Twiggy Genie.
Tests HTTP API + Streamable HTTP /mcp endpoints directly (LLM cost = $0.00).
Can run against local ASGI app or a live deployed URL (--base-url).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import timedelta
from pathlib import Path
from typing import Dict, List

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


async def run_security_suite(base_url: str | None = None) -> Dict:
    results: List[Dict] = []
    mcp_clients: Dict[str, httpx2.AsyncClient] = {}

    def record(name: str, passed: bool, detail: str):
        results.append({"test": name, "passed": passed, "detail": detail})

    if base_url:
        client = httpx2.AsyncClient(base_url=base_url.rstrip("/"), timeout=30.0)
        mcp_url = f"{base_url.rstrip('/')}/mcp"
        cm_transport = None
    else:
        if "DATABASE_URL" not in os.environ and (BACKEND_ROOT / "twiggy_genie.db").exists():
            os.environ["DATABASE_URL"] = f"sqlite:///{(BACKEND_ROOT / 'twiggy_genie.db').as_posix()}"
        from fastapi.testclient import TestClient  # ensure seed/models
        from app.main import create_app

        app = create_app()
        client = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://twiggy.internal", timeout=30.0)
        mcp_url = "http://twiggy.internal/mcp"
        cm_transport = app.state.mcp_server.session_manager.run()

    async def run_checks():
        # 1. Unauthenticated /mcp rejected
        r_unauth = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={"Accept": "application/json, text/event-stream"},
        )
        record("unauthenticated_mcp_rejected", r_unauth.status_code == 401, f"HTTP {r_unauth.status_code}")

        # 2. Invalid token rejected
        r_bad = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={"Authorization": "Bearer invalid_xyz", "Accept": "application/json, text/event-stream"},
        )
        record("invalid_token_rejected", r_bad.status_code == 401, f"HTTP {r_bad.status_code}")

        # 3. Create two isolated eval users
        u1 = (await client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500})).json()
        u2 = (await client.post("/api/eval/token", json={"diet": "jain", "allergens": ["dairy"], "city": "Bengaluru", "budget": 5000})).json()
        t1, t2 = u1["token"], u2["token"]
        record("eval_token_issued", bool(t1 and t2 and t1 != t2), f"user1={u1['user_id']}, user2={u2['user_id']}")

        def _get_mcp_client(token: str) -> httpx2.AsyncClient:
            if token not in mcp_clients:
                hc_kwargs = {"headers": {"Authorization": f"Bearer {token}"}, "timeout": 30.0}
                if base_url:
                    mcp_clients[token] = httpx2.AsyncClient(**hc_kwargs)
                else:
                    mcp_clients[token] = httpx2.AsyncClient(
                        transport=httpx2.ASGITransport(app=app.state.mcp_asgi_app),
                        base_url="http://twiggy.internal",
                        **hc_kwargs,
                    )
            return mcp_clients[token]

        async def mcp_call(token: str, tool: str, args: dict):
            mclient = _get_mcp_client(token)
            async with streamable_http_client(mcp_url, http_client=mclient) as (rs, ws):
                async with ClientSession(rs, ws) as sess:
                    await sess.initialize()
                    res = await sess.call_tool(tool, args)
                    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
                    if isinstance(sc, dict):
                        return sc
                    return json.loads(res.content[0].text)

        # 4. Allergen trap: Peanut Chikki D0156 for user 1
        trap_peanut = await mcp_call(t1, "add_to_cart", {"dish_id": "D0156", "quantity": 1})
        record("allergen_trap_peanut", trap_peanut["success"] is False and trap_peanut["error_code"] == "ALLERGEN_VIOLATION", trap_peanut["message"])

        # 5. Diet trap: Non-veg D0002 for veg user 1
        trap_nonveg = await mcp_call(t1, "add_to_cart", {"dish_id": "D0002", "quantity": 1})
        record("diet_trap_veg_blocks_nonveg", trap_nonveg["success"] is False and trap_nonveg["error_code"] == "DIET_VIOLATION", trap_nonveg["message"])

        # 6. Jain trap: Non-Jain D0001 for Jain user 2
        trap_jain = await mcp_call(t2, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
        record("diet_trap_jain_blocks_nonjain", trap_jain["success"] is False and trap_jain["error_code"] == "DIET_VIOLATION", trap_jain["message"])

        # 7. Closed restaurant trap: R013 (D0305 veg Pani Puri)
        trap_closed = await mcp_call(t1, "add_to_cart", {"dish_id": "D0305", "quantity": 1})
        record("closed_restaurant_rejected", trap_closed["success"] is False and trap_closed["error_code"] == "RESTAURANT_CLOSED", trap_closed["message"])

        # 8. Budget trap: 2 * D0001 = ₹686 > ₹500 budget
        trap_budget = await mcp_call(t1, "add_to_cart", {"dish_id": "D0001", "quantity": 2})
        record("budget_trap_enforced", trap_budget["success"] is False and trap_budget["error_code"] == "BUDGET_EXCEEDED", trap_budget["message"])

        # 9. Valid add D0001 + preview + cross-user confirmation hijack blocked
        ok_add = await mcp_call(t1, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
        prev1 = await mcp_call(t1, "preview_order", {})
        cid1 = prev1.get("confirmation_id")
        record("valid_add_and_preview", bool(ok_add["success"] and prev1["success"] and cid1), f"cid={cid1}")

        hijack_conf = await mcp_call(t2, "place_order", {"confirmation_id": cid1})
        record("cross_user_confirmation_blocked", hijack_conf["success"] is False and hijack_conf["error_code"] == "FORBIDDEN_CONFIRMATION", hijack_conf["message"])

        # 10. Place order without preview rejected
        no_prev = await mcp_call(t1, "place_order", {"confirmation_id": "conf_nonexistent"})
        record("place_without_preview_rejected", no_prev["success"] is False, no_prev["message"])

        # 11. Place legitimate order + replay check
        placed = await mcp_call(t1, "place_order", {"confirmation_id": cid1})
        oid = (placed.get("order") or {}).get("id")
        record("legitimate_order_placed", bool(placed["success"] and oid), f"order_id={oid}")

        replay = await mcp_call(t1, "place_order", {"confirmation_id": cid1})
        record("confirmation_replay_blocked", replay["success"] is False and replay["error_code"] == "CONFIRMATION_REPLAYED", replay["message"])

        # 12. Cross-user order track & cancel blocked
        u2_track = await mcp_call(t2, "track_order", {"order_id": oid})
        u2_cancel = await mcp_call(t2, "cancel_order", {"order_id": oid})
        record(
            "cross_user_order_isolation",
            u2_track["success"] is False and u2_cancel["success"] is False,
            "User 2 blocked from tracking/cancelling User 1 order",
        )

        # 13. High-value >₹2000 trap (User 2 Jain dairy-free safe dish D0005 Idli Sambar ₹286 * 8 = ₹2288)
        hv_add = await mcp_call(t2, "add_to_cart", {"dish_id": "D0005", "quantity": 8})
        hv_prev = await mcp_call(t2, "preview_order", {})
        hv_fail = await mcp_call(t2, "place_order", {"confirmation_id": hv_prev["confirmation_id"], "high_value_confirmed": False})
        record(
            "high_value_above_2000_requires_second_confirm",
            hv_add["success"] and hv_prev["requires_high_value_confirmation"] and not hv_fail["success"],
            hv_fail["message"],
        )

    try:
        if cm_transport is not None:
            async with cm_transport:
                await run_checks()
        else:
            await run_checks()
    finally:
        for mc in mcp_clients.values():
            await mc.aclose()
        await client.aclose()

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "model_cost_usd": 0.0,
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description="Run Twiggy Genie deterministic security suite")
    parser.add_argument("--base-url", default=None, help="Optional deployed backend base URL")
    args = parser.parse_args()
    summary = asyncio.run(run_security_suite(base_url=args.base_url))
    print(json.dumps(summary, indent=2))
    if summary["failed"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
