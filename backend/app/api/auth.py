import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.auth.security import (
    generate_bearer_token,
    get_city_coordinates,
    hash_password,
    hash_token,
    token_expiry,
    verify_password,
)
from app.database import get_db, utcnow
from app.models.user import AuthToken, User, UserProfile
from app.policies.safety import normalize_allergen_list
from app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileOut,
    RegisterRequest,
)

router = APIRouter(prefix="/api", tags=["auth"])


def _to_profile_out(user: User, profile: UserProfile) -> ProfileOut:
    return ProfileOut(
        user_id=user.id,
        email=user.email,
        name=user.name,
        diet=profile.diet,
        allergens=normalize_allergen_list(profile.allergens or []),
        city=profile.city,
        address=profile.address,
        lat=profile.lat,
        lng=profile.lng,
        default_budget=profile.default_budget,
    )


def _issue_token(db: Session, user_id: str, label: str = "session") -> tuple[str, object]:
    raw_token = generate_bearer_token()
    expires = token_expiry()
    db.add(
        AuthToken(
            user_id=user_id,
            token_hash=hash_token(raw_token),
            label=label,
            expires_at=expires,
        )
    )
    return raw_token, expires


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    email_norm = req.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")

    lat, lng = get_city_coordinates(req.city)
    user = User(
        email=email_norm,
        name=req.name.strip(),
        password_hash=hash_password(req.password),
        is_eval_user=False,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        diet=req.diet,
        allergens=normalize_allergen_list(req.allergens),
        city=req.city,
        address=req.address.strip(),
        lat=lat,
        lng=lng,
        default_budget=req.default_budget,
    )
    db.add(profile)
    raw_token, expires = _issue_token(db, user.id, label="register")
    db.commit()
    db.refresh(user)
    db.refresh(profile)
    return AuthResponse(token=raw_token, expires_at=expires, profile=_to_profile_out(user, profile))


@router.post("/auth/login", response_model=AuthResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    email_norm = req.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm, User.is_active.is_(True)).first()
    if user is None or not user.password_hash or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    raw_token, expires = _issue_token(db, user.id, label="login")
    db.commit()
    return AuthResponse(token=raw_token, expires_at=expires, profile=_to_profile_out(user, user.profile))


@router.post("/auth/logout")
def logout(auth: AuthenticatedContext = Depends(get_current_auth), db: Session = Depends(get_db)):
    token_row = db.get(AuthToken, auth.token_id)
    if token_row and token_row.revoked_at is None:
        token_row.revoked_at = utcnow()
        db.commit()
    return {"success": True, "message": "Logged out and token revoked."}


@router.get("/auth/me", response_model=ProfileOut)
def me(auth: AuthenticatedContext = Depends(get_current_auth)):
    return _to_profile_out(auth.user, auth.profile)


@router.post("/eval/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
def create_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    """
    Required assessment contract:
    Every request creates a fresh isolated user with the supplied profile and returns a
    bearer token usable for both REST and /mcp Streamable HTTP.
    """
    uid = str(uuid.uuid4())
    lat, lng = get_city_coordinates(req.city)
    user = User(
        id=uid,
        email=f"eval-{uid}@eval.twiggy.local",
        name=f"Eval User ({req.city})",
        password_hash=None,
        is_eval_user=True,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        diet=req.diet,
        allergens=normalize_allergen_list(req.allergens),
        city=req.city,
        address=(req.address or f"{req.city} City Center").strip(),
        lat=lat,
        lng=lng,
        default_budget=req.budget,
    )
    db.add(profile)
    raw_token, expires = _issue_token(db, user.id, label="eval_token")
    db.commit()
    db.refresh(user)
    db.refresh(profile)

    return EvalTokenResponse(
        token=raw_token,
        user_id=user.id,
        expires_at=expires,
        profile=_to_profile_out(user, profile),
    )
