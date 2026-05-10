import base64
import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException, status

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import auth as shared_auth  # noqa: E402


def _encode_segment(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _token(exp: int | None = None) -> str:
    payload = {"sub": "123", "role": "owner"}
    if exp is not None:
        payload["exp"] = exp
    return f"{_encode_segment({'alg': 'none'})}.{_encode_segment(payload)}.sig"


def _verified_user() -> dict:
    return {
        "valid": True,
        "user_id": 123,
        "email": "owner@example.com",
        "role": "owner",
        "owner_id": 123,
        "company_id": 456,
    }


@pytest.mark.asyncio
async def test_auth_verify_cache_reuses_successful_result(monkeypatch) -> None:
    monkeypatch.setattr(shared_auth.settings, "auth_verify_cache_ttl_seconds", 30)
    calls = 0

    async def fake_post(self, url, json):  # noqa: ANN001, ARG001
        nonlocal calls
        calls += 1
        return httpx.Response(status.HTTP_200_OK, json=_verified_user())

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    get_current_user, _, _, _ = shared_auth.create_auth_dependencies(
        "http://auth-service",
        "http://user-db-access-service",
    )
    token = _token(exp=int(time.time()) + 300)

    first = await get_current_user(token)
    second = await get_current_user(token)

    assert calls == 1
    assert first.user_id == 123
    assert second.user_id == 123


@pytest.mark.asyncio
async def test_auth_verify_cache_does_not_store_expired_tokens(monkeypatch) -> None:
    monkeypatch.setattr(shared_auth.settings, "auth_verify_cache_ttl_seconds", 30)
    calls = 0

    async def fake_post(self, url, json):  # noqa: ANN001, ARG001
        nonlocal calls
        calls += 1
        return httpx.Response(status.HTTP_200_OK, json=_verified_user())

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    get_current_user, _, _, _ = shared_auth.create_auth_dependencies(
        "http://auth-service",
        "http://user-db-access-service",
    )
    token = _token(exp=int(time.time()) - 1)

    await get_current_user(token)
    await get_current_user(token)

    assert calls == 2


@pytest.mark.asyncio
async def test_auth_verify_rate_limit_is_reported_as_unavailable(monkeypatch) -> None:
    async def fake_post(self, url, json):  # noqa: ANN001, ARG001
        return httpx.Response(status.HTTP_429_TOO_MANY_REQUESTS, json={})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    get_current_user, _, _, _ = shared_auth.create_auth_dependencies(
        "http://auth-service",
        "http://user-db-access-service",
    )

    with pytest.raises(HTTPException) as exc_info:
        await get_current_user(_token(exp=int(time.time()) + 300))

    assert exc_info.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
