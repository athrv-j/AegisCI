"""Authentication (Argon2id, JWT, refresh rotation), rate limiting, and RLS helpers."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.enums import WorkspaceRole
from app.models.identity import WorkspaceMember

# OWASP-aligned Argon2id password hasher
_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Pre-computed dummy hash to equalize timing on unknown-email login attempts
_DUMMY_HASH = _password_hasher.hash("aegisci-dummy-timing-equalization-secret")


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Verified caller identity extracted from a validated JWT access token."""

    user_id: uuid.UUID
    email: str


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str | None) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    if not password_hash:
        # Run dummy verify to avoid timing side-channel
        try:
            _password_hasher.verify(_DUMMY_HASH, plain_password)
        except Exception:
            pass
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_password_rehash(password_hash: str) -> bool:
    """Check whether stored hash parameters should be upgraded."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def _get_jwt_secret(settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    if not cfg.jwt_secret_key or len(cfg.jwt_secret_key) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY must be configured with at least 32 characters in backend/.env."
        )
    return cfg.jwt_secret_key


def create_access_token(
    user_id: uuid.UUID,
    email: str,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a short-lived signed JWT access token. Returns (token, expires_in_seconds)."""
    cfg = settings or get_settings()
    secret = _get_jwt_secret(cfg)
    now = datetime.now(timezone.utc)
    delta = expires_delta if expires_delta is not None else timedelta(minutes=cfg.jwt_expire_minutes)
    exp = now + delta

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(payload, secret, algorithm=cfg.jwt_algorithm)
    return token, max(0, int(delta.total_seconds()))


def decode_access_token(token: str, settings: Settings | None = None) -> AuthenticatedPrincipal:
    """Validate and decode a JWT access token, failing closed on any error."""
    cfg = settings or get_settings()
    secret = _get_jwt_secret(cfg)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[cfg.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return AuthenticatedPrincipal(user_id=user_id, email=str(payload.get("email", "")))


def generate_refresh_token() -> tuple[str, str]:
    """Generate a cryptographically random opaque refresh token and its SHA-256 hash."""
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw_token: str) -> str:
    """Return hex SHA-256 digest of a refresh token for safe database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def set_user_rls_context(db: Session, user_id: uuid.UUID) -> None:
    """Bind transaction-local PostgreSQL session variable for user-scoped RLS policies."""
    db.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": str(user_id)},
    )


def set_workspace_rls_context(db: Session, workspace_id: uuid.UUID) -> None:
    """Bind transaction-local PostgreSQL session variable for workspace-scoped RLS policies."""
    db.execute(
        text("SELECT set_config('app.current_workspace_id', :wid, true)"),
        {"wid": str(workspace_id)},
    )


def require_workspace_membership(
    db: Session,
    principal: AuthenticatedPrincipal,
    workspace_id: uuid.UUID,
    allowed_roles: tuple[WorkspaceRole, ...] | None = None,
) -> WorkspaceMember:
    """Verify the authenticated user belongs to the target workspace.

    Never trust a workspace_id supplied by a client without checking active
    membership in PostgreSQL.
    """
    set_user_rls_context(db, principal.user_id)
    membership = (
        db.query(WorkspaceMember)
        .filter(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == principal.user_id,
            WorkspaceMember.is_active.is_(True),
        )
        .first()
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to the requested workspace is denied.",
        )

    if allowed_roles is not None and membership.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient workspace role for this operation.",
        )

    set_workspace_rls_context(db, workspace_id)
    return membership


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for auth endpoints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many authentication attempts. Please try again shortly.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


auth_rate_limiter = SlidingWindowRateLimiter()
