"""
Unit tests for Auth Service.

Covers token creation, decoding, refresh-token persistence,
revocation, blacklisting, and all API endpoints.

Test classes are grouped by functional area to keep the file
navigable and to satisfy ``pytest -v`` output expectations.
"""

import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.crud.auth import (
    blacklist_access_token,
    cleanup_expired_tokens,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_token,
    is_token_blacklisted,
    revoke_all_user_tokens,
    revoke_refresh_token,
    store_refresh_token,
    verify_refresh_token,
)
from app.models.auth import RefreshToken, TokenBlacklist


# ==============================================================================
# Token Hashing
# ==============================================================================

class TestTokenHashing:
    """Tests for the SHA-256 hashing utility."""

    def test_hash_is_deterministic(self) -> None:
        """Same input must always produce the same hash."""
        token = "test-token-value"
        assert hash_token(token) == hash_token(token)

    def test_hash_differs_for_different_inputs(self) -> None:
        """Different inputs must produce different hashes."""
        assert hash_token("token-a") != hash_token("token-b")

    def test_hash_length_is_64_hex_chars(self) -> None:
        """SHA-256 hex digest is always 64 characters."""
        assert len(hash_token("anything")) == 64


# ==============================================================================
# Access Token Creation / Decoding
# ==============================================================================

class TestAccessToken:
    """Tests for JWT access token creation and decoding."""

    def test_create_access_token_returns_three_values(self) -> None:
        """``create_access_token`` must return (jwt, jti, expiry)."""
        token, jti, expires = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1,
        )
        assert isinstance(token, str)
        assert len(jti) == 32  # uuid4 hex
        assert isinstance(expires, datetime)

    def test_decode_valid_token_returns_payload(self) -> None:
        """A freshly created token must decode successfully."""
        token, _jti, _ = create_access_token(
            user_id=42, email="user@test.com", role="employee", owner_id=1,
        )
        payload = decode_access_token(token)

        assert payload is not None
        assert payload.sub == "42"
        assert payload.email == "user@test.com"
        assert payload.role == "employee"
        assert payload.owner_id == 1
        assert payload.token_type == "access"

    def test_decode_invalid_token_returns_none(self) -> None:
        """Garbage input must not crash — just return None."""
        assert decode_access_token("not.a.jwt") is None

    def test_decode_expired_token_returns_none(self) -> None:
        """An expired token must return None."""
        token, _, _ = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1,
            expires_delta=timedelta(seconds=-1),
        )
        assert decode_access_token(token) is None

    def test_custom_expiry_is_honoured(self) -> None:
        """A custom ``expires_delta`` should be reflected in the payload."""
        delta = timedelta(hours=2)
        token, _, expires = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1,
            expires_delta=delta,
        )
        # Allow a 5-second tolerance
        expected = datetime.utcnow() + delta
        assert abs((expires - expected).total_seconds()) < 5


# ==============================================================================
# Refresh Token Creation
# ==============================================================================

class TestRefreshToken:
    """Tests for opaque refresh-token generation."""

    def test_creates_non_empty_string(self) -> None:
        """Refresh tokens must not be empty."""
        token = create_refresh_token()
        assert isinstance(token, str)
        assert len(token) > 0

    def test_tokens_are_unique(self) -> None:
        """Two successive calls must produce different values."""
        assert create_refresh_token() != create_refresh_token()


# ==============================================================================
# Refresh Token Persistence
# ==============================================================================

