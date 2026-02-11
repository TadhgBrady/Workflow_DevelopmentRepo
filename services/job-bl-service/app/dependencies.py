"""
Auth dependency for the Job Service.

Validates access tokens by calling auth-service /verify.
Provides CurrentUser context for tenant isolation.
"""

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx

import sys
sys.path.append("../../shared")
from common.config import settings


_bearer_scheme = HTTPBearer(auto_error=False)
_auth_client = httpx.AsyncClient(timeout=5.0)
AUTH_SERVICE_URL: str = getattr(settings, "auth_service_url", "http://auth-service:8005")


class CurrentUser:
    """Authenticated user context populated from auth-service /verify."""

    __slots__ = ("user_id", "email", "role", "owner_id", "company_id")

    def __init__(self, user_id: int, email: str, role: str, owner_id: int, company_id: Optional[int] = None) -> None:
        self.user_id = user_id
        self.email = email
        self.role = role
        self.owner_id = owner_id
        self.company_id = company_id

    def __repr__(self) -> str:
        return f"CurrentUser(user_id={self.user_id}, role='{self.role}', owner_id={self.owner_id}, company_id={self.company_id})"


def _extract_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> str:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


async def get_current_user(token: str = Depends(_extract_token)) -> CurrentUser:
    """Validate access token via auth-service."""
    try:
        resp = await _auth_client.post(
            f"{AUTH_SERVICE_URL}/api/v1/auth/verify",
            json={"access_token": token},
        )
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Auth service is unavailable")

    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Token verification failed")

    data = resp.json()
    if not data.get("valid"):
        raise HTTPException(status_code=401, detail=data.get("message", "Invalid token"))

    return CurrentUser(
        user_id=data["user_id"],
        email=data.get("email", ""),
        role=data.get("role", ""),
        owner_id=data["owner_id"],
        company_id=data.get("company_id"),
    )


def require_role(*allowed_roles: str):
    """Dependency factory enforcing role-based access."""
    async def _checker(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail=f"Role '{current_user.role}' is not permitted")
        return current_user
    return _checker
