"""Background order status simulator advancing active orders across lifecycle stages."""
import asyncio
import logging

from sqlalchemy.orm import joinedload

from app.config import get_settings
from app.database import SessionLocal
from app.models.commerce import Order
from app.services.order_service import advance_order_if_due

logger = logging.getLogger(__name__)


async def run_order_simulator_loop(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    if not settings.simulator_enabled:
        return

    tick = max(1, settings.simulator_tick_seconds)
    logger.info("Order simulator started (tick=%ss, stage=%ss)", tick, settings.order_stage_seconds)
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                active_orders = (
                    db.query(Order)
                    .options(joinedload(Order.events))
                    .filter(Order.status.notin_(["DELIVERED", "CANCELLED"]))
                    .all()
                )
                for order in active_orders:
                    advance_order_if_due(db, order)
        except Exception as exc:
            logger.warning("Order simulator tick error: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=tick)
        except asyncio.TimeoutError:
            continue
    logger.info("Order simulator stopped")