class TestRefreshTokenStorage:
    """Tests for storing and verifying refresh tokens in the DB."""

    def test_store_refresh_token(
        self, db_session: Session, sample_user: dict,
    ) -> None:
        """A stored token should be retrievable from the DB."""
        raw = create_refresh_token()
        row = store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=raw,
            device_info="unit-test",
            ip_address="127.0.0.1",
        )

        assert row.id is not None
        assert row.user_id == sample_user["id"]
        assert row.token_hash == hash_token(raw)
        assert row.is_revoked is False

    def test_verify_valid_refresh_token(
        self, db_session: Session, stored_refresh_token,
    ) -> None:
        """``verify_refresh_token`` should return the DB row for a valid token."""
        raw_token, db_row = stored_refresh_token
        verified = verify_refresh_token(db_session, raw_token)

        assert verified is not None
        assert verified.id == db_row.id

    def test_verify_unknown_token_returns_none(
        self, db_session: Session,
    ) -> None:
        """An unknown token must return None."""
        assert verify_refresh_token(db_session, "does-not-exist") is None

    def test_verify_revoked_token_returns_none(
        self, db_session: Session, stored_refresh_token,
    ) -> None:
        """A revoked token must return None."""
        raw_token, db_row = stored_refresh_token
        db_row.is_revoked = True
        db_session.commit()

        assert verify_refresh_token(db_session, raw_token) is None

    def test_verify_expired_token_returns_none_and_revokes(
        self, db_session: Session, sample_user: dict,
    ) -> None:
        """An expired token must return None and be auto-revoked."""
        raw = create_refresh_token()
        row = store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=raw,
            expires_days=0,  # Expires immediately
        )
        # Force expiry into the past
        row.expires_at = datetime.utcnow() - timedelta(seconds=10)
        db_session.commit()

        assert verify_refresh_token(db_session, raw) is None

        # Row should now be marked as revoked
        db_session.refresh(row)
        assert row.is_revoked is True


# ==============================================================================
# Revocation
# ==============================================================================

class TestRevocation:
    """Tests for single-session and all-session revocation."""

    def test_revoke_single_token(
        self, db_session: Session, stored_refresh_token,
    ) -> None:
        """Revoking a single token should return True."""
        raw_token, _ = stored_refresh_token
        assert revoke_refresh_token(db_session, raw_token) is True

    def test_revoke_unknown_token_returns_false(
        self, db_session: Session,
    ) -> None:
        """Revoking an unknown token should return False."""
        assert revoke_refresh_token(db_session, "nope") is False

    def test_revoke_all_user_tokens(
        self, db_session: Session, sample_user: dict,
    ) -> None:
        """``revoke_all_user_tokens`` should revoke every active token."""
        # Store three tokens
        for _ in range(3):
            store_refresh_token(
                db=db_session,
                user_id=sample_user["id"],
                owner_id=sample_user["owner_id"],
                raw_token=create_refresh_token(),
            )

        count = revoke_all_user_tokens(db_session, sample_user["id"])
        assert count == 3

    def test_revoke_all_is_idempotent(
        self, db_session: Session, sample_user: dict,
    ) -> None:
        """Calling ``revoke_all`` twice should not error; second call returns 0."""
        store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=create_refresh_token(),
        )
        revoke_all_user_tokens(db_session, sample_user["id"])
        assert revoke_all_user_tokens(db_session, sample_user["id"]) == 0


# ==============================================================================
# Access Token Blacklist
# ==============================================================================

class TestBlacklist:
    """Tests for access-token JTI blacklisting."""

    def test_blacklist_then_check(self, db_session: Session) -> None:
        """A blacklisted JTI should be detectable."""
        jti = "abc123"
        blacklist_access_token(
            db=db_session,
            jti=jti,
            user_id=1,
            expires_at=datetime.utcnow() + timedelta(hours=1),
        )
        assert is_token_blacklisted(db_session, jti) is True

    def test_non_blacklisted_jti(self, db_session: Session) -> None:
        """A random JTI should not be blacklisted."""
        assert is_token_blacklisted(db_session, "not-in-list") is False


# ==============================================================================
# Cleanup
# ==============================================================================

class TestCleanup:
    """Tests for the expired-token cleanup routine."""

    def test_cleanup_removes_expired_rows(
        self, db_session: Session, sample_user: dict,
    ) -> None:
        """Expired tokens should be pruned."""
        # Create an already-expired refresh token
        raw = create_refresh_token()
        row = store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=raw,
        )
        row.expires_at = datetime.utcnow() - timedelta(days=1)
        db_session.commit()

        # Create an expired blacklist entry
        blacklist_access_token(
            db=db_session,
            jti="old-jti",
            user_id=sample_user["id"],
            expires_at=datetime.utcnow() - timedelta(days=1),
        )

        result = cleanup_expired_tokens(db_session)
        assert result["refresh_tokens_deleted"] >= 1
        assert result["blacklist_entries_deleted"] >= 1

    def test_cleanup_preserves_active_tokens(
        self, db_session: Session, stored_refresh_token,
    ) -> None:
        """Non-expired tokens should survive cleanup."""
        result = cleanup_expired_tokens(db_session)
        assert result["refresh_tokens_deleted"] == 0


