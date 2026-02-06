"""
Unit tests for Job Service (Business Logic Layer).

Tests API routes with mocked service-client calls.
"""

import pytest
from datetime import datetime, date, timedelta
from typing import Generator
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "shared"))

from app.main import app
from app.dependencies import CurrentUser, get_current_user


# ==============================================================================
# Fixtures
# ==============================================================================

def _make_owner() -> CurrentUser:
    return CurrentUser(user_id=1, email="owner@test.com", role="owner", owner_id=1)


def _make_employee() -> CurrentUser:
    return CurrentUser(user_id=5, email="emp@test.com", role="employee", owner_id=1)


@pytest.fixture
def owner_client() -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_current_user] = lambda: _make_owner()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def employee_client() -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_current_user] = lambda: _make_employee()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def sample_job() -> dict:
    now = datetime.utcnow()
    return {
        "id": 1,
        "title": "Fix Sink",
        "description": "Leaky sink repair",
        "customer_id": 10,
        "owner_id": 1,
        "assigned_to": 5,
        "status": "scheduled",
        "priority": "medium",
        "start_time": now.isoformat(),
        "end_time": (now + timedelta(hours=2)).isoformat(),
        "estimated_duration": 120,
        "address": "123 Main St",
        "notes": None,
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }


@pytest.fixture
def sample_customer() -> dict:
    return {
        "id": 10,
        "first_name": "Alice",
        "last_name": "Smith",
        "email": "alice@example.com",
        "owner_id": 1,
    }


# ==============================================================================
# Health Check
# ==============================================================================

class TestHealthEndpoint:
    def test_health_returns_200(self, owner_client: TestClient) -> None:
        response = owner_client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json()["service"] == "job-service"


# ==============================================================================
# List Jobs
# ==============================================================================

class TestListJobs:
    @patch("app.service_client.get_jobs", new_callable=AsyncMock)
    def test_list_jobs_scoped_to_tenant(
        self, mock_get: AsyncMock, owner_client: TestClient,
    ) -> None:
        mock_get.return_value = {"items": [], "total": 0, "page": 1, "per_page": 100, "pages": 0}
        response = owner_client.get("/api/v1/jobs")
        assert response.status_code == 200
        assert mock_get.call_args.kwargs["owner_id"] == 1


# ==============================================================================
# Create Job
# ==============================================================================

class TestCreateJob:
    @patch("app.service_client.create_job", new_callable=AsyncMock)
    @patch("app.service_client.get_customer", new_callable=AsyncMock)
    def test_create_job_validates_customer_tenant(
        self,
        mock_cust: AsyncMock,
        mock_create: AsyncMock,
        owner_client: TestClient,
        sample_job: dict,
        sample_customer: dict,
    ) -> None:
        mock_cust.return_value = sample_customer
        mock_create.return_value = sample_job
        response = owner_client.post(
            "/api/v1/jobs",
            json={
                "title": "Fix Sink",
                "customer_id": 10,
            },
        )
        assert response.status_code == 201

    @patch("app.service_client.get_customer", new_callable=AsyncMock)
    def test_create_job_rejects_wrong_tenant_customer(
        self, mock_cust: AsyncMock, owner_client: TestClient,
    ) -> None:
        mock_cust.return_value = {"id": 10, "owner_id": 999}  # Different tenant
        response = owner_client.post(
            "/api/v1/jobs",
            json={"title": "Fix Sink", "customer_id": 10},
        )
        assert response.status_code == 400


# ==============================================================================
# Get Job
# ==============================================================================

class TestGetJob:
    @patch("app.service_client.get_user", new_callable=AsyncMock)
    @patch("app.service_client.get_customer", new_callable=AsyncMock)
    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_get_job_enriched(
        self,
        mock_job: AsyncMock,
        mock_cust: AsyncMock,
        mock_user: AsyncMock,
        owner_client: TestClient,
        sample_job: dict,
    ) -> None:
        mock_job.return_value = dict(sample_job)
        mock_cust.return_value = {"first_name": "Alice", "last_name": "Smith"}
        mock_user.return_value = {"first_name": "Bob", "last_name": "Jones"}

        response = owner_client.get("/api/v1/jobs/1")
        assert response.status_code == 200
        data = response.json()
        assert data["customer_name"] == "Alice Smith"
        assert data["assigned_to_name"] == "Bob Jones"

    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_get_job_wrong_tenant_denied(
        self, mock_job: AsyncMock, owner_client: TestClient, sample_job: dict,
    ) -> None:
        bad_job = {**sample_job, "owner_id": 999}
        mock_job.return_value = bad_job
        response = owner_client.get("/api/v1/jobs/1")
        assert response.status_code == 403


