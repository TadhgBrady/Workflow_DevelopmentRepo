"""
Unit tests for Auth Service.

Covers token creation, decoding, refresh-token persistence,
revocation, blacklisting, and all API endpoints.

Sync functions (hashing, JWT creation) tested synchronously.
Async functions (DB persistence, revocation) tested with async fixtures.
"""

from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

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
# Token Hashing  (sync — no DB required)
# ==============================================================================


class TestTokenHashing:
    """Verify SHA-256 token hashing utility."""

    def test_hash_is_deterministic(self) -> None:
        token = "test-token-value"
        assert hash_token(token) == hash_token(token)

    def test_hash_differs_for_different_inputs(self) -> None:
        assert hash_token("token-a") != hash_token("token-b")

    def test_hash_length_is_64_hex_chars(self) -> None:
        assert len(hash_token("anything")) == 64


# ==============================================================================
# Access Token Creation / Decoding  (sync)
# ==============================================================================


class TestAccessToken:
    """Verify JWT access token creation and decoding."""

    def test_create_access_token_returns_three_values(self) -> None:
        token, jti, expires = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1
        )
        assert isinstance(token, str)
        assert len(jti) == 32
        assert isinstance(expires, datetime)

    def test_decode_valid_token_returns_payload(self) -> None:
        token, _, _ = create_access_token(
            user_id=42, email="user@test.com", role="employee", owner_id=1
        )
        payload = decode_access_token(token)
        assert payload is not None
        assert payload.sub == "42"
        assert payload.email == "user@test.com"
        assert payload.role == "employee"
        assert payload.owner_id == 1

    def test_decode_invalid_token_returns_none(self) -> None:
        assert decode_access_token("not.a.jwt") is None

    def test_decode_expired_token_returns_none(self) -> None:
        token, _, _ = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1,
            expires_delta=timedelta(seconds=-1),
        )
        assert decode_access_token(token) is None

    def test_custom_expiry_is_honoured(self) -> None:
        delta = timedelta(hours=2)
        _, _, expires = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1,
            expires_delta=delta,
        )
        expected = datetime.utcnow() + delta
        assert abs((expires - expected).total_seconds()) < 5


# ==============================================================================
# Refresh Token Creation  (sync)
# ==============================================================================


class TestRefreshToken:
    """Verify opaque refresh token generation."""

    def test_creates_non_empty_string(self) -> None:
        token = create_refresh_token()
        assert isinstance(token, str) and len(token) > 0

    def test_tokens_are_unique(self) -> None:
        assert create_refresh_token() != create_refresh_token()


# ==============================================================================
# Refresh Token Persistence  (async)
# ==============================================================================


class TestRefreshTokenStorage:
    """Verify async refresh-token storage and verification."""

    async def test_store_refresh_token(
        self, db_session: AsyncSession, sample_user: dict
    ) -> None:
        raw = create_refresh_token()
        row = await store_refresh_token(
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

    async def test_verify_valid_refresh_token(
        self, db_session: AsyncSession, stored_refresh_token: tuple
    ) -> None:
        raw_token, db_row = stored_refresh_token
        verified = await verify_refresh_token(db_session, raw_token)
        assert verified is not None
        assert verified.id == db_row.id

    async def test_verify_unknown_token_returns_none(
        self, db_session: AsyncSession
    ) -> None:
        assert await verify_refresh_token(db_session, "does-not-exist") is None

    async def test_verify_revoked_token_returns_none(
        self, db_session: AsyncSession, stored_refresh_token: tuple
    ) -> None:
        raw_token, db_row = stored_refresh_token
        db_row.is_revoked = True
        await db_session.commit()
        assert await verify_refresh_token(db_session, raw_token) is None

    async def test_verify_expired_token_returns_none_and_revokes(
        self, db_session: AsyncSession, sample_user: dict
    ) -> None:
        raw = create_refresh_token()
        row = await store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=raw,
            expires_days=0,
        )
        row.expires_at = datetime.utcnow() - timedelta(seconds=10)
        await db_session.commit()

        assert await verify_refresh_token(db_session, raw) is None
        await db_session.refresh(row)
        assert row.is_revoked is True


# ==============================================================================
# Revocation  (async)
# ==============================================================================


