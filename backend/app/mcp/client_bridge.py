import contextlib
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.mcp.server import create_mcp_bundle, mcp_asgi_app, mcp_server


@dataclass
class MCPToolCallResult:
    tool_name: str
    arguments: Dict[str, Any]
    structured: Dict[str, Any]
    text: str
    is_error: bool
    duration_ms: int


class MCPClientBridge:
    """
    Executes tool discovery and tool calls through the genuine MCP Streamable HTTP
    protocol (ClientSession -> streamable_http_client -> ASGI MCP app) using
    the authenticated user's Bearer token.
    """

    def __init__(self, bearer_token: str, target_server=None, target_asgi=None):
        self.bearer_token = bearer_token
        self.target_server = target_server or mcp_server
        self.target_asgi = target_asgi or mcp_asgi_app

    @contextlib.asynccontextmanager
    async def _open_session(self):
        # If the attached server's session manager is already running (e.g., inside FastAPI lifespan),
        # reuse it directly; otherwise create a fresh ephemeral MCPServer bundle for this standalone call.
        srv = self.target_server
        asgi = self.target_asgi
        needs_ephemeral = getattr(srv.session_manager, "_task_group", None) is None

        if needs_ephemeral:
            ephemeral_srv, ephemeral_asgi = create_mcp_bundle()
            async with ephemeral_srv.session_manager.run():
                async with httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=ephemeral_asgi),
                    base_url="http://twiggy.internal",
                    headers={"Authorization": f"Bearer {self.bearer_token}"},
                    timeout=30.0,
                ) as http_client:
                    async with streamable_http_client(
                        "http://twiggy.internal/mcp",
                        http_client=http_client,
                    ) as (read_stream, write_stream):
                        async with ClientSession(read_stream, write_stream) as session:
                            await session.initialize()
                            yield session
        else:
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=asgi),
                base_url="http://twiggy.internal",
                headers={"Authorization": f"Bearer {self.bearer_token}"},
                timeout=30.0,
            ) as http_client:
                async with streamable_http_client(
                    "http://twiggy.internal/mcp",
                    http_client=http_client,
                ) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        yield session

    async def list_tools(self) -> List[Dict[str, Any]]:
        async with self._open_session() as session:
            res = await session.list_tools()
            return [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "inputSchema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", None),
                    "outputSchema": getattr(t, "output_schema", None) or getattr(t, "outputSchema", None),
                }
                for t in res.tools
            ]

    async def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> MCPToolCallResult:
        args = arguments or {}
        started = time.perf_counter()
        async with self._open_session() as session:
            result = await session.call_tool(tool_name, args)

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        text_parts = []
        for c in result.content:
            txt = getattr(c, "text", None)
            if txt:
                text_parts.append(txt)
        raw_text = "\n".join(text_parts)

        structured: Dict[str, Any] = {}
        sc = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
        if sc is not None and isinstance(sc, dict):
            structured = sc
        elif raw_text:
            try:
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict):
                    structured = parsed
            except Exception:
                structured = {"raw": raw_text}

        is_err = getattr(result, "is_error", None)
        if is_err is None:
            is_err = getattr(result, "isError", False)

        return MCPToolCallResult(
            tool_name=tool_name,
            arguments=args,
            structured=structured,
            text=raw_text,
            is_error=bool(is_err),
            duration_ms=elapsed_ms,
        )
