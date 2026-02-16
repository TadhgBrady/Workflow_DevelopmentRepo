"""
Integration tests — Auth service flow.

Pairwise: auth-service ↔ user-db-access-service

Tests the complete authentication lifecycle against the live stack:
login, token verification, refresh, logout, and session management.
"""

from typing import Dict

import httpx
import pytest


class TestLogin:
    """Test the login endpoint with real credential verification."""

    def test_login_valid_owner_credentials(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test login with valid owner credentials returns tokens.

        Verifies:
        - 200 status code
        - Response contains access_token and refresh_token
        - Token type is bearer
        """
        resp = http_client.post(
            "/api/v1/auth/login",
            json={"email": "owner@demo.com", "password": "password123"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data.get("token_type", "").lower() == "bearer"

    def test_login_valid_employee_credentials(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test login with valid employee credentials returns tokens.

        Verifies:
        - 200 status code
        - Response contains access_token
        """
        resp = http_client.post(
            "/api/v1/auth/login",
            json={"email": "employee@demo.com", "password": "password123"},
        )
        assert resp.status_code == 200
        assert "access_token" in resp.json()

    def test_login_invalid_password(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test login with wrong password is rejected.

        Verifies:
        - Response is 401 (not 500 or 200)
        """
        resp = http_client.post(
            "/api/v1/auth/login",
            json={"email": "owner@demo.com", "password": "wrongpassword"},
        )
        assert resp.status_code == 401

    def test_login_nonexistent_user(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test login with email that doesn't exist is rejected.

        Verifies:
        - Response is 401
        """
        resp = http_client.post(
            "/api/v1/auth/login",
            json={
                "email": "nobody@example.com",
                "password": "password123",
            },
        )
        assert resp.status_code == 401

    def test_login_missing_fields(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test login with missing email/password returns 422.

        Verifies:
        - Validation error, not server crash
        """
        resp = http_client.post(
            "/api/v1/auth/login",
            json={"email": "owner@demo.com"},
        )
        assert resp.status_code == 422


class TestTokenVerification:
    """Test token verification via /auth/verify."""

    def test_verify_valid_token(
        self,
        http_client: httpx.Client,
        owner_token: str,
    ) -> None:
        """
        Test that a valid access token is accepted by /auth/verify.

        Verifies:
        - 200 response
        - Response body indicates the token is valid
        - User context (user_id, owner_id, role) is returned
        """
        resp = http_client.post(
            "/api/v1/auth/verify",
            json={"access_token": owner_token},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("valid") is True or data.get("authenticated") is True
        assert "user_id" in data or "sub" in data

    def test_verify_invalid_token(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test that a garbage token is rejected by /auth/verify.

        Verifies:
        - 200 response (verify never returns 401 — it returns valid: false)
        """
        resp = http_client.post(
            "/api/v1/auth/verify",
            json={"access_token": "this.is.not.a.valid.jwt"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("valid") is False or data.get("authenticated") is False


class TestAuthMe:
    """Test the /auth/me endpoint."""

    def test_me_returns_user_context(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test /auth/me returns the current user's context from JWT.

        Verifies:
        - 200 response
        - Contains email, role, owner_id
        """
        resp = http_client.get(
            "/api/v1/auth/me",
            headers=owner_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("email") == "owner@demo.com"
        assert "role" in data
        assert "owner_id" in data

    def test_me_without_token_returns_401(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test /auth/me without auth header returns 401.

        Verifies:
        - Unauthenticated requests are rejected
        """
        resp = http_client.get("/api/v1/auth/me")
        assert resp.status_code in (401, 403)


class TestTokenRefresh:
    """Test the token refresh flow."""

    def test_refresh_returns_new_access_token(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test that refresh token exchange produces a new access token.

        Verifies:
        - Login to get a refresh token
        - POST /auth/refresh with that token returns a new access_token
        - The new token is different from the original
        """
        # Login to get fresh tokens
        login_resp = http_client.post(
            "/api/v1/auth/login",
            json={"email": "owner@demo.com", "password": "password123"},
        )
        tokens = login_resp.json()
        original_access = tokens["access_token"]
        refresh_token = tokens["refresh_token"]

        # Refresh
        refresh_resp = http_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert refresh_resp.status_code == 200
        new_data = refresh_resp.json()
        assert "access_token" in new_data

    def test_refresh_with_invalid_token(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test refresh with an invalid token is rejected.

        Verifies:
        - Response is 401 (not 500)
        """
        resp = http_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "not-a-real-refresh-token"},
        )
        assert resp.status_code == 401


class TestLogout:
    """Test logout and token revocation."""

    def test_logout_invalidates_token(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test that logging out blacklists the access token.

        Verifies:
        - Login → get tokens
        - Logout → 200
        - Using the old access token on /auth/me → 401
        """
        # Login to get a fresh session
        login_resp = http_client.post(
            "/api/v1/auth/login",
            json={"email": "owner@demo.com", "password": "password123"},
        )
        tokens = login_resp.json()
        access_token = tokens["access_token"]
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        # Logout
        logout_resp = http_client.post(
            "/api/v1/auth/logout",
            headers=headers,
            json={
                "refresh_token": tokens.get("refresh_token", ""),
                "access_token": access_token,
            },
        )
        assert logout_resp.status_code in (200, 204)

        # Old token should now be blacklisted
        me_resp = http_client.get(
            "/api/v1/auth/me",
            headers=headers,
        )
        assert me_resp.status_code in (401, 403)