# ==============================================================================
# Schedule Job
# ==============================================================================

class TestScheduleJob:
    @patch("app.service_client.update_job", new_callable=AsyncMock)
    @patch("app.service_client.get_jobs_by_assignee_and_date", new_callable=AsyncMock)
    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_schedule_no_conflicts(
        self,
        mock_get: AsyncMock,
        mock_assignee: AsyncMock,
        mock_update: AsyncMock,
        owner_client: TestClient,
        sample_job: dict,
    ) -> None:
        mock_get.return_value = sample_job
        mock_assignee.return_value = []  # No existing jobs
        mock_update.return_value = {**sample_job, "status": "scheduled"}

        now = datetime.utcnow()
        response = owner_client.post(
            "/api/v1/jobs/1/schedule",
            json={
                "start_time": (now + timedelta(hours=5)).isoformat(),
                "end_time": (now + timedelta(hours=7)).isoformat(),
            },
        )
        assert response.status_code == 200

    @patch("app.service_client.get_jobs_by_assignee_and_date", new_callable=AsyncMock)
    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_schedule_with_conflict(
        self,
        mock_get: AsyncMock,
        mock_assignee: AsyncMock,
        owner_client: TestClient,
        sample_job: dict,
    ) -> None:
        mock_get.return_value = sample_job
        # Return an overlapping job
        now = datetime.utcnow()
        mock_assignee.return_value = [
            {
                "id": 2,
                "title": "Other Job",
                "start_time": now.isoformat(),
                "end_time": (now + timedelta(hours=3)).isoformat(),
            }
        ]

        response = owner_client.post(
            "/api/v1/jobs/1/schedule",
            json={
                "start_time": (now + timedelta(hours=1)).isoformat(),
                "end_time": (now + timedelta(hours=4)).isoformat(),
            },
        )
        assert response.status_code == 409


# ==============================================================================
# Update Status
# ==============================================================================

class TestUpdateStatus:
    @patch("app.service_client.update_job", new_callable=AsyncMock)
    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_employee_can_update_status(
        self,
        mock_get: AsyncMock,
        mock_update: AsyncMock,
        employee_client: TestClient,
        sample_job: dict,
    ) -> None:
        mock_get.return_value = sample_job
        mock_update.return_value = {**sample_job, "status": "in_progress"}
        response = employee_client.put(
            "/api/v1/jobs/1/status",
            json={"status": "in_progress"},
        )
        assert response.status_code == 200


# ==============================================================================
# Delete Job
# ==============================================================================

class TestDeleteJob:
    @patch("app.service_client.delete_job", new_callable=AsyncMock)
    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_owner_can_delete(
        self,
        mock_get: AsyncMock,
        mock_del: AsyncMock,
        owner_client: TestClient,
        sample_job: dict,
    ) -> None:
        mock_get.return_value = sample_job
        mock_del.return_value = None
        response = owner_client.delete("/api/v1/jobs/1")
        assert response.status_code == 204

    @patch("app.service_client.get_job", new_callable=AsyncMock)
    def test_employee_cannot_delete(
        self, mock_get: AsyncMock, employee_client: TestClient, sample_job: dict,
    ) -> None:
        mock_get.return_value = sample_job
        response = employee_client.delete("/api/v1/jobs/1")
        assert response.status_code == 403


# ==============================================================================
# Job Queue
# ==============================================================================

class TestJobQueue:
    @patch("app.service_client.get_unscheduled_jobs", new_callable=AsyncMock)
    def test_queue_returns_unscheduled(
        self, mock_get: AsyncMock, owner_client: TestClient,
    ) -> None:
        mock_get.return_value = [{"id": 3, "title": "Pending Job"}]
        response = owner_client.get("/api/v1/jobs/queue")
        assert response.status_code == 200
        assert response.json()["total"] == 1
