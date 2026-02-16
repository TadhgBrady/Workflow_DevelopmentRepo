"""
Integration test fixtures.

Provides shared fixtures for all integration tests that run against the
live Docker Compose stack. Tests hit real services through NGINX — no mocks.

Industry-standard patterns applied:
    - Retry with exponential backoff for rate-limited requests (HTTP 429)
    - Session-scoped HTTP client for connection reuse
    - Small inter-request delays to avoid overwhelming rate limiters
    - Role-based fixtures: owner, employee, admin, superadmin
    - Clean test data teardown via try/finally patterns

Requirements:
    - Full stack running via: docker compose -f docker-compose.yml -f ci/docker-compose.ci.yml up -d
    - All services healthy before tests start
    - Demo seed data loaded (owner@demo.com / password123)
"""

import os
import time
import functools
from typing import Generator, Dict, Any, Optional

import httpx
import pytest


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_URL = os.getenv("INTEGRATION_BASE_URL", "http://nginx-gateway")
"""
Base URL for all integration test requests.
- In CI (docker-compose network): http://nginx-gateway
- Running locally against docker-compose: http://localhost
"""

OWNER_EMAIL = "owner@demo.com"
OWNER_PASSWORD = "password123"
EMPLOYEE_EMAIL = "employee@demo.com"
EMPLOYEE_PASSWORD = "password123"
ADMIN_EMAIL = "admin@demo.com"
ADMIN_PASSWORD = "password123"
SUPERADMIN_EMAIL = "superadmin@system.local"
SUPERADMIN_PASSWORD = "SuperAdmin123!"

REQUEST_TIMEOUT = 15.0  # seconds — generous for CI cold starts

# Retry configuration for rate-limited requests
MAX_RETRIES = 3
RETRY_BACKOFF_BASE = 1.0  # seconds — exponential backoff base
INTER_REQUEST_DELAY = 0.15  # seconds — small delay between requests


# ---------------------------------------------------------------------------
# Retry-aware HTTP transport
# ---------------------------------------------------------------------------

class RetryTransport(httpx.BaseTransport):
    """
    HTTP transport with automatic retry on 429 (Too Many Requests).

    Implements exponential backoff: 1s, 2s, 4s between retries.
    Also adds a small inter-request delay to proactively avoid rate limits.

    Industry standard: Circuit breaker pattern for transient failures.
    """

    def __init__(self, transport: httpx.BaseTransport):
        self._transport = transport

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        # Small delay between requests to avoid rate limiter bursts
        time.sleep(INTER_REQUEST_DELAY)

        for attempt in range(MAX_RETRIES + 1):
            response = self._transport.handle_request(request)
            if response.status_code != 429:
                return response

            if attempt < MAX_RETRIES:
                backoff = RETRY_BACKOFF_BASE * (2 ** attempt)
                time.sleep(backoff)

        return response  # Return the 429 if all retries exhausted

    def close(self) -> None:
        self._transport.close()


# ---------------------------------------------------------------------------
# HTTP client fixture
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def http_client() -> Generator[httpx.Client, None, None]:
    """
    Session-scoped HTTP client with retry-on-429 transport.

    Reuses TCP connections across all tests in the session for performance.
    Automatically retries rate-limited requests with exponential backoff.
    """
    transport = RetryTransport(
        httpx.HTTPTransport(retries=2)
    )
    with httpx.Client(
        base_url=BASE_URL,
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
        transport=transport,
    ) as client:
        yield client


# ---------------------------------------------------------------------------
# Auth token fixtures
# ---------------------------------------------------------------------------

def _login(client: httpx.Client, email: str, password: str) -> Dict[str, Any]:
    """
    Log in via the auth service and return the token payload.

    Returns:
        Dict with 'access_token' and 'refresh_token' keys.

    Raises:
        AssertionError: If login fails.
    """
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, (
        f"Login failed for {email}: {resp.status_code} — {resp.text}"
    )
    data = resp.json()
    assert "access_token" in data, f"No access_token in response: {data}"
    return data


@pytest.fixture(scope="session")
def owner_tokens(http_client: httpx.Client) -> Dict[str, str]:
    """Session-scoped owner login tokens."""
    return _login(http_client, OWNER_EMAIL, OWNER_PASSWORD)


@pytest.fixture(scope="session")
def owner_token(owner_tokens: Dict[str, str]) -> str:
    """Owner's JWT access token string."""
    return owner_tokens["access_token"]


@pytest.fixture(scope="session")
def owner_headers(owner_token: str) -> Dict[str, str]:
    """Authorization headers for the owner user."""
    return {
        "Authorization": f"Bearer {owner_token}",
        "Content-Type": "application/json",
    }


@pytest.fixture(scope="session")
def employee_tokens(http_client: httpx.Client) -> Dict[str, str]:
    """Session-scoped employee login tokens."""
    return _login(http_client, EMPLOYEE_EMAIL, EMPLOYEE_PASSWORD)


@pytest.fixture(scope="session")
def employee_token(employee_tokens: Dict[str, str]) -> str:
    """Employee's JWT access token string."""
    return employee_tokens["access_token"]


@pytest.fixture(scope="session")
def employee_headers(employee_token: str) -> Dict[str, str]:
    """Authorization headers for the employee user."""
    return {
        "Authorization": f"Bearer {employee_token}",
        "Content-Type": "application/json",
    }


@pytest.fixture(scope="session")
def admin_tokens(http_client: httpx.Client) -> Dict[str, str]:
    """Session-scoped admin login tokens."""
    return _login(http_client, ADMIN_EMAIL, ADMIN_PASSWORD)


@pytest.fixture(scope="session")
def admin_token(admin_tokens: Dict[str, str]) -> str:
    """Admin's JWT access token string."""
    return admin_tokens["access_token"]


@pytest.fixture(scope="session")
def admin_headers(admin_token: str) -> Dict[str, str]:
    """Authorization headers for the admin user."""
    return {
        "Authorization": f"Bearer {admin_token}",
        "Content-Type": "application/json",
    }


@pytest.fixture(scope="session")
def superadmin_tokens(http_client: httpx.Client) -> Dict[str, str]:
    """Session-scoped superadmin login tokens."""
    return _login(http_client, SUPERADMIN_EMAIL, SUPERADMIN_PASSWORD)


@pytest.fixture(scope="session")
def superadmin_token(superadmin_tokens: Dict[str, str]) -> str:
    """Superadmin's JWT access token string."""
    return superadmin_tokens["access_token"]


@pytest.fixture(scope="session")
def superadmin_headers(superadmin_token: str) -> Dict[str, str]:
    """Authorization headers for the superadmin user."""
    return {
        "Authorization": f"Bearer {superadmin_token}",
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# Health check — fail fast if stack isn't up
# ---------------------------------------------------------------------------

def pytest_configure(config):
    """
    Verify the stack is reachable before running any tests.

    Called by pytest during collection — if NGINX doesn't respond,
    all tests in this directory will be skipped with a clear message.
    """
    try:
        resp = httpx.get(
            f"{BASE_URL}/health",
            timeout=5.0,
        )
        if resp.status_code != 200:
            pytest.exit(
                f"Stack health check failed: {resp.status_code}. "
                "Is docker-compose up?",
                returncode=1,
            )
    except httpx.ConnectError:
        pytest.exit(
            f"Cannot connect to {BASE_URL}. "
            "Start the stack with: docker compose up -d",
            returncode=1,
        )