# ==============================================================================
# API Endpoint Tests
# ==============================================================================

class TestHealthEndpoint:
    """Tests for the health check endpoint."""

    def test_health_returns_200(self, client: TestClient) -> None:
        """GET /api/v1/health should return 200."""
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "auth-service"


class TestVerifyEndpoint:
    """Tests for the POST /api/v1/auth/verify endpoint."""

    def test_verify_valid_token(
        self, client: TestClient, access_token_for_owner,
    ) -> None:
        """A valid access token should be verified successfully."""
        token, _jti, _ = access_token_for_owner
        response = client.post(
            "/api/v1/auth/verify",
            json={"access_token": token},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is True
        assert data["user_id"] == 1
        assert data["role"] == "owner"

    def test_verify_invalid_token(self, client: TestClient) -> None:
        """An invalid token should return valid=False."""
        response = client.post(
            "/api/v1/auth/verify",
            json={"access_token": "garbage.token.here"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is False

    def test_verify_blacklisted_token(
        self, client: TestClient, db_session: Session, access_token_for_owner,
    ) -> None:
        """A blacklisted token should return valid=False."""
        token, jti, expires = access_token_for_owner
        blacklist_access_token(
            db=db_session, jti=jti, user_id=1, expires_at=expires,
        )
        response = client.post(
            "/api/v1/auth/verify",
            json={"access_token": token},
        )
        data = response.json()
        assert data["valid"] is False
        assert "revoked" in data["message"].lower()


class TestRefreshEndpoint:
    """Tests for the POST /api/v1/auth/refresh endpoint."""

    def test_refresh_with_valid_token(
        self, client: TestClient, stored_refresh_token,
    ) -> None:
        """A valid refresh token should return a new access token."""
        raw_token, _ = stored_refresh_token
        response = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": raw_token},
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    def test_refresh_with_invalid_token(self, client: TestClient) -> None:
        """An unknown refresh token should return 401."""
        response = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "not-a-real-token"},
        )
        assert response.status_code == 401


class TestLogoutEndpoint:
    """Tests for the POST /api/v1/auth/logout endpoint."""

    def test_logout_revokes_refresh_token(
        self, client: TestClient, stored_refresh_token,
    ) -> None:
        """Logout should revoke the refresh token."""
        raw_token, _ = stored_refresh_token
        response = client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": raw_token},
        )
        assert response.status_code == 204

        # Trying to refresh should now fail
        refresh_resp = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": raw_token},
        )
        assert refresh_resp.status_code == 401

    def test_logout_with_unknown_token_returns_401(
        self, client: TestClient,
    ) -> None:
        """Logging out with a bad token should return 401."""
        response = client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": "does-not-exist"},
        )
        assert response.status_code == 401


class TestMeEndpoint:
    """Tests for the GET /api/v1/auth/me endpoint."""

    def test_me_with_valid_token(
        self, client: TestClient, access_token_for_owner,
    ) -> None:
        """An authenticated request should return user context."""
        token, _, _ = access_token_for_owner
        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is True
        assert data["user_id"] == 1

    def test_me_without_token_returns_401(self, client: TestClient) -> None:
        """A request without a token should return 401."""
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401


class TestRevokeAllEndpoint:
    """Tests for the POST /api/v1/auth/revoke-all endpoint."""

    def test_owner_can_revoke_all(
        self,
        client: TestClient,
        db_session: Session,
        access_token_for_owner,
        sample_user: dict,
    ) -> None:
        """An owner should be able to revoke all their sessions."""
        # Create a few tokens
        for _ in range(2):
            store_refresh_token(
                db=db_session,
                user_id=sample_user["id"],
                owner_id=sample_user["owner_id"],
                raw_token=create_refresh_token(),
            )

        token, _, _ = access_token_for_owner
        response = client.post(
            "/api/v1/auth/revoke-all",
            json={"user_id": sample_user["id"]},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["revoked_count"] >= 2

    def test_employee_cannot_revoke_others(
        self,
        client: TestClient,
        access_token_for_employee,
    ) -> None:
        """An employee should NOT be able to revoke another user's sessions."""
        token, _, _ = access_token_for_employee
        response = client.post(
            "/api/v1/auth/revoke-all",
            json={"user_id": 999},  # Not their own ID
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403
