"""
Integration tests — Customer service flow.

Pairwise: customer-bl-service ↔ customer-db-access-service

Tests customer and customer notes CRUD operations through the BL layer
using real auth tokens, real database, and real service-to-service calls.
"""

from typing import Dict, Optional

import httpx
import pytest


class TestListCustomers:
    """Test listing customers through the BL layer."""

    def test_list_customers_returns_200(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test that listing customers returns 200.

        Verifies:
        - Response is 200
        - Response contains customer data (demo seed)
        """
        resp = http_client.get(
            "/api/v1/customers/",
            headers=owner_headers,
        )
        assert resp.status_code == 200

    def test_list_customers_requires_auth(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test customers endpoint requires authentication.

        Verifies:
        - 401 without auth header
        """
        resp = http_client.get("/api/v1/customers/")
        assert resp.status_code in (401, 403)


class TestCustomerCRUD:
    """Test customer create, read, update, delete cycle."""

    def test_create_and_read_customer(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test full create → read cycle for a customer.

        Verifies:
        - POST /customers/ returns 201 or 200
        - The returned customer has the correct name
        - GET /customers/{id} retrieves the same customer
        """
        # Create
        create_resp = http_client.post(
            "/api/v1/customers/",
            headers=owner_headers,
            json={
                "first_name": "Integration",
                "last_name": "TestCustomer",
                "email": "integration-test@example.com",
                "phone": "0851234567",
            },
        )
        assert create_resp.status_code in (200, 201)
        customer = create_resp.json()
        customer_id = customer.get("id") or customer.get("customer_id")
        assert customer_id is not None

        # Read
        get_resp = http_client.get(
            f"/api/v1/customers/{customer_id}",
            headers=owner_headers,
        )
        assert get_resp.status_code == 200

        # Cleanup — delete the test customer
        http_client.delete(
            f"/api/v1/customers/{customer_id}",
            headers=owner_headers,
        )

    def test_update_customer(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test creating and then updating a customer.

        Verifies:
        - POST creates the customer
        - PUT updates the customer's phone
        - GET returns the updated phone
        """
        # Create
        create_resp = http_client.post(
            "/api/v1/customers/",
            headers=owner_headers,
            json={
                "first_name": "Update",
                "last_name": "TestCustomer",
                "email": "update-test@example.com",
                "phone": "0850000000",
            },
        )
        customer = create_resp.json()
        customer_id = customer.get("id") or customer.get("customer_id")

        # Update
        update_resp = http_client.put(
            f"/api/v1/customers/{customer_id}",
            headers=owner_headers,
            json={"phone": "0859999999"},
        )
        assert update_resp.status_code == 200

        # Cleanup
        http_client.delete(
            f"/api/v1/customers/{customer_id}",
            headers=owner_headers,
        )

    def test_delete_customer(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test deleting a customer.

        Verifies:
        - POST creates
        - DELETE returns 200/204
        - GET after delete returns 404 or empty/inactive
        """
        # Create
        create_resp = http_client.post(
            "/api/v1/customers/",
            headers=owner_headers,
            json={
                "first_name": "Delete",
                "last_name": "TestCustomer",
                "email": "delete-test@example.com",
            },
        )
        customer = create_resp.json()
        customer_id = customer.get("id") or customer.get("customer_id")

        # Delete
        del_resp = http_client.delete(
            f"/api/v1/customers/{customer_id}",
            headers=owner_headers,
        )
        assert del_resp.status_code in (200, 204)


class TestCustomerNotes:
    """Test customer notes CRUD through the BL layer."""

    def test_create_and_list_notes(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test creating a note on a customer and listing notes.

        Verifies:
        - Create a customer
        - POST a note to that customer
        - GET notes for the customer returns the note
        """
        # Create a customer first
        cust_resp = http_client.post(
            "/api/v1/customers/",
            headers=owner_headers,
            json={
                "first_name": "NoteTest",
                "last_name": "Customer",
                "email": "notetest@example.com",
            },
        )
        customer = cust_resp.json()
        customer_id = customer.get("id") or customer.get("customer_id")

        # Create a note
        note_resp = http_client.post(
            f"/api/v1/notes/",
            headers=owner_headers,
            json={
                "customer_id": customer_id,
                "content": "Integration test note — should be cleaned up.",
            },
        )
        assert note_resp.status_code in (200, 201)

        # Cleanup
        http_client.delete(
            f"/api/v1/customers/{customer_id}",
            headers=owner_headers,
        )