class TestRevocation:
    """Verify single-token and bulk revocation."""

    async def test_revoke_single_token(
        self, db_session: AsyncSession, stored_refresh_token: tuple
    ) -> None:
        raw_token, _ = stored_refresh_token
        assert await revoke_refresh_token(db_session, raw_token) is True

    async def test_revoke_unknown_token_returns_false(
        self, db_session: AsyncSession
    ) -> None:
        assert await revoke_refresh_token(db_session, "nope") is False

    async def test_revoke_all_user_tokens(
        self, db_session: AsyncSession, sample_user: dict
    ) -> None:
        for _ in range(3):
            await store_refresh_token(
                db=db_session,
                user_id=sample_user["id"],
                owner_id=sample_user["owner_id"],
                raw_token=create_refresh_token(),
            )
        count = await revoke_all_user_tokens(db_session, sample_user["id"])
        assert count == 3

    async def test_revoke_all_is_idempotent(
        self, db_session: AsyncSession, sample_user: dict
    ) -> None:
        await store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=create_refresh_token(),
        )
        await revoke_all_user_tokens(db_session, sample_user["id"])
        assert await revoke_all_user_tokens(db_session, sample_user["id"]) == 0


# ==============================================================================
# Access Token Blacklist  (async, Redis mocked)
# ==============================================================================


class TestBlacklist:
    """Verify access-token blacklisting via DB (Redis is mocked out)."""

    async def test_blacklist_then_check(self, db_session: AsyncSession) -> None:
        jti = "abc123"
        await blacklist_access_token(
            db=db_session,
            jti=jti,
            user_id=1,
            expires_at=datetime.utcnow() + timedelta(hours=1),
        )
        assert await is_token_blacklisted(jti, db_session) is True

    async def test_non_blacklisted_jti(self, db_session: AsyncSession) -> None:
        assert await is_token_blacklisted("not-in-list", db_session) is False


# ==============================================================================
# Cleanup  (async)
# ==============================================================================


class TestCleanup:
    """Verify expired token cleanup."""

    async def test_cleanup_removes_expired_rows(
        self, db_session: AsyncSession, sample_user: dict
    ) -> None:
        raw = create_refresh_token()
        row = await store_refresh_token(
            db=db_session,
            user_id=sample_user["id"],
            owner_id=sample_user["owner_id"],
            raw_token=raw,
        )
        row.expires_at = datetime.utcnow() - timedelta(days=1)
        await db_session.commit()

        await blacklist_access_token(
            db=db_session,
            jti="old-jti",
            user_id=sample_user["id"],
            expires_at=datetime.utcnow() - timedelta(days=1),
        )

        result = await cleanup_expired_tokens(db_session)
        assert result["refresh_tokens_deleted"] >= 1
        assert result["blacklist_entries_deleted"] >= 1

    async def test_cleanup_preserves_active_tokens(
        self, db_session: AsyncSession, stored_refresh_token: tuple
    ) -> None:
        result = await cleanup_expired_tokens(db_session)
        assert result["refresh_tokens_deleted"] == 0


# ==============================================================================
# API Endpoint Tests
# ==============================================================================


class TestHealthEndpoint:
    async def test_health_returns_200(self, client: AsyncClient) -> None:
        response = await client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "auth-service"


class TestVerifyEndpoint:
    async def test_verify_valid_token(
        self, client: AsyncClient, access_token_for_owner: tuple
    ) -> None:
        token, _, _ = access_token_for_owner
        response = await client.post(
            "/api/v1/auth/verify", json={"access_token": token}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is True
        assert data["user_id"] == 1
        assert data["role"] == "owner"

    async def test_verify_invalid_token(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/auth/verify",
            json={"access_token": "garbage.token.here"},
        )
        assert response.status_code == 200
        assert response.json()["valid"] is False

    async def test_verify_blacklisted_token(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        access_token_for_owner: tuple,
    ) -> None:
        token, jti, expires = access_token_for_owner
        await blacklist_access_token(
            db=db_session, jti=jti, user_id=1, expires_at=expires
        )
        response = await client.post(
            "/api/v1/auth/verify", json={"access_token": token}
        )
        data = response.json()
        assert data["valid"] is False
        assert "revoked" in data["message"].lower()


class TestRefreshEndpoint:
    async def test_refresh_with_valid_token(
        self, client: AsyncClient, stored_refresh_token: tuple
    ) -> None:
        raw_token, _ = stored_refresh_token
        response = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": raw_token}
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    async def test_refresh_with_invalid_token(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "not-a-real-token"},
        )
        assert response.status_code == 401


