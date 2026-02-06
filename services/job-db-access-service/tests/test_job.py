"""
Unit tests for Job Service.
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.crud import (
    create_job, get_job, get_jobs, get_unscheduled_jobs,
    update_job, update_job_status, delete_job, get_job_history
)
from app.schemas import JobCreate, JobUpdate, JobStatusUpdate
from app.models import Job, JobStatus, JobPriority


class TestJobCRUD:
    """Tests for Job CRUD operations."""
    
    def test_create_scheduled_job(self, db_session: Session, sample_job_data: dict):
        """Creating a scheduled job should persist to database."""
        job_data = JobCreate(**sample_job_data)
        job = create_job(db_session, job_data)
        
        assert job.id is not None
        assert job.title == sample_job_data["title"]
        assert job.owner_id == sample_job_data["owner_id"]
        assert job.status == JobStatus.SCHEDULED
        assert job.start_time is not None
    
    def test_create_unscheduled_job(self, db_session: Session, sample_unscheduled_job_data: dict):
        """Creating an unscheduled job should have pending status."""
        job_data = JobCreate(**sample_unscheduled_job_data)
        job = create_job(db_session, job_data)
        
        assert job.id is not None
        assert job.status == JobStatus.PENDING
        assert job.start_time is None
        assert job.priority == JobPriority.URGENT
    
    def test_get_job_by_id(self, db_session: Session, sample_job_data: dict):
        """Should retrieve job by ID."""
        job_data = JobCreate(**sample_job_data)
        created = create_job(db_session, job_data)
        
        retrieved = get_job(db_session, created.id)
        
        assert retrieved is not None
        assert retrieved.id == created.id
        assert retrieved.title == created.title
    
    def test_get_jobs_with_filters(self, db_session: Session, sample_job_data: dict):
        """Should filter jobs by various criteria."""
        # Create job
        job_data = JobCreate(**sample_job_data)
        create_job(db_session, job_data)
        
        # Filter by status
        jobs, total = get_jobs(db_session, owner_id=1, status=[JobStatus.SCHEDULED])
        
        assert total == 1
        assert len(jobs) == 1
        assert jobs[0].status == JobStatus.SCHEDULED
    
    def test_get_unscheduled_jobs(self, db_session: Session, sample_unscheduled_job_data: dict):
        """Should retrieve unscheduled jobs ordered by priority."""
        # Create multiple unscheduled jobs
        for priority in ["low", "normal", "urgent"]:
            data = {**sample_unscheduled_job_data, "priority": priority}
            job_data = JobCreate(**data)
            create_job(db_session, job_data)
        
        jobs, total = get_unscheduled_jobs(db_session, owner_id=1)
        
        assert total == 3
        # Urgent should be first
        assert jobs[0].priority == JobPriority.URGENT
    
    def test_update_job(self, db_session: Session, sample_job_data: dict):
        """Should update job fields and create history."""
        job_data = JobCreate(**sample_job_data)
        job = create_job(db_session, job_data)
        
        update_data = JobUpdate(title="Updated Title", priority="high")
        updated = update_job(db_session, job.id, update_data, changed_by_id=1)
        
        assert updated is not None
        assert updated.title == "Updated Title"
        assert updated.priority == JobPriority.HIGH
        
        # Check history was created
        history = get_job_history(db_session, job.id)
        # Should have create + 2 updates (title and priority)
        assert len(history) >= 2
    
    def test_update_job_status(self, db_session: Session, sample_job_data: dict):
        """Should update job status."""
        job_data = JobCreate(**sample_job_data)
        job = create_job(db_session, job_data)
        
        status_data = JobStatusUpdate(status=JobStatus.IN_PROGRESS)
        updated = update_job_status(db_session, job.id, status_data, changed_by_id=1)
        
        assert updated is not None
        assert updated.status == JobStatus.IN_PROGRESS
    
    def test_complete_job_with_duration(self, db_session: Session, sample_job_data: dict):
        """Completing a job should allow setting actual duration."""
        job_data = JobCreate(**sample_job_data)
        job = create_job(db_session, job_data)
        
        status_data = JobStatusUpdate(status=JobStatus.COMPLETED, actual_duration=180)
        updated = update_job_status(db_session, job.id, status_data, changed_by_id=1)
        
        assert updated.status == JobStatus.COMPLETED
        assert updated.actual_duration == 180
    
    def test_delete_job(self, db_session: Session, sample_job_data: dict):
        """Deleting a job should remove it from database."""
        job_data = JobCreate(**sample_job_data)
        job = create_job(db_session, job_data)
        
        result = delete_job(db_session, job.id)
        
        assert result is True
        assert get_job(db_session, job.id) is None


class TestJobAPI:
    """Tests for Job API endpoints."""
    
    def test_health_check(self, client: TestClient):
        """Health endpoint should return healthy status."""
        response = client.get("/api/v1/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "job-service"
    
    def test_create_job_endpoint(self, client: TestClient, sample_job_data: dict):
        """POST /jobs should create a new job."""
        response = client.post("/api/v1/jobs", json=sample_job_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data["title"] == sample_job_data["title"]
        assert "id" in data
    
    def test_get_job_endpoint(self, client: TestClient, sample_job_data: dict):
        """GET /jobs/{id} should return job data."""
        create_response = client.post("/api/v1/jobs", json=sample_job_data)
        job_id = create_response.json()["id"]
        
        response = client.get(f"/api/v1/jobs/{job_id}")
        
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == job_id
    
    def test_list_jobs_requires_owner_id(self, client: TestClient):
        """GET /jobs should require owner_id parameter."""
        response = client.get("/api/v1/jobs")
        
        assert response.status_code == 422
    
    def test_list_jobs_with_filters(self, client: TestClient, sample_job_data: dict):
        """GET /jobs should support filtering."""
        client.post("/api/v1/jobs", json=sample_job_data)
        
        response = client.get("/api/v1/jobs?owner_id=1&status=scheduled")
        
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert len(data["items"]) >= 1
    
    def test_get_job_queue(self, client: TestClient, sample_unscheduled_job_data: dict):
        """GET /jobs/queue should return unscheduled jobs."""
        client.post("/api/v1/jobs", json=sample_unscheduled_job_data)
        
        response = client.get("/api/v1/jobs/queue?owner_id=1")
        
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["total"] >= 1
    
    def test_get_calendar_view(self, client: TestClient, sample_job_data: dict):
        """GET /jobs/calendar should return jobs for date range."""
        client.post("/api/v1/jobs", json=sample_job_data)
        
        start = datetime.utcnow().isoformat()
        end = (datetime.utcnow() + timedelta(days=7)).isoformat()
        
        response = client.get(
            f"/api/v1/jobs/calendar?owner_id=1&start_date={start}&end_date={end}"
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "events" in data
        assert len(data["events"]) >= 1
    
    def test_update_job_endpoint(self, client: TestClient, sample_job_data: dict):
        """PUT /jobs/{id} should update job."""
        create_response = client.post("/api/v1/jobs", json=sample_job_data)
        job_id = create_response.json()["id"]
        
        update_data = {"title": "Updated Job Title"}
        response = client.put(
            f"/api/v1/jobs/{job_id}?changed_by_id=1", 
            json=update_data
        )
        
        assert response.status_code == 200
        assert response.json()["title"] == "Updated Job Title"
    
    def test_update_job_status_endpoint(self, client: TestClient, sample_job_data: dict):
        """PATCH /jobs/{id}/status should update status."""
        create_response = client.post("/api/v1/jobs", json=sample_job_data)
        job_id = create_response.json()["id"]
        
        response = client.patch(
            f"/api/v1/jobs/{job_id}/status?changed_by_id=1",
            json={"status": "in_progress"}
        )
        
        assert response.status_code == 200
        assert response.json()["status"] == "in_progress"
    
    def test_delete_job_endpoint(self, client: TestClient, sample_job_data: dict):
        """DELETE /jobs/{id} should delete job."""
        create_response = client.post("/api/v1/jobs", json=sample_job_data)
        job_id = create_response.json()["id"]
        
        response = client.delete(f"/api/v1/jobs/{job_id}")
        
        assert response.status_code == 204
        
        # Verify job is deleted
        get_response = client.get(f"/api/v1/jobs/{job_id}")
        assert get_response.status_code == 404
    
    def test_get_job_history_endpoint(self, client: TestClient, sample_job_data: dict):
        """GET /jobs/{id}/history should return change history."""
        create_response = client.post("/api/v1/jobs", json=sample_job_data)
        job_id = create_response.json()["id"]
        
        response = client.get(f"/api/v1/jobs/{job_id}/history")
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        # Should have at least the creation entry
        assert len(data) >= 1
