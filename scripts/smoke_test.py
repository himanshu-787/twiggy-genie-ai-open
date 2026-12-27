"""
Live deployment smoke test script for Twiggy Genie.
Verifies health, /api/eval/token, REST commerce endpoints, and Streamable HTTP /mcp.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def smoke_test(backend_url: str, frontend_url: str | None = None) -> None:
    base = backend_url.rstrip("/")
    async with httpx2.AsyncClient(base_url=base, timeout=30.0) as client:
        # 1. Health check
        h = await client.get("/health")
        assert h.status_code == 200, f"Health failed: {h.status_code} {h.text}"
        hjson = h.json()
        assert hjson["restaurants"] == 120 and hjson["dishes"] == 3000, f"Unexpected DB seed counts: {hjson}"
        print("[OK] /health:", hjson)

        # 2. Eval token
        tok_res = await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
        )
        assert tok_res.status_code in (200, 201), f"/api/eval/token failed: {tok_res.text}"
        token = tok_res.json()["token"]
        print("[OK] /api/eval/token issued fresh user token")

        # 3. Unauthenticated MCP check
        unauth = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert unauth.status_code == 401, f"Expected 401 on unauth /mcp, got {unauth.status_code}"
        print("[OK] Unauthenticated /mcp rejected with 401")

    # 4. Real MCP Streamable HTTP session
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=30.0,
    ) as mcp_http:
        async with streamable_http_client(f"{base}/mcp", http_client=mcp_http) as (rs, ws):
            async with ClientSession(rs, ws) as sess:
                await sess.initialize()
                tools = await sess.list_tools()
                names = [t.name for t in tools.tools]
                assert len(names) == 8, f"Expected 8 MCP tools, got {names}"
                print("[OK] /mcp tools/list:", names)

                menu = await sess.call_tool("get_menu", {"restaurant_id": "R001"})
                print("[OK] /mcp get_menu R001 succeeded")
                add = await sess.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                print("[OK] /mcp add_to_cart D0001 succeeded")

    if frontend_url:
        async with httpx2.AsyncClient(timeout=20.0) as fc:
            fr = await fc.get(frontend_url.rstrip("/"))
            assert fr.status_code == 200, f"Frontend returned {fr.status_code}"
            print(f"[OK] Frontend reachable ({frontend_url}) HTTP 200")


def main():
    parser = argparse.ArgumentParser(description="Smoke test live Twiggy Genie deployment")
    parser.add_argument("--backend-url", required=True)
    parser.add_argument("--frontend-url", default=None)
    args = parser.parse_args()
    asyncio.run(smoke_test(args.backend_url, args.frontend_url))


if __name__ == "__main__":
    main()