class TestLogoutEndpoint:
    async def test_logout_revokes_refresh_token(
        self, client: AsyncClient, stored_refresh_token: tuple
    ) -> None:
        raw_token, _ = stored_refresh_token
        response = await client.post(
            "/api/v1/auth/logout", json={"refresh_token": raw_token}
        )
        assert response.status_code == 204
        # Refreshing with the same token should now fail
        refresh_resp = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": raw_token}
        )
        assert refresh_resp.status_code == 401

    async def test_logout_with_unknown_token_returns_401(
        self, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": "does-not-exist"},
        )
        assert response.status_code == 401


class TestMeEndpoint:
    async def test_me_with_valid_token(
        self, client: AsyncClient, access_token_for_owner: tuple
    ) -> None:
        token, _, _ = access_token_for_owner
        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is True
        assert data["user_id"] == 1

    async def test_me_without_token_returns_401(
        self, client: AsyncClient
    ) -> None:
        response = await client.get("/api/v1/auth/me")
        assert response.status_code == 401


class TestRevokeAllEndpoint:
    async def test_owner_can_revoke_all(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        access_token_for_owner: tuple,
        sample_user: dict,
    ) -> None:
        for _ in range(2):
            await store_refresh_token(
                db=db_session,
                user_id=sample_user["id"],
                owner_id=sample_user["owner_id"],
                raw_token=create_refresh_token(),
            )
        token, _, _ = access_token_for_owner
        response = await client.post(
            "/api/v1/auth/revoke-all",
            json={"user_id": sample_user["id"]},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["revoked_count"] >= 2

    async def test_employee_cannot_revoke_others(
        self, client: AsyncClient, access_token_for_employee: tuple
    ) -> None:
        token, _, _ = access_token_for_employee
        response = await client.post(
            "/api/v1/auth/revoke-all",
            json={"user_id": 999},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403


# ==============================================================================
# Token Security Edge Cases
# ==============================================================================


class TestTokenSecurityEdgeCases:
    """Verify resilience against manipulated/forged tokens."""

    def test_token_with_manipulated_payload_fails(self) -> None:
        token, _, _ = create_access_token(
            user_id=1, email="a@b.com", role="employee", owner_id=1
        )
        parts = token.split(".")
        if len(parts) == 3:
            modified = f"{parts[0]}.{parts[1][:-1]}X.{parts[2]}"
            assert decode_access_token(modified) is None

    def test_token_with_none_signature_fails(self) -> None:
        token, _, _ = create_access_token(
            user_id=1, email="a@b.com", role="owner", owner_id=1
        )
        parts = token.split(".")
        if len(parts) == 3:
            assert decode_access_token(f"{parts[0]}.{parts[1]}.") is None


# ==============================================================================
# Multi-Tenant Token Isolation
# ==============================================================================


class TestMultiTenantTokenIsolation:
    """Verify tokens carry correct tenant context."""

    def test_token_contains_owner_id(self) -> None:
        token, _, _ = create_access_token(
            user_id=5, email="emp@tenant1.com", role="employee", owner_id=100
        )
        payload = decode_access_token(token)
        assert payload is not None
        assert payload.owner_id == 100

    async def test_revoke_all_respects_user_boundaries(
        self, db_session: AsyncSession
    ) -> None:
        t1_raw = create_refresh_token()
        await store_refresh_token(
            db=db_session, user_id=1, owner_id=1, raw_token=t1_raw
        )
        t2_raw = create_refresh_token()
        await store_refresh_token(
            db=db_session, user_id=2, owner_id=2, raw_token=t2_raw
        )

        await revoke_all_user_tokens(db_session, user_id=1)

        assert await verify_refresh_token(db_session, t1_raw) is None
        assert await verify_refresh_token(db_session, t2_raw) is not None


# ==============================================================================
# Login Validation
# ==============================================================================


class TestLoginSecurityMeasures:
    async def test_login_with_empty_email_returns_422(
        self, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "", "password": "anything123"},
        )
        assert response.status_code == 422
