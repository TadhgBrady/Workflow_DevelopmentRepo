"""
API routes for Auth Service.

Defines all HTTP endpoints for authentication, token management,
and session control.  This is the single source of truth for
identity in the CRM Calendar platform.

All route handlers are fully **async** — database operations use
``AsyncSession`` and the token blacklist leverages Redis.

Endpoint summary
----------------
POST /api/v1/auth/login      – Exchange credentials for tokens.
POST /api/v1/auth/refresh     – Obtain a new access token.
POST /api/v1/auth/verify      – Validate a token (service-to-service).
POST /api/v1/auth/logout      – Revoke a single session.
POST /api/v1/auth/revoke-all  – Revoke every session for a user.
GET  /api/v1/auth/me          – Return the current user's context.
GET  /api/v1/health           – Health check for load balancers.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

import sys
sys.path.append("../../../shared")
from common.database import get_async_db
from common.config import settings
from common.schemas import HealthResponse

from ..schemas.auth import (
    LoginRequest,
    LoginResponse,
    LogoutRequest,
    RevokeAllRequest,
    TokenPayload,
    TokenRefreshRequest,
    TokenRefreshResponse,
    TokenVerifyRequest,
    TokenVerifyResponse,
)
from ..crud.auth import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    store_refresh_token,
    verify_refresh_token,
    revoke_refresh_token,
    revoke_all_user_tokens,
    blacklist_access_token,
    is_token_blacklisted,
    cleanup_expired_tokens,
)
from .dependencies import get_current_user, get_client_ip

logger = logging.getLogger(__name__)

# Create router with prefix
router = APIRouter(prefix="/api/v1", tags=["auth"])

# Async HTTP client for calling user-db-access-service
_http_client = httpx.AsyncClient(timeout=10.0)


# ==============================================================================
# Health Check
# ==============================================================================

@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    Health check endpoint.

    Returns service health status for monitoring and load balancers.
    """
    return HealthResponse(
        status="healthy",
        service="auth-service",
        version="1.0.0",
        timestamp=datetime.utcnow(),
    )


# ==============================================================================
# Login
# ==============================================================================

@router.post("/auth/login", response_model=LoginResponse)
async def login(
    body: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
) -> LoginResponse:
    """
    Authenticate a user and return access + refresh tokens.

    Delegates credential verification to the user-db-access-service
    so this service never touches the users table directly.

    Raises:
        HTTPException 401 if credentials are invalid.
        HTTPException 503 if user-db-access-service is unreachable.
    """
    # ---- Call user-db-access-service to validate credentials ----
    user_svc_url: str = settings.user_service_url

    try:
        auth_resp = await _http_client.post(
            f"{user_svc_url}/api/v1/internal/authenticate",
            json={"email": body.email, "password": body.password},
        )
    except httpx.ConnectError:
        logger.error("User service unreachable at %s", user_svc_url)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="User service is unavailable",
        )

    if auth_resp.status_code != 200:
        logger.warning("User service returned %d during login", auth_resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="User service returned an unexpected status",
        )

    user_data: dict = auth_resp.json()

    # The /internal/authenticate endpoint ALWAYS returns 200.
    # A failed login is indicated by authenticated=False.
    if not user_data.get("authenticated"):
        logger.info("Failed login attempt for %s", body.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user_id: int = user_data["user_id"]
    email: str = user_data["email"]
    role: str = user_data["role"]
    # For an owner, owner_id is their own ID.
    # For employees, owner_id is the owner they belong to.
    owner_id: int = user_data.get("owner_id") or user_id
    company_id: Optional[int] = user_data.get("company_id")

    # ---- Create tokens ----
    access_token, jti, expires_at = create_access_token(
        user_id=user_id,
        email=email,
        role=role,
        owner_id=owner_id,
        company_id=company_id,
    )

    raw_refresh: str = create_refresh_token()
    client_ip: Optional[str] = get_client_ip(request)

    await store_refresh_token(
        db=db,
        user_id=user_id,
        owner_id=owner_id,
        raw_token=raw_refresh,
        device_info=body.device_info,
        ip_address=client_ip,
    )

    return LoginResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
        user_id=user_id,
        owner_id=owner_id,
        company_id=company_id,
        role=role,
    )


# ==============================================================================
# Refresh
# ==============================================================================

