from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.database import get_db
from app.schemas.commerce import (
    CartMutationRequest,
    CartMutationResult,
    CartOut,
    PreviewOrderOut,
)
from app.services.cart_service import (
    clear_cart,
    get_or_create_active_cart,
    mutate_cart,
    serialize_cart,
)
from app.services.order_service import preview_order

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartOut)
def get_cart(auth: AuthenticatedContext = Depends(get_current_auth), db: Session = Depends(get_db)):
    cart = get_or_create_active_cart(db, auth.user.id)
    return serialize_cart(db, cart, auth.profile)


@router.post("/items", response_model=CartMutationResult)
def update_cart_item(
    req: CartMutationRequest,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    res = mutate_cart(
        db=db,
        user_id=auth.user.id,
        profile=auth.profile,
        dish_id=req.dish_id,
        quantity=req.quantity,
        mode=req.mode,
        replace_cart=req.replace_cart,
    )
    if not res.success and res.error_code in ("DISH_NOT_FOUND", "RESTAURANT_NOT_FOUND"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=res.model_dump(mode="json"))
    return res


@router.delete("/items/{dish_id}", response_model=CartMutationResult)
def delete_cart_item(
    dish_id: str,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    return mutate_cart(
        db=db,
        user_id=auth.user.id,
        profile=auth.profile,
        dish_id=dish_id,
        quantity=0,
        mode="remove",
    )


@router.delete("", response_model=CartOut)
def delete_cart(auth: AuthenticatedContext = Depends(get_current_auth), db: Session = Depends(get_db)):
    return clear_cart(db, auth.user.id, auth.profile)


@router.post("/preview", response_model=PreviewOrderOut)
def preview_cart_order(auth: AuthenticatedContext = Depends(get_current_auth), db: Session = Depends(get_db)):
    return preview_order(db, auth.user.id, auth.profile)
