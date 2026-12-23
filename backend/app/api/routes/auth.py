"""Authentication endpoints: register, login, refresh rotation, logout, and me."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.security import (
    AuthenticatedPrincipal,
    auth_rate_limiter,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    needs_password_rehash,
    set_user_rls_context,
    verify_password,
)
from app.database.connection import get_db
from app.models.enums import WorkspaceRole
from app.models.identity import RefreshToken, User, Workspace, WorkspaceMember
from app.schemas.auth import (
    AuthSessionResponse,
    AuthWorkspaceSummary,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    RefreshRequest,
    RegisterRequest,
    UserResponse,
)
from app.schemas.common import ApiMeta, ApiResponse

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

REFRESH_COOKIE_NAME = "aegisci_refresh_token"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    base = slug[:90] or "workspace"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _client_ip(request: Request) -> str:
    # Rely on request.client.host populated by the ASGI server / trusted proxy headers.
    # Do not blindly parse X-Forwarded-For[0], which any client can spoof to evade rate limits.
    return request.client.host if request.client else "unknown"


def _validate_cookie_origin(request: Request) -> None:
    """Reject cross-origin cookie-authenticated POSTs from origins outside CORS_ORIGINS."""
    settings = get_settings()
    origin = request.headers.get("Origin")
    if origin and (settings.auth_cookie_samesite == "none" or settings.app_env == "production"):
        allowed = {o.rstrip("/") for o in settings.cors_origin_list}
        if origin.rstrip("/") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin cookie request rejected.",
            )


def _enforce_rate_limit(request: Request, action: str) -> None:
    settings = get_settings()
    key = f"{action}:{_client_ip(request)}"
    auth_rate_limiter.check(
        key=key,
        max_requests=settings.auth_rate_limit_max,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )


def _set_refresh_cookie(response: Response, raw_refresh: str) -> None:
    settings = get_settings()
    secure = settings.auth_cookie_secure or settings.app_env == "production"
    samesite = settings.auth_cookie_samesite
    if samesite == "none" and not secure:
        samesite = "lax"
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        secure=secure,
        samesite=samesite,
        max_age=settings.jwt_refresh_expire_days * 86400,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    secure = settings.auth_cookie_secure or settings.app_env == "production"
    samesite = settings.auth_cookie_samesite
    if samesite == "none" and not secure:
        samesite = "lax"
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        secure=secure,
        httponly=True,
        samesite=samesite,
    )


def _load_user_workspaces(db: Session, user_id: uuid.UUID) -> list[AuthWorkspaceSummary]:
    set_user_rls_context(db, user_id)
    rows = (
        db.query(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .filter(
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.is_active.is_(True),
            Workspace.is_active.is_(True),
        )
        .order_by(Workspace.created_at.asc())
        .all()
    )
    return [
        AuthWorkspaceSummary(id=ws.id, name=ws.name, slug=ws.slug, role=role.value)
        for ws, role in rows
    ]


def _issue_session(
    db: Session,
    user: User,
    request: Request,
    response: Response,
    *,
    family_id: uuid.UUID | None = None,
) -> AuthSessionResponse:
    settings = get_settings()
    access_token, expires_in = create_access_token(user.id, user.email, settings=settings)
    raw_refresh, token_hash = generate_refresh_token()
    now = datetime.now(timezone.utc)

    refresh_row = RefreshToken(
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        token_hash=token_hash,
        expires_at=now + timedelta(days=settings.jwt_refresh_expire_days),
        ip_address=_client_ip(request)[:64],
        user_agent=(request.headers.get("User-Agent") or "")[:512] or None,
    )
    db.add(refresh_row)
    db.flush()

    _set_refresh_cookie(response, raw_refresh)
    workspaces = _load_user_workspaces(db, user.id)
    return AuthSessionResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
        workspaces=workspaces,
    )


@router.post(
    "/register",
    response_model=ApiResponse[AuthSessionResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user and initial personal workspace",
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> ApiResponse[AuthSessionResponse]:
    _enforce_rate_limit(request, "register")

    existing = db.query(User.id).filter(User.email == payload.email).first()
    if existing is not None:
        # Generic non-enumerating conflict message
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to complete registration with the provided details.",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        is_active=True,
        is_verified=False,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()

    ws_name = payload.workspace_name or f"{payload.full_name.split()[0]}'s Workspace"
    workspace = Workspace(
        name=ws_name,
        slug=_slugify(ws_name),
        description="Default workspace created at registration.",
        is_active=True,
        created_by_user_id=user.id,
    )
    db.add(workspace)
    db.flush()

    set_user_rls_context(db, user.id)
    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=user.id,
        role=WorkspaceRole.OWNER,
        is_active=True,
    )
    db.add(membership)
    db.flush()

    session_data = _issue_session(db, user, request, response)
    db.commit()

    return ApiResponse(
        data=session_data,
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.post(
    "/login",
    response_model=ApiResponse[AuthSessionResponse],
    summary="Authenticate user with Argon2id verification",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> ApiResponse[AuthSessionResponse]:
    _enforce_rate_limit(request, "login")

    user = db.query(User).filter(User.email == payload.email).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.password_hash and needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    user.last_login_at = datetime.now(timezone.utc)
    session_data = _issue_session(db, user, request, response)
    db.commit()

    return ApiResponse(
        data=session_data,
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.post(
    "/refresh",
    response_model=ApiResponse[AuthSessionResponse],
    summary="Rotate refresh token and issue a fresh short-lived access token",
)
def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> ApiResponse[AuthSessionResponse]:
    _enforce_rate_limit(request, "refresh")
    if cookie_token and not (payload and payload.refresh_token):
        _validate_cookie_origin(request)

    raw_token = (payload.refresh_token if payload and payload.refresh_token else None) or cookie_token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required.",
        )

    token_hash = hash_refresh_token(raw_token)
    now = datetime.now(timezone.utc)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()

    if stored is None:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        )

    # Reuse detection: if an already-revoked token is replayed, revoke the entire family
    if stored.revoked_at is not None:
        db.query(RefreshToken).filter(
            RefreshToken.family_id == stored.family_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked.",
        )

    if stored.expires_at <= now:
        stored.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired.",
        )

    user = db.query(User).filter(User.id == stored.user_id, User.is_active.is_(True)).first()
    if user is None:
        stored.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is no longer active.",
        )

    # Rotate token inside transaction
    settings = get_settings()
    access_token, expires_in = create_access_token(user.id, user.email, settings=settings)
    new_raw, new_hash = generate_refresh_token()
    replacement = RefreshToken(
        user_id=user.id,
        family_id=stored.family_id,
        token_hash=new_hash,
        expires_at=now + timedelta(days=settings.jwt_refresh_expire_days),
        ip_address=_client_ip(request)[:64],
        user_agent=(request.headers.get("User-Agent") or "")[:512] or None,
    )
    db.add(replacement)
    db.flush()

    stored.revoked_at = now
    stored.replaced_by_id = replacement.id

    _set_refresh_cookie(response, new_raw)
    workspaces = _load_user_workspaces(db, user.id)
    db.commit()

    return ApiResponse(
        data=AuthSessionResponse(
            access_token=access_token,
            refresh_token=new_raw,
            expires_in=expires_in,
            user=UserResponse.model_validate(user),
            workspaces=workspaces,
        ),
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.post(
    "/logout",
    response_model=ApiResponse[dict[str, bool]],
    summary="Revoke refresh token and clear session cookie",
)
def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = None,
    cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    raw_token = (payload.refresh_token if payload and payload.refresh_token else None) or cookie_token
    if cookie_token and not (payload and payload.refresh_token):
        _validate_cookie_origin(request)
    if raw_token:
        token_hash = hash_refresh_token(raw_token)
        stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
        if stored is not None and stored.revoked_at is None:
            stored.revoked_at = datetime.now(timezone.utc)
            db.commit()

    _clear_refresh_cookie(response)
    return ApiResponse(
        data={"logged_out": True},
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )


@router.get(
    "/me",
    response_model=ApiResponse[MeResponse],
    summary="Get authenticated current user profile and workspaces",
)
def get_me(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ApiResponse[MeResponse]:
    user = db.query(User).filter(User.id == principal.user_id).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials are no longer valid.",
        )

    workspaces = _load_user_workspaces(db, user.id)
    return ApiResponse(
        data=MeResponse(
            user=UserResponse.model_validate(user),
            workspaces=workspaces,
        ),
        meta=ApiMeta(request_id=getattr(request.state, "request_id", None)),
    )