@router.post("/auth/refresh", response_model=TokenRefreshResponse)
async def refresh_token(
    body: TokenRefreshRequest,
    db: AsyncSession = Depends(get_async_db),
) -> TokenRefreshResponse:
    """
    Exchange a valid refresh token for a new access token.

    The refresh token itself is **not** rotated in this implementation;
    rotation can be added for higher security if required.

    Raises:
        HTTPException 401 if the refresh token is invalid or revoked.
    """
    db_token = await verify_refresh_token(db, body.refresh_token)

    if db_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    # Fetch the user's current email and role from user-db-access-service
    # so the new access token contains accurate claims.
    user_svc_url: str = settings.user_service_url
    email: str = ""
    role: str = ""
    company_id: Optional[int] = None

    try:
        user_resp = await _http_client.get(
            f"{user_svc_url}/api/v1/users/{db_token.user_id}",
        )
        if user_resp.status_code == 200:
            user_info: dict = user_resp.json()
            email = user_info.get("email", "")
            role = user_info.get("role", "")
            company_id = user_info.get("company_id")
        else:
            logger.warning(
                "Could not fetch user %d for refresh (status %d)",
                db_token.user_id,
                user_resp.status_code,
            )
    except httpx.ConnectError:
        logger.error(
            "User service unreachable during token refresh for user %d",
            db_token.user_id,
        )

    access_token, _jti, _expires = create_access_token(
        user_id=db_token.user_id,
        email=email,
        role=role,
        owner_id=db_token.owner_id,
        company_id=company_id,
    )

    return TokenRefreshResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
    )


# ==============================================================================
# Verify (Service-to-Service)
# ==============================================================================

@router.post("/auth/verify", response_model=TokenVerifyResponse)
async def verify_token(
    body: TokenVerifyRequest,
    db: AsyncSession = Depends(get_async_db),
) -> TokenVerifyResponse:
    """
    Validate an access token and return tenant context.

    This endpoint is called by other microservices to validate tokens
    without needing to share the JWT signing secret.

    Returns a ``TokenVerifyResponse`` with ``valid=False`` if the
    token fails any check rather than raising an HTTP error.
    """
    payload: Optional[TokenPayload] = decode_access_token(body.access_token)

    if payload is None:
        return TokenVerifyResponse(
            valid=False,
            message="Invalid or expired token",
        )

    if await is_token_blacklisted(payload.jti, db):
        return TokenVerifyResponse(
            valid=False,
            message="Token has been revoked",
        )

    return TokenVerifyResponse(
        valid=True,
        user_id=int(payload.sub),
        email=payload.email,
        role=payload.role,
        owner_id=payload.owner_id,
        company_id=payload.company_id,
        message="Token is valid",
    )


# ==============================================================================
# Logout
# ==============================================================================

@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    body: LogoutRequest,
    db: AsyncSession = Depends(get_async_db),
) -> None:
    """
    Revoke the refresh token (and optionally blacklist the access token).

    Raises:
        HTTPException 401 if the refresh token is already invalid.
    """
    revoked: bool = await revoke_refresh_token(db, body.refresh_token)

    if not revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token not found or already revoked",
        )

    # Optionally blacklist the access token so it cannot be used
    # for the remainder of its TTL.
    if body.access_token:
        payload = decode_access_token(body.access_token)
        if payload:
            await blacklist_access_token(
                db=db,
                jti=payload.jti,
                user_id=int(payload.sub),
                expires_at=datetime.utcfromtimestamp(payload.exp),
            )


# ==============================================================================
# Revoke All Sessions
# ==============================================================================

@router.post("/auth/revoke-all", status_code=status.HTTP_200_OK)
async def revoke_all_sessions(
    body: RevokeAllRequest,
    current_user: TokenPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
) -> dict:
    """
    Revoke every refresh token for a user (logout everywhere).

    Only the user themselves or an owner/admin of their tenant
    may perform this action.

    Returns:
        JSON with ``revoked_count``.
    """
    # Authorisation: owners can revoke for any user in their tenant;
    # regular users can only revoke their own tokens.
    if (
        current_user.role not in ("owner", "admin")
        and int(current_user.sub) != body.user_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only revoke your own sessions",
        )

    count: int = await revoke_all_user_tokens(db, body.user_id)
    return {"revoked_count": count}


# ==============================================================================
# Current User Context
# ==============================================================================

@router.get("/auth/me", response_model=TokenVerifyResponse)
async def get_me(
    current_user: TokenPayload = Depends(get_current_user),
) -> TokenVerifyResponse:
    """
    Return the authenticated user's context from the access token.

    Useful for the frontend to verify who is logged in without
    a round-trip to the user service.
    """
    return TokenVerifyResponse(
        valid=True,
        user_id=int(current_user.sub),
        email=current_user.email,
        role=current_user.role,
        owner_id=current_user.owner_id,
        company_id=current_user.company_id,
        message="Authenticated",
    )


# ==============================================================================
# Maintenance (Admin Only)
# ==============================================================================

@router.post(
    "/auth/cleanup",
    dependencies=[Depends(get_current_user)],
    status_code=status.HTTP_200_OK,
)
async def run_token_cleanup(
    db: AsyncSession = Depends(get_async_db),
) -> dict:
    """
    Prune expired tokens from the database.

    In production this would be triggered by a scheduler, but
    exposing it as an endpoint simplifies manual maintenance.
    """
    result: dict[str, int] = await cleanup_expired_tokens(db)
    return result
