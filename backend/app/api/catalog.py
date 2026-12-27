from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.database import get_db
from app.schemas.commerce import MenuOut, RestaurantSummaryOut
from app.services.catalog_service import get_menu, search_restaurants

router = APIRouter(prefix="/api/restaurants", tags=["catalog"])


@router.get("", response_model=List[RestaurantSummaryOut])
def list_restaurants(
    city: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    diet: Optional[str] = Query(default=None),
    budget: Optional[int] = Query(default=None, ge=1),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0),
    max_eta: Optional[int] = Query(default=None, ge=1),
    query: Optional[str] = Query(default=None),
    spice_min: Optional[int] = Query(default=None, ge=0, le=5),
    spice_max: Optional[int] = Query(default=None, ge=0, le=5),
    open_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    return search_restaurants(
        db=db,
        profile=auth.profile,
        city=city,
        cuisine=cuisine,
        diet=diet,
        budget=budget,
        min_rating=min_rating,
        max_eta=max_eta,
        query=query,
        spice_min=spice_min,
        spice_max=spice_max,
        open_only=open_only,
        limit=limit,
    )


@router.get("/{restaurant_id}/menu", response_model=MenuOut)
def restaurant_menu(
    restaurant_id: str,
    diet: Optional[str] = Query(default=None),
    only_safe: bool = Query(default=False),
    max_price: Optional[int] = Query(default=None, ge=1),
    spice_min: Optional[int] = Query(default=None, ge=0, le=5),
    spice_max: Optional[int] = Query(default=None, ge=0, le=5),
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    menu = get_menu(
        db=db,
        profile=auth.profile,
        restaurant_id=restaurant_id,
        diet=diet,
        only_safe=only_safe,
        max_price=max_price,
        spice_min=spice_min,
        spice_max=spice_max,
    )
    if menu is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    return menu
