from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.auth import _to_profile_out
from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.auth.security import get_city_coordinates
from app.database import get_db, utcnow
from app.policies.safety import normalize_allergen_list
from app.schemas.auth import ProfileOut, ProfileUpdateRequest

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def get_profile(auth: AuthenticatedContext = Depends(get_current_auth)):
    return _to_profile_out(auth.user, auth.profile)


def _apply_profile_update(req: ProfileUpdateRequest, auth: AuthenticatedContext, db: Session) -> ProfileOut:
    user = db.merge(auth.user)
    profile = db.merge(auth.profile)

    if req.name is not None:
        user.name = req.name.strip()
    if req.diet is not None:
        profile.diet = req.diet
    if req.allergens is not None:
        profile.allergens = normalize_allergen_list(req.allergens)
    if req.city is not None:
        profile.city = req.city
        lat, lng = get_city_coordinates(req.city)
        profile.lat = lat
        profile.lng = lng
    if req.address is not None:
        profile.address = req.address.strip()
    if req.clear_budget:
        profile.default_budget = None
    elif req.default_budget is not None:
        profile.default_budget = req.default_budget

    profile.updated_at = utcnow()
    db.commit()
    db.refresh(user)
    db.refresh(profile)
    return _to_profile_out(user, profile)


@router.put("", response_model=ProfileOut)
def put_profile(
    req: ProfileUpdateRequest,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    return _apply_profile_update(req, auth, db)


@router.patch("", response_model=ProfileOut)
def patch_profile(
    req: ProfileUpdateRequest,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    return _apply_profile_update(req, auth, db)
