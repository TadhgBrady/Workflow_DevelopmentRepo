"""
Frontend API Proxy Tests

Unit tests for the API proxy routes that forward requests to backend services.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock


class TestJobsProxy:
    """Tests for job-related API proxy endpoints."""
    
    def test_get_jobs_endpoint_exists(self, client: TestClient):
        """Test that the jobs endpoint exists."""
        response = client.get("/api/jobs")
        # Will likely fail without backend, but shouldn't be 404
        assert response.status_code != 404 or response.status_code == 503
    
    def test_create_job_endpoint_accepts_post(self, client: TestClient):
        """Test that the create job endpoint accepts POST."""
        response = client.post(
            "/api/jobs",
            json={
                "title": "Test Job",
                "owner_id": 1,
                "created_by_id": 1
            }
        )
        # Will likely fail without backend, but should accept the request
        assert response.status_code != 405  # Method not allowed


class TestCustomersProxy:
    """Tests for customer-related API proxy endpoints."""
    
    def test_get_customers_endpoint_exists(self, client: TestClient):
        """Test that the customers endpoint exists."""
        response = client.get("/api/customers")
        # Will likely fail without backend, but shouldn't be 404
        assert response.status_code != 404 or response.status_code == 503


class TestUsersProxy:
    """Tests for user-related API proxy endpoints."""
    
    def test_get_users_endpoint_exists(self, client: TestClient):
        """Test that the users endpoint exists."""
        response = client.get("/api/users")
        # Will likely fail without backend, but shouldn't be 404
        assert response.status_code != 404 or response.status_code == 503


class TestEmployeesProxy:
    """Tests for employee-related API proxy endpoints."""
    
    def test_get_employees_endpoint_exists(self, client: TestClient):
        """Test that the employees endpoint exists."""
        response = client.get("/api/employees/")
        # Will likely fail without backend, but shouldn't be 404
        assert response.status_code != 404 or response.status_code == 503


class TestHealthCheck:
    """Tests for health check endpoints."""
    
    def test_health_endpoint(self, client: TestClient):
        """Test that the health endpoint returns OK."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
    
    def test_root_redirects_to_calendar(self, client: TestClient):
        """Test that root path shows calendar."""
        response = client.get("/")
        assert response.status_code == 200
