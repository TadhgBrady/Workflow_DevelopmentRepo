"""
Auth dependency for business-layer services.

Provides a ``get_current_user`` dependency that validates the
access token by calling the auth-service's ``/verify`` endpoint
(or decoding locally if sharing the secret).

This module is designed to be copied/shared by every business-layer
service (user-service, job-service, customer-service).
"""

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx

import sys
sys.path.append("../../shared")
from common.config import settings


# Reusable Bearer token extractor
_bearer_scheme = HTTPBearer(auto_error=False)

# HTTP client for auth-service verification
_auth_client = httpx.AsyncClient(timeout=5.0)

# Auth service base URL (configured per environment)
AUTH_SERVICE_URL: str = getattr(settings, "auth_service_url", "http://auth-service:8005")


class CurrentUser:
    """
    Value object representing the authenticated user context.

    Populated from the auth-service's ``/verify`` response.

    Attributes:
        user_id:    Authenticated user's primary key.
        email:      User email.
        role:       Role string (owner | admin | employee | viewer).
        owner_id:   Tenant (business-owner) ID — the multi-tenancy key.
        company_id: Company identifier for tenant metadata.
    """

    __slots__ = ("user_id", "email", "role", "owner_id", "company_id")

    def __init__(
        self,
        user_id: int,
        email: str,
        role: str,
        owner_id: int,
        company_id: Optional[int] = None,
    ) -> None:
        self.user_id = user_id
        self.email = email
        self.role = role
        self.owner_id = owner_id
        self.company_id = company_id

    def __repr__(self) -> str:
        return (
            f"CurrentUser(user_id={self.user_id}, role='{self.role}', "
            f"owner_id={self.owner_id}, company_id={self.company_id})"
        )


def _extract_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> str:
    """Extract the Bearer token from the Authorization header."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


async def get_current_user(
    token: str = Depends(_extract_token),
) -> CurrentUser:
    """
    Validate the access token via auth-service and return a
    ``CurrentUser`` context object.

    Raises:
        HTTPException 401 if the token is invalid.
        HTTPException 503 if auth-service is unreachable.
    """
    try:
        resp = await _auth_client.post(
            f"{AUTH_SERVICE_URL}/api/v1/auth/verify",
            json={"access_token": token},
        )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service is unavailable",
        )

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token verification failed",
        )

    data: dict = resp.json()

    if not data.get("valid"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=data.get("message", "Invalid token"),
        )

    return CurrentUser(
        user_id=data["user_id"],
        email=data.get("email", ""),
        role=data.get("role", ""),
        owner_id=data["owner_id"],
        company_id=data.get("company_id"),
    )


def require_role(*allowed_roles: str):
    """
    Dependency factory that enforces role-based access control.

    Usage::

        @router.get("/admin", dependencies=[Depends(require_role("owner", "admin"))])
        async def admin_only(): ...
    """

    async def _checker(
        current_user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' is not permitted",
            )
        return current_user

    return _checker
