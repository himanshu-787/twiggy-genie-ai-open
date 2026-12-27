import uuid
from typing import List, Optional

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TZDateTime, utcnow


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_eval_user: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[TZDateTime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    profile: Mapped["UserProfile"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    tokens: Mapped[List["AuthToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    diet: Mapped[str] = mapped_column(String(32), default="veg", nullable=False)
    allergens: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    city: Mapped[str] = mapped_column(String(64), default="Bengaluru", nullable=False)
    address: Mapped[str] = mapped_column(String(255), default="City Center", nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    default_budget: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[TZDateTime] = mapped_column(TZDateTime, default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="profile")


class AuthToken(Base):
    __tablename__ = "auth_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    label: Mapped[str] = mapped_column(String(64), default="session", nullable=False)
    expires_at: Mapped[TZDateTime] = mapped_column(TZDateTime, nullable=False)
    revoked_at: Mapped[Optional[TZDateTime]] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[TZDateTime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="tokens")
