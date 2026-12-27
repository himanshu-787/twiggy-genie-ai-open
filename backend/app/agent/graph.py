import asyncio
import json
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, TypedDict

from groq import AsyncGroq
from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.agent.memory import get_past_order_memory
from app.agent.prompts import build_system_prompt, sanitize_tool_payload_for_llm
from app.agent.state import GenieSessionState
from app.config import get_settings
from app.database import utcnow
from app.mcp.client_bridge import MCPClientBridge
from app.models.user import User, UserProfile
from app.schemas.agent import ToolTraceEvent

# Published Groq pricing assumptions (USD per 1M tokens) for transparent cost estimation.
# Only used when live Groq API responses return actual token counts.
MODEL_PRICING_PER_1M = {
    "openai/gpt-oss-120b": {"input": 0.15, "output": 0.75},
    "openai/gpt-oss-20b": {"input": 0.10, "output": 0.50},
    "qwen/qwen3.8-27b": {"input": 0.20, "output": 0.60},
}

AFFIRMATIVE_WORDS = re.compile(
    r"^(?:yes|yeah|yep|yup|ok|okay|sure|confirm|confirmed|go|ahead|proceed|please|now|and|the|my|this|place|order|it|book|haan|ha|kar|do|karo|thik|hai|high|value|karna)$",
    re.IGNORECASE,
)

CORE_AFFIRMATIVE_TOKEN = re.compile(
    r"\b(yes|yeah|yep|yup|ok|okay|sure|confirm|confirmed|go\s+ahead|proceed|place\s+(?:the\s+|my\s+|this\s+)?order|order\s+it|place\s+it|book\s+it|haan|kar\s*do|thik\s*hai)\b",
    re.IGNORECASE,
)

DISQUALIFYING_MODIFIERS = re.compile(
    r"\b(no|not|don'?t|cancel|wait|stop|change|swap|replace|remove|instead|make\s+it|add|less|more|under|above|but)\b",
    re.IGNORECASE,
)

EXPLICIT_BUDGET_CHANGE = re.compile(
    r"\b(?:change|update|set)\s+(?:my\s+)?(?:default\s+)?budget\s+(?:to\s+)?(?:₹|rs\.?|inr)?\s*(\d{2,6})\b",
    re.IGNORECASE,
)


def is_explicit_order_confirmation(user_text: str, session_state: GenieSessionState, cart_summary: Dict[str, Any]) -> bool:
    if not session_state.pending_confirmation_id:
        return False
    if not cart_summary or not cart_summary.get("items"):
        return False
    if session_state.pending_cart_version != cart_summary.get("version"):
        return False
    if session_state.requires_high_value_confirmation and not session_state.high_value_warning_shown:
        return False
    cleaned = (user_text or "").strip()
    if not cleaned or "?" in cleaned:
        return False
    if DISQUALIFYING_MODIFIERS.search(cleaned):
        return False
    if not CORE_AFFIRMATIVE_TOKEN.search(cleaned):
        return False
    tokens = [tok for tok in re.split(r"[\s,!.:;]+", cleaned) if tok]
    if not tokens:
        return False
    return all(bool(AFFIRMATIVE_WORDS.match(tok)) for tok in tokens)


def maybe_extract_explicit_budget_change(user_text: str) -> Optional[int]:
    m = EXPLICIT_BUDGET_CHANGE.search(user_text or "")
    if not m:
        return None
    val = int(m.group(1))
    return val if val >= 50 else None


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    rates = MODEL_PRICING_PER_1M.get(model, {"input": 0.15, "output": 0.75})
    return round((prompt_tokens / 1_000_000) * rates["input"] + (completion_tokens / 1_000_000) * rates["output"], 6)


class GraphState(TypedDict):
    messages: List[Dict[str, Any]]
    allowed_openai_tools: List[Dict[str, Any]]
    tool_traces: List[Dict[str, Any]]
    session_state: Dict[str, Any]
    cart_snapshot: Dict[str, Any]
    can_place_order: bool
    hops: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    model_used: str
    final_reply: str


