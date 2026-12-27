from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, Query, status
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from sqlalchemy.orm import Session, joinedload

from app.auth.security import hash_token
from app.database import SessionLocal, get_db, utcnow
from app.models.user import AuthToken, User, UserProfile


@dataclass
class AuthenticatedContext:
    user: User
    profile: UserProfile
    raw_token: str
    token_id: str


_mcp_user_id_var: ContextVar[Optional[str]] = ContextVar("mcp_user_id", default=None)


def resolve_user_by_token(db: Session, raw_token: str) -> Optional[AuthenticatedContext]:
    if not raw_token or not raw_token.strip():
        return None
    token_digest = hash_token(raw_token.strip())
    token_row = (
        db.query(AuthToken)
        .filter(
            AuthToken.token_hash == token_digest,
            AuthToken.revoked_at.is_(None),
            AuthToken.expires_at > utcnow(),
        )
        .first()
    )
    if token_row is None:
        return None

    user = (
        db.query(User)
        .options(joinedload(User.profile))
        .filter(User.id == token_row.user_id, User.is_active.is_(True))
        .first()
    )
    if user is None or user.profile is None:
        return None
    return AuthenticatedContext(
        user=user,
        profile=user.profile,
        raw_token=raw_token.strip(),
        token_id=token_row.id,
    )


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip()


def get_current_auth(
    authorization: Optional[str] = Header(default=None),
    token_query: Optional[str] = Query(default=None, alias="token"),
    db: Session = Depends(get_db),
) -> AuthenticatedContext:
    # Query token allowed only for EventSource SSE endpoints where custom headers aren't supported natively
    raw_token = _extract_bearer(authorization) or (token_query.strip() if token_query else None)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    ctx = resolve_user_by_token(db, raw_token)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return ctx


class TwiggyTokenVerifier(TokenVerifier):
    """Official MCP SDK TokenVerifier backed by PostgreSQL/SQLite auth_tokens."""

    async def verify_token(self, token: str) -> AccessToken | None:
        with SessionLocal() as db:
            ctx = resolve_user_by_token(db, token)
            if ctx is None:
                return None
            return AccessToken(
                token=token,
                client_id=ctx.user.id,
                scopes=["mcp:tools"],
                expires_at=int(
                    db.query(AuthToken.expires_at)
                    .filter(AuthToken.id == ctx.token_id)
                    .scalar()
                    .timestamp()
                ),
                subject=ctx.user.id,
                claims={"user_id": ctx.user.id, "city": ctx.profile.city, "diet": ctx.profile.diet},
            )


def get_authenticated_mcp_user_id() -> str:
    """Resolve authenticated user ID exclusively from MCP Bearer auth context or scoped ContextVar."""
    override_uid = _mcp_user_id_var.get()
    if override_uid:
        return override_uid
    access_token = get_access_token()
    if access_token is not None and access_token.subject:
        return access_token.subject
    raise PermissionError("Unauthenticated MCP request: missing verified Bearer token")
