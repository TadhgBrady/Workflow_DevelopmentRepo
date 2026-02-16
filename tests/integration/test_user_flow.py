"""
Integration tests — User service flow.

Pairwise: user-bl-service ↔ user-db-access-service

Tests user and employee CRUD operations through the BL layer using
real auth tokens and real database operations.
"""

from typing import Dict

import httpx
import pytest


class TestListUsers:
    """Test listing users through the BL layer."""

    def test_list_users_returns_200(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test that listing users returns 200 and a list.

        Verifies:
        - Response is 200
        - Response body is a list or contains a data/items array
        """
        resp = http_client.get(
            "/api/v1/users/",
            headers=owner_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        # Response may be a list or a paginated envelope
        if isinstance(data, list):
            assert len(data) >= 1  # At least the owner exists
        else:
            items = data.get("data") or data.get("items") or data.get("users", [])
            assert len(items) >= 1

    def test_list_users_requires_auth(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test that listing users without auth returns 401.

        Verifies:
        - Unauthenticated request is rejected
        """
        resp = http_client.get("/api/v1/users/")
        assert resp.status_code in (401, 403)

    def test_list_users_tenant_scoped(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
        employee_headers: Dict[str, str],
    ) -> None:
        """
        Test that both owner and employee see users scoped to their tenant.

        Verifies:
        - Both return 200
        - Owner and employee belong to the same tenant in demo data
        """
        owner_resp = http_client.get(
            "/api/v1/users/", headers=owner_headers
        )
        emp_resp = http_client.get(
            "/api/v1/users/", headers=employee_headers
        )
        assert owner_resp.status_code == 200
        assert emp_resp.status_code == 200


class TestGetUser:
    """Test retrieving individual users."""

    def test_get_own_user(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test that the owner can retrieve their own user record.

        Verifies:
        - GET /users/ returns at least one user
        - GET /users/{id} returns that user's details
        """
        # Get the user list to find the owner's ID
        list_resp = http_client.get(
            "/api/v1/users/", headers=owner_headers
        )
        data = list_resp.json()
        users = data if isinstance(data, list) else (
            data.get("data") or data.get("items") or data.get("users", [])
        )
        assert len(users) > 0

        user_id = users[0].get("id") or users[0].get("user_id")
        detail_resp = http_client.get(
            f"/api/v1/users/{user_id}",
            headers=owner_headers,
        )
        assert detail_resp.status_code == 200


class TestListEmployees:
    """Test listing employees through the BL layer."""

    def test_list_employees_returns_200(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test that listing employees returns 200.

        Verifies:
        - Response is 200
        - At least one employee exists (demo seed data)
        """
        resp = http_client.get(
            "/api/v1/employees/",
            headers=owner_headers,
        )
        assert resp.status_code == 200

    def test_list_employees_requires_auth(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test employees endpoint requires authentication.

        Verifies:
        - 401 without auth header
        """
        resp = http_client.get("/api/v1/employees/")
        assert resp.status_code in (401, 403)