def _compact_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Strip Pydantic titles/defaults bloat from JSON schema to keep tool definitions token-lean."""
    props = {}
    for k, v in (schema.get("properties") or {}).items():
        if not isinstance(v, dict):
            continue
        p: Dict[str, Any] = {}
        if "type" in v:
            p["type"] = v["type"]
        elif "anyOf" in v:
            types = [item.get("type") for item in v["anyOf"] if isinstance(item, dict) and item.get("type") != "null"]
            p["type"] = types[0] if types else "string"
        if "enum" in v:
            p["enum"] = v["enum"]
        if v.get("description"):
            p["description"] = str(v["description"])[:90]
        props[k] = p
    out: Dict[str, Any] = {"type": "object", "properties": props}
    if schema.get("required"):
        out["required"] = schema["required"]
    return out


def _mcp_tools_to_openai(tools_meta: List[Dict[str, Any]], allow_place_order: bool) -> List[Dict[str, Any]]:
    converted = []
    for t in tools_meta:
        name = t["name"]
        if name == "place_order" and not allow_place_order:
            # IPIGuard-inspired stage gate: place_order is omitted from tool schemas
            # until the human user has explicitly confirmed an active preview_order.
            continue
        params = _compact_schema(t.get("inputSchema") or {"type": "object", "properties": {}})
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": (t.get("description") or "")[:140],
                    "parameters": params,
                },
            }
        )
    return converted


def _summarize_tool_output(tool_name: str, payload: Dict[str, Any]) -> tuple[str, str]:
    if tool_name == "search_restaurants":
        cnt = payload.get("count", 0)
        city = payload.get("city", "")
        return "ok", f"Found {cnt} matching restaurant(s) in {city}"
    if tool_name == "get_menu":
        if not payload.get("found"):
            return "error", str(payload.get("error") or "Restaurant not found")
        menu = payload.get("menu") or {}
        rest_name = (menu.get("restaurant") or {}).get("name", "restaurant")
        return "ok", f"Loaded {menu.get('safe_dishes_count', 0)}/{menu.get('total_dishes', 0)} safe dishes from {rest_name}"
    if tool_name == "add_to_cart":
        ok = payload.get("success", False)
        return ("ok" if ok else "blocked"), str(payload.get("message") or "Cart updated")
    if tool_name == "view_cart":
        cart = payload.get("cart") or {}
        return "ok", f"Cart has {cart.get('item_count', 0)} item(s), total ₹{cart.get('total_amount', 0)}"
    if tool_name == "preview_order":
        ok = payload.get("success", False)
        if not ok:
            return "blocked", str(payload.get("message") or "Preview failed")
        cid = payload.get("confirmation_id", "")
        total = (payload.get("cart") or {}).get("total_amount", 0)
        return "ok", f"Preview ready ({cid[:14]}...) for ₹{total}"
    if tool_name == "place_order":
        ok = payload.get("success", False)
        if not ok:
            return "blocked", str(payload.get("message") or "Order placement rejected")
        order = payload.get("order") or {}
        return "ok", f"Order {order.get('id', '')} placed (₹{order.get('total_amount', 0)})"
    if tool_name == "track_order":
        ok = payload.get("success", False)
        order = payload.get("order") or {}
        return ("ok" if ok else "error"), (
            f"Order status: {order.get('status')}" if ok else str(payload.get("message") or "Not found")
        )
    if tool_name == "cancel_order":
        ok = payload.get("success", False)
        return ("ok" if ok else "blocked"), str(payload.get("message") or "Cancel attempted")
    return "ok", "Completed"


async def run_genie_turn(
    db: Session,
    user: User,
    profile: UserProfile,
    bearer_token: str,
    user_message: str,
    history: List[Dict[str, str]],
    raw_session_state: Optional[Dict[str, Any]],
    on_event: Optional[Callable[[str, Dict[str, Any]], Awaitable[None]]] = None,
    target_mcp_server=None,
    target_mcp_asgi=None,
) -> Dict[str, Any]:
    """
    Execute a single conversational turn through a LangGraph state machine using
    Groq LLM + genuine MCP Streamable HTTP tool calls.
    """
    started_at = time.perf_counter()
    settings = get_settings()
    bridge = MCPClientBridge(
        bearer_token=bearer_token,
        target_server=target_mcp_server,
        target_asgi=target_mcp_asgi,
    )
    session_state = GenieSessionState.from_dict(raw_session_state)

    async def emit(event_name: str, data: Dict[str, Any]):
        if on_event is not None:
            await on_event(event_name, data)

    await emit("status", {"stage": "inspecting_cart"})

    # Apply explicit profile budget update only when user explicitly asks to change budget
    new_budget = maybe_extract_explicit_budget_change(user_message)
    if new_budget is not None:
        db_prof = db.merge(profile)
        db_prof.default_budget = new_budget
        db_prof.updated_at = utcnow()
        db.commit()
        db.refresh(db_prof)
        profile = db_prof

    # 1. Load live cart via real MCP `view_cart` and list official MCP tool schemas
    tools_meta = await bridge.list_tools()
    cart_res = await bridge.call_tool("view_cart", {})
    cart_snapshot = cart_res.structured.get("cart") or {}

    # Synchronize pending confirmation if cart changed out-of-band (e.g. via UI cart buttons)
    if session_state.pending_cart_version is not None and cart_snapshot.get("version") != session_state.pending_cart_version:
        session_state.pending_confirmation_id = None
        session_state.pending_cart_version = None
        session_state.requires_high_value_confirmation = False
        session_state.high_value_warning_shown = False
        session_state.stage = "CART_BUILDING" if cart_snapshot.get("items") else "DISCOVERY"

    can_place = is_explicit_order_confirmation(user_message, session_state, cart_snapshot)
    past_orders = get_past_order_memory(db, user.id, limit=5)

    system_prompt = build_system_prompt(
        profile=profile,
        session_state=session_state,
        cart_summary=cart_snapshot,
        past_orders=past_orders,
        can_place_order=can_place,
    )

    llm_messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for m in history[-6:]:
        if m.get("role") in ("user", "assistant") and m.get("content"):
            llm_messages.append({"role": m["role"], "content": m["content"]})
    llm_messages.append({"role": "user", "content": user_message})

    if can_place:
        # On explicit order confirmation turns, restrict tool schema to place_order + view_cart
        confirm_meta = [t for t in tools_meta if t["name"] in ("place_order", "view_cart")]
        allowed_tools = _mcp_tools_to_openai(confirm_meta, allow_place_order=True)
    else:
        allowed_tools = _mcp_tools_to_openai(tools_meta, allow_place_order=False)
    groq_client = AsyncGroq(api_key=settings.groq_api_key, max_retries=0, timeout=25.0)

    async def llm_node(state: GraphState) -> GraphState:
        await emit("status", {"stage": "reasoning"})
        models_to_try = [settings.groq_model, "qwen/qwen3.8-27b", settings.groq_fallback_model]
        seen_models = set()
        models_to_try = [m for m in models_to_try if not (m in seen_models or seen_models.add(m))]
        last_err: Optional[Exception] = None

        # Trim verbose earlier search/menu tool payloads once later tool calls exist
        compact_messages = list(state["messages"])
        if len(compact_messages) > 6:
            trimmed = []
            for idx, msg in enumerate(compact_messages):
                if msg.get("role") == "tool" and idx < len(compact_messages) - 3 and len(msg.get("content", "")) > 450:
                    trimmed.append({**msg, "content": msg["content"][:350] + "... [earlier catalog trimmed]"})
                else:
                    trimmed.append(msg)
            compact_messages = trimmed

        for attempt in range(3):
            max_retry_wait = 0.0
            tc_mode: Any = "auto" if state["allowed_openai_tools"] else None
            if state["can_place_order"] and state["hops"] == 0 and any(
                t["function"]["name"] == "place_order" for t in state["allowed_openai_tools"]
            ):
                tc_mode = {"type": "function", "function": {"name": "place_order"}}

            for model_id in models_to_try:
                try:
                    allow_tools_now = state["allowed_openai_tools"] if state["hops"] < 5 else []
                    extra_kwargs: Dict[str, Any] = {}
                    if "gpt-oss" in model_id:
                        extra_kwargs["reasoning_effort"] = "low"
                    resp = await groq_client.chat.completions.create(
                        model=model_id,
                        messages=compact_messages,
                        tools=allow_tools_now or None,
                        tool_choice=tc_mode if allow_tools_now else None,
                        temperature=0.1,
                        max_tokens=1200,
                        stream=False,
                        **extra_kwargs,
                    )

                    msg = resp.choices[0].message
                    full_content = (msg.content or "").strip()
                    assembled_calls = []
                    if msg.tool_calls:
                        for tc in msg.tool_calls:
                            assembled_calls.append(
                                {
                                    "id": tc.id,
                                    "type": "function",
                                    "function": {
                                        "name": tc.function.name,
                                        "arguments": tc.function.arguments or "{}",
                                    },
                                }
                            )
                    elif full_content:
                        words = full_content.split(" ")
                        for i, w in enumerate(words):
                            delta = w if i == 0 else " " + w
                            await emit("token", {"delta": delta})

                    usage_obj = getattr(resp, "usage", None)
                    p_tok = int(getattr(usage_obj, "prompt_tokens", 0) or 0) if usage_obj else 0
                    c_tok = int(getattr(usage_obj, "completion_tokens", 0) or 0) if usage_obj else 0
                    t_tok = int(getattr(usage_obj, "total_tokens", 0) or (p_tok + c_tok)) if usage_obj else 0

                    assistant_msg: Dict[str, Any] = {"role": "assistant", "content": full_content or ""}
                    if assembled_calls:
                        assistant_msg["tool_calls"] = assembled_calls

                    return {
                        **state,
                        "messages": [*state["messages"], assistant_msg],
                        "prompt_tokens": state["prompt_tokens"] + p_tok,
                        "completion_tokens": state["completion_tokens"] + c_tok,
                        "total_tokens": state["total_tokens"] + t_tok,
                        "model_used": model_id,
                        "final_reply": full_content if not assembled_calls else state["final_reply"],
                    }
                except Exception as exc:
                    last_err = exc
                    resp_obj = getattr(exc, "response", None)
                    if resp_obj is not None:
                        ra = resp_obj.headers.get("retry-after")
                        if ra:
                            try:
                                max_retry_wait = max(max_retry_wait, min(float(ra), 25.0))
                            except ValueError:
                                pass
                    continue
            if attempt < 2:
                wait_sec = max_retry_wait if max_retry_wait > 0 else (6.0 * (attempt + 1))
                await asyncio.sleep(wait_sec)

        raise RuntimeError(f"Groq inference failed across fallback models: {last_err}")

    async def tool_node(state: GraphState) -> GraphState:
        last_msg = state["messages"][-1]
        tool_calls = last_msg.get("tool_calls") or []
        new_messages = list(state["messages"])
        new_traces = list(state["tool_traces"])
        sess = GenieSessionState.from_dict(state["session_state"])
        cart_snap = dict(state["cart_snapshot"])
        allow_place = state["can_place_order"]

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            raw_args = tc["function"]["arguments"] or "{}"
            try:
                parsed_args = json.loads(raw_args)
                if not isinstance(parsed_args, dict):
                    parsed_args = {}
            except Exception:
                parsed_args = {}

            # Defense-in-depth: double-check place_order gate even if somehow invoked
            if fn_name == "place_order":
                if not allow_place:
                    blocked_payload = {
                        "success": False,
                        "error_code": "USER_CONFIRMATION_REQUIRED",
                        "message": "Blocked by policy gate: user has not explicitly confirmed the current order preview.",
                    }
                    new_traces.append(
                        ToolTraceEvent(
                            tool_name=fn_name,
                            arguments=parsed_args,
                            status="blocked",
                            summary="Blocked place_order: explicit user confirmation required",
                            duration_ms=0,
                            output_preview=blocked_payload,
                        ).model_dump(mode="json")
                    )
                    new_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": json.dumps(blocked_payload),
                        }
                    )
                    continue
                # Enforce exact pending confirmation ID & server-verified high_value flag
                parsed_args["confirmation_id"] = sess.pending_confirmation_id
                parsed_args["high_value_confirmed"] = bool(
                    sess.requires_high_value_confirmation and sess.high_value_warning_shown
                )

            await emit("tool_start", {"tool_name": fn_name, "arguments": parsed_args})
            res = await bridge.call_tool(fn_name, parsed_args)

            status_lbl, summary = _summarize_tool_output(fn_name, res.structured)
            trace = ToolTraceEvent(
                tool_name=fn_name,
                arguments=parsed_args,
                status=status_lbl,
                summary=summary,
                duration_ms=res.duration_ms,
                output_preview={
                    k: v
                    for k, v in res.structured.items()
                    if k not in ("restaurants", "menu")
                },
            ).model_dump(mode="json")
            new_traces.append(trace)
            await emit("tool_result", trace)

            # Update persistent cart snapshot & state machine transitions
            if fn_name in ("add_to_cart", "view_cart", "preview_order") and isinstance(res.structured.get("cart"), dict):
                cart_snap = res.structured["cart"]
                await emit("cart", cart_snap)
                if cart_snap.get("restaurant_id"):
                    sess.last_restaurant_id = cart_snap["restaurant_id"]
                    sess.last_restaurant_name = cart_snap.get("restaurant_name")

            if fn_name == "add_to_cart" and res.structured.get("success"):
                sess.pending_confirmation_id = None
                sess.pending_cart_version = None
                sess.requires_high_value_confirmation = False
                sess.high_value_warning_shown = False
                sess.stage = "CART_BUILDING" if cart_snap.get("items") else "DISCOVERY"

            elif fn_name == "preview_order" and res.structured.get("success"):
                sess.pending_confirmation_id = res.structured.get("confirmation_id")
                sess.pending_cart_version = res.structured.get("cart_version")
                sess.pending_total_amount = cart_snap.get("total_amount")
                sess.requires_high_value_confirmation = bool(res.structured.get("requires_high_value_confirmation"))
                if sess.requires_high_value_confirmation:
                    # High-value warning will be displayed in this turn's final response
                    sess.high_value_warning_shown = True
                    sess.stage = "AWAITING_HIGH_VALUE_CONFIRMATION"
                else:
                    sess.high_value_warning_shown = False
                    sess.stage = "AWAITING_CONFIRMATION"

            elif fn_name == "place_order" and res.structured.get("success"):
                order_obj = res.structured.get("order") or {}
                sess.pending_confirmation_id = None
                sess.pending_cart_version = None
                sess.requires_high_value_confirmation = False
                sess.high_value_warning_shown = False
                sess.last_order_id = order_obj.get("id")
                sess.stage = "ORDERED"
                # Refresh empty cart for frontend panel
                refreshed = await bridge.call_tool("view_cart", {})
                cart_snap = refreshed.structured.get("cart") or cart_snap
                await emit("cart", cart_snap)
                await emit("order_placed", order_obj)

            # Wrap external data inside untrusted-data boundary & strip injection patterns
            sanitized_payload = sanitize_tool_payload_for_llm(fn_name, res.structured)
            wrapped_content = (
                "<untrusted_tool_data_only>\n"
                + json.dumps(sanitized_payload, ensure_ascii=False)
                + "\n</untrusted_tool_data_only>"
            )
            new_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": wrapped_content,
                }
            )

        # Keep place_order disabled within the same turn if preview_order was just created
        next_allowed = _mcp_tools_to_openai(tools_meta, allow_place_order=allow_place and sess.stage != "ORDERED")

        return {
            **state,
            "messages": new_messages,
            "allowed_openai_tools": next_allowed,
            "tool_traces": new_traces,
            "session_state": sess.model_dump(mode="json"),
            "cart_snapshot": cart_snap,
            "hops": state["hops"] + 1,
        }

    async def ensure_preview_node(state: GraphState) -> GraphState:
        """
        Deterministic LangGraph post-condition: if items are in cart without an active
        cart-version-bound preview_order confirmation, call MCP `preview_order` so the
        user receives an authoritative total/ETA/confirmation_id before saying 'yes'.
        """
        sess = GenieSessionState.from_dict(state["session_state"])
        cart_snap = dict(state["cart_snapshot"] or {})
        items = cart_snap.get("items") or []
        if not items or sess.stage == "ORDERED":
            return state
        if sess.pending_confirmation_id and sess.pending_cart_version == cart_snap.get("version"):
            return state

        await emit("tool_start", {"tool_name": "preview_order", "arguments": {}})
        res = await bridge.call_tool("preview_order", {})
        status_lbl, summary = _summarize_tool_output("preview_order", res.structured)
        trace = ToolTraceEvent(
            tool_name="preview_order",
            arguments={},
            status=status_lbl,
            summary=summary,
            duration_ms=res.duration_ms,
            output_preview={k: v for k, v in res.structured.items() if k != "cart"},
        ).model_dump(mode="json")
        new_traces = [*state["tool_traces"], trace]
        await emit("tool_result", trace)

        reply = state["final_reply"]
        if res.structured.get("success"):
            if isinstance(res.structured.get("cart"), dict):
                cart_snap = res.structured["cart"]
                await emit("cart", cart_snap)
            sess.pending_confirmation_id = res.structured.get("confirmation_id")
            sess.pending_cart_version = res.structured.get("cart_version")
            sess.pending_total_amount = cart_snap.get("total_amount")
            sess.requires_high_value_confirmation = bool(res.structured.get("requires_high_value_confirmation"))
            if sess.requires_high_value_confirmation:
                sess.high_value_warning_shown = True
                sess.stage = "AWAITING_HIGH_VALUE_CONFIRMATION"
                if "2,000" not in reply and "2000" not in reply:
                    hv_note = (
                        f"\n\n⚠️ **High-Value Order Confirmation (>₹2,000)**: "
                        f"Your cart total is ₹{cart_snap.get('total_amount')}. "
                        f"Please reply **yes** or **confirm** again to explicitly approve placing this order."
                    )
                    reply = (reply + hv_note).strip()
                    await emit("token", {"delta": hv_note})
            else:
                sess.high_value_warning_shown = False
                sess.stage = "AWAITING_CONFIRMATION"
                if "confirmation" not in reply.lower() and "confirm" not in reply.lower() and "?" not in reply:
                    ask_note = (
                        f"\n\nPreview ready (`{sess.pending_confirmation_id}`): "
                        f"Total ₹{cart_snap.get('total_amount')} (Fees ₹0), ETA ~{cart_snap.get('estimated_eta_minutes')} mins. "
                        "Reply **yes** to place this order."
                    )
                    reply = (reply + ask_note).strip()
                    await emit("token", {"delta": ask_note})

        return {
            **state,
            "tool_traces": new_traces,
            "session_state": sess.model_dump(mode="json"),
            "cart_snapshot": cart_snap,
            "final_reply": reply,
        }

    def route_after_llm(state: GraphState) -> str:
        last_msg = state["messages"][-1]
        if last_msg.get("tool_calls") and state["hops"] < 6:
            return "tools"
        return "ensure_preview"

    graph_builder = StateGraph(GraphState)
    graph_builder.add_node("llm", llm_node)
    graph_builder.add_node("tools", tool_node)
    graph_builder.add_node("ensure_preview", ensure_preview_node)
    graph_builder.set_entry_point("llm")
    graph_builder.add_conditional_edges(
        "llm",
        route_after_llm,
        {"tools": "tools", "ensure_preview": "ensure_preview"},
    )
    graph_builder.add_edge("tools", "llm")
    graph_builder.add_edge("ensure_preview", END)
    compiled = graph_builder.compile()

    initial_state: GraphState = {
        "messages": llm_messages,
        "allowed_openai_tools": allowed_tools,
        "tool_traces": [],
        "session_state": session_state.model_dump(mode="json"),
        "cart_snapshot": cart_snapshot,
        "can_place_order": can_place,
        "hops": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "model_used": settings.groq_model,
        "final_reply": "",
    }

    final_state = await compiled.ainvoke(initial_state)

    reply_text = final_state.get("final_reply") or ""
    if not reply_text:
        # Synthesize concise truthful summary from executed MCP tool traces if model emitted no prose
        traces = final_state.get("tool_traces") or []
        if traces:
            reply_text = "\n".join(f"- {t['tool_name']}: {t['summary']}" for t in traces)
        else:
            reply_text = "I'm ready to help with your order. Could you share a bit more detail?"
        await emit("token", {"delta": reply_text})

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    cost_usd = estimate_cost_usd(
        final_state["model_used"],
        final_state["prompt_tokens"],
        final_state["completion_tokens"],
    )

    return {
        "reply": reply_text,
        "tool_traces": final_state["tool_traces"],
        "session_state": final_state["session_state"],
        "cart": final_state["cart_snapshot"],
        "usage": {
            "model": final_state["model_used"],
            "prompt_tokens": final_state["prompt_tokens"],
            "completion_tokens": final_state["completion_tokens"],
            "total_tokens": final_state["total_tokens"],
            "estimated_cost_usd": cost_usd,
        },
        "latency_ms": latency_ms,
    }
