import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import auth, cart, catalog, chat, orders, profile
from app.config import get_settings
from app.database import SessionLocal
from app.mcp.server import create_mcp_bundle
from app.simulator.order_simulator import run_order_simulator_loop


class ServerlessSafeMCPASGI:
    """
    Ensures MCP Streamable HTTP works both under persistent ASGI servers (where FastAPI
    lifespan initializes session_manager) and serverless runtimes that skip lifespan.
    """

    def __init__(self, mcp_srv, mcp_asgi):
        self.mcp_srv = mcp_srv
        self.mcp_asgi = mcp_asgi

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.mcp_asgi(scope, receive, send)
        if getattr(self.mcp_srv.session_manager, "_task_group", None) is not None:
            return await self.mcp_asgi(scope, receive, send)
        ephemeral_srv, ephemeral_asgi = create_mcp_bundle()
        async with ephemeral_srv.session_manager.run():
            return await ephemeral_asgi(scope, receive, send)


def create_app() -> FastAPI:
    settings = get_settings()
    mcp_srv, mcp_asgi = create_mcp_bundle()
    safe_mcp_asgi = ServerlessSafeMCPASGI(mcp_srv, mcp_asgi)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop_event = asyncio.Event()
        sim_task = None
        if settings.simulator_enabled and not settings.is_serverless:
            sim_task = asyncio.create_task(run_order_simulator_loop(stop_event))
        try:
            async with mcp_srv.session_manager.run():
                yield
        finally:
            stop_event.set()
            if sim_task is not None:
                sim_task.cancel()
                try:
                    await sim_task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Twiggy Genie Commerce API, Authenticated Streamable HTTP MCP Server, and Conversational Agent",
        lifespan=lifespan,
    )
    app.state.mcp_server = mcp_srv
    app.state.mcp_asgi_app = safe_mcp_asgi

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health():
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            rest_count = db.execute(text("SELECT COUNT(*) FROM restaurants")).scalar()
            dish_count = db.execute(text("SELECT COUNT(*) FROM dishes")).scalar()
        return {
            "status": "ok",
            "service": "twiggy-genie-backend",
            "restaurants": rest_count,
            "dishes": dish_count,
            "mcp_endpoint": "/mcp",
        }

    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(catalog.router)
    app.include_router(cart.router)
    app.include_router(orders.router)
    app.include_router(chat.router)

    # Mount the official MCP Streamable HTTP Starlette app last so /mcp and /.well-known/* resolve cleanly
    app.mount("/", safe_mcp_asgi)
    return app


app = create_app()
