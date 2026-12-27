import asyncio
import json
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.database import SessionLocal, get_db
from app.schemas.commerce import (
    CancelOrderRequest,
    CancelOrderResult,
    OrderOut,
    PlaceOrderRequest,
    PlaceOrderResult,
    TrackOrderResult,
)
from app.services.order_service import (
    cancel_order,
    list_user_orders,
    place_order,
    track_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("", response_model=List[OrderOut])
def get_orders(auth: AuthenticatedContext = Depends(get_current_auth), db: Session = Depends(get_db)):
    return list_user_orders(db, auth.user.id)


@router.post("", response_model=PlaceOrderResult)
def submit_order(
    req: PlaceOrderRequest,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    res = place_order(
        db=db,
        user_id=auth.user.id,
        profile=auth.profile,
        confirmation_id=req.confirmation_id,
        high_value_confirmed=req.high_value_confirmed,
    )
    if not res.success and res.error_code == "FORBIDDEN_CONFIRMATION":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=res.message)
    return res


@router.get("/{order_id}", response_model=TrackOrderResult)
def get_order(
    order_id: str,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    res = track_order(db, auth.user.id, order_id)
    if not res.success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=res.message)
    return res


@router.post("/{order_id}/cancel", response_model=CancelOrderResult)
def cancel_user_order(
    order_id: str,
    req: CancelOrderRequest = CancelOrderRequest(),
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    res = cancel_order(db, auth.user.id, order_id, reason=req.reason or "Cancelled by user")
    if not res.success and res.error_code == "ORDER_NOT_FOUND":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=res.message)
    return res


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    auth: AuthenticatedContext = Depends(get_current_auth),
):
    """Server-Sent Events (SSE) live order lifecycle stream."""
    user_id = auth.user.id

    async def event_generator():
        last_key = None
        for _ in range(90):
            with SessionLocal() as db:
                res = track_order(db, user_id, order_id)
                if not res.success or res.order is None:
                    yield f"event: error\ndata: {json.dumps({'error': res.message})}\n\n"
                    return
                key = (res.order.status, len(res.order.events))
                if key != last_key:
                    last_key = key
                    payload = res.order.model_dump(mode="json")
                    yield f"event: status\ndata: {json.dumps(payload)}\n\n"
                if res.order.status in ("DELIVERED", "CANCELLED"):
                    yield f"event: done\ndata: {json.dumps({'status': res.order.status})}\n\n"
                    return
            await asyncio.sleep(2.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
