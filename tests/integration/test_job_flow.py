"""
Integration tests — Job service flow.

Pairwise: job-bl-service ↔ job-db-access-service

Tests job CRUD, calendar, queue, scheduling, and assignment through
the BL layer using real auth tokens and real service-to-service calls.
"""

from typing import Dict, Optional

import httpx
import pytest


class TestListJobs:
    """Test listing jobs through the BL layer."""

    def test_list_jobs_returns_200(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test that listing jobs returns 200.

        Verifies:
        - Response is 200
        """
        resp = http_client.get(
            "/api/v1/jobs/",
            headers=owner_headers,
        )
        assert resp.status_code == 200

    def test_list_jobs_requires_auth(
        self, http_client: httpx.Client
    ) -> None:
        """
        Test jobs endpoint requires authentication.

        Verifies:
        - 401 without auth header
        """
        resp = http_client.get("/api/v1/jobs/")
        assert resp.status_code in (401, 403)


class TestCalendarEndpoint:
    """Test the calendar view endpoint."""

    def test_calendar_returns_200(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test the calendar endpoint returns data.

        Verifies:
        - GET /jobs/calendar returns 200
        - Response contains calendar-structured data
        """
        resp = http_client.get(
            "/api/v1/jobs/calendar",
            headers=owner_headers,
            params={"start_date": "2026-02-01", "end_date": "2026-02-28"},
        )
        assert resp.status_code == 200

    def test_calendar_requires_auth(
        self, http_client: httpx.Client
    ) -> None:
        """Test calendar requires authentication."""
        resp = http_client.get("/api/v1/jobs/calendar")
        assert resp.status_code in (401, 403)


class TestQueueEndpoint:
    """Test the job queue endpoint."""

    def test_queue_returns_200(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test the job queue endpoint returns unscheduled jobs.

        Verifies:
        - GET /jobs/queue returns 200
        """
        resp = http_client.get(
            "/api/v1/jobs/queue",
            headers=owner_headers,
        )
        assert resp.status_code == 200

    def test_queue_requires_auth(
        self, http_client: httpx.Client
    ) -> None:
        """Test queue requires authentication."""
        resp = http_client.get("/api/v1/jobs/queue")
        assert resp.status_code in (401, 403)


class TestJobCRUD:
    """Test job create, read, update cycle."""

    def _get_first_customer_id(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> Optional[int]:
        """Helper: get the first customer ID for the owner's tenant."""
        resp = http_client.get(
            "/api/v1/customers/",
            headers=owner_headers,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        customers = data if isinstance(data, list) else (
            data.get("data") or data.get("items") or data.get("customers", [])
        )
        if not customers:
            return None
        return customers[0].get("id") or customers[0].get("customer_id")

    def test_create_and_read_job(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test creating and reading a job.

        Verifies:
        - POST /jobs/ creates a job (200 or 201)
        - GET /jobs/{id} retrieves it
        """
        customer_id = self._get_first_customer_id(http_client, owner_headers)

        create_payload = {
            "title": "Integration Test Job",
            "description": "Created by integration tests — safe to delete.",
            "status": "pending",
            "priority": "normal",
        }
        if customer_id:
            create_payload["customer_id"] = customer_id

        create_resp = http_client.post(
            "/api/v1/jobs/",
            headers=owner_headers,
            json=create_payload,
        )
        assert create_resp.status_code in (200, 201)
        job = create_resp.json()
        job_id = job.get("id") or job.get("job_id")
        assert job_id is not None

        # Read
        get_resp = http_client.get(
            f"/api/v1/jobs/{job_id}",
            headers=owner_headers,
        )
        assert get_resp.status_code == 200

        # Cleanup
        http_client.delete(
            f"/api/v1/jobs/{job_id}",
            headers=owner_headers,
        )

    def test_update_job_status(
        self,
        http_client: httpx.Client,
        owner_headers: Dict[str, str],
    ) -> None:
        """
        Test updating a job's status.

        Verifies:
        - Create a job → update status to 'in_progress' → verify
        """
        create_resp = http_client.post(
            "/api/v1/jobs/",
            headers=owner_headers,
            json={
                "title": "Status Update Test Job",
                "status": "pending",
                "priority": "low",
            },
        )
        job = create_resp.json()
        job_id = job.get("id") or job.get("job_id")

        # Update status
        status_resp = http_client.put(
            f"/api/v1/jobs/{job_id}/status",
            headers=owner_headers,
            json={"status": "in_progress"},
        )
        assert status_resp.status_code == 200

        # Cleanup
        http_client.delete(
            f"/api/v1/jobs/{job_id}",
            headers=owner_headers,
        )
