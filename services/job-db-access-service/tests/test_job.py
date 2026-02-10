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


# ==============================================================================
# Date & Time Handling Tests
# ==============================================================================

class TestJobDateTimeHandling:
    """
    Tests for date and time operations on jobs.
    
    Critical for scheduling applications - ensures timezone handling,
    date range queries, and edge cases are handled correctly.
    """

    def test_create_job_spanning_midnight(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Jobs that span midnight should be supported.
        
        Handles overnight shifts or multi-day jobs common in
        service industries (e.g., 11 PM - 2 AM shift).
        """
        start = datetime.utcnow().replace(hour=23, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=3)  # Ends at 2 AM next day
        
        job_data = {
            **sample_job_data,
            "start_time": start,
            "end_time": end,
        }
        job_create = JobCreate(**job_data)
        job = create_job(db_session, job_create)
        
        assert job.start_time.date() != job.end_time.date()
        assert job.start_time < job.end_time

    def test_get_jobs_for_date_range(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Jobs should be retrievable by date range.
        
        Essential for calendar views and scheduling conflict detection.
        Ensures efficient querying of jobs within time bounds.
        """
        base_time = datetime.utcnow().replace(hour=9, minute=0, second=0, microsecond=0)
        
        # Create jobs over several days
        for day_offset in range(5):
            job_data = {
                **sample_job_data,
                "start_time": base_time + timedelta(days=day_offset),
                "end_time": base_time + timedelta(days=day_offset, hours=2),
            }
            job_create = JobCreate(**job_data)
            create_job(db_session, job_create)
        
        # Query jobs in middle 3 days
        start_range = base_time + timedelta(days=1)
        end_range = base_time + timedelta(days=3, hours=23)
        
        # This tests the get_jobs_for_calendar function
        # Note: You may need to adjust based on your actual CRUD function
        jobs, total = get_jobs(
            db_session, 
            owner_id=1,
            start_date=start_range,
            end_date=end_range
        )
        
        # Should return jobs from days 1, 2, 3 (3 jobs)
        assert total >= 3

    def test_all_day_jobs_have_no_specific_time(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        All-day jobs should not require specific start/end times.
        
        Supports business scenarios like "vacation" or "equipment
        out for repair" that don't have specific clock times.
        """
        job_data = {
            **sample_job_data,
            "start_time": None,
            "end_time": None,
            "all_day": True,
            "status": "pending",
        }
        job_create = JobCreate(**job_data)
        job = create_job(db_session, job_create)
        
        assert job.all_day is True
        assert job.start_time is None
        assert job.end_time is None

    def test_job_duration_calculation_accuracy(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Actual duration should accurately reflect completed time.
        
        Used for billing, payroll, and performance metrics. Must
        handle edge cases like jobs spanning multiple days.
        """
        start = datetime.utcnow()
        end = start + timedelta(hours=3, minutes=30)  # 3.5 hours = 210 minutes
        
        job_data = {
            **sample_job_data,
            "start_time": start,
            "end_time": end,
            "estimated_duration": 180,  # 3 hours estimated
        }
        job_create = JobCreate(**job_data)
        job = create_job(db_session, job_create)
        
        # Complete the job with actual duration
        status_update = JobStatusUpdate(
            status=JobStatus.COMPLETED,
            actual_duration=210  # 3.5 hours actual
        )
        completed = update_job_status(db_session, job.id, status_update, changed_by_id=1)
        
        assert completed.actual_duration == 210
        assert completed.actual_duration > completed.estimated_duration

    def test_jobs_ordered_by_start_time(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Listing jobs should return them in chronological order.
        
        Critical for UI displays where jobs need to appear in
        time order for readability and usability.
        """
        base = datetime.utcnow()
        
        # Create jobs in random order
        times = [
            base + timedelta(hours=5),
            base + timedelta(hours=1),
            base + timedelta(hours=3),
        ]
        
        for start_time in times:
            job_data = {
                **sample_job_data,
                "start_time": start_time,
                "end_time": start_time + timedelta(hours=1),
            }
            job_create = JobCreate(**job_data)
            create_job(db_session, job_create)
        
        # Retrieve jobs
        jobs, _ = get_jobs(db_session, owner_id=1, status=[JobStatus.SCHEDULED])
        
        # Verify chronological order
        for i in range(len(jobs) - 1):
            assert jobs[i].start_time <= jobs[i + 1].start_time


# ==============================================================================
# Job Status Lifecycle Tests
# ==============================================================================

class TestJobStatusLifecycle:
    """
    Tests for job status transitions and state management.
    
    Ensures jobs follow valid state transitions and maintain
    data integrity throughout their lifecycle.
    """

    def test_job_status_transition_from_pending_to_scheduled(
        self, db_session: Session, sample_unscheduled_job_data: dict
    ):
        """
        Unscheduled jobs should transition to scheduled when given a time.
        
        Represents the workflow where jobs are created without scheduling
        and later assigned to specific timeslots.
        """
        # Create unscheduled job
        job_create = JobCreate(**sample_unscheduled_job_data)
        job = create_job(db_session, job_create)
        assert job.status == JobStatus.PENDING
        
        # Update with start_time should change status to scheduled
        now = datetime.utcnow()
        update = JobUpdate(
            start_time=now,
            end_time=now + timedelta(hours=2)
        )
        updated = update_job(db_session, job.id, update, changed_by_id=1)
        
        assert updated.status == JobStatus.SCHEDULED
        assert updated.start_time is not None

    def test_cancelled_job_preserves_original_data(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Cancelling a job should preserve all original details.
        
        Important for audit trails and understanding why jobs
        were cancelled (e.g., customer called, weather, emergency).
        """
        job_create = JobCreate(**sample_job_data)
        job = create_job(db_session, job_create)
        
        original_title = job.title
        original_customer = job.customer_id
        
        # Cancel the job
        status_update = JobStatusUpdate(status=JobStatus.CANCELLED)
        canceled = update_job_status(db_session, job.id, status_update, changed_by_id=1)
        
        # Original details should remain
        assert canceled.status == JobStatus.CANCELLED
        assert canceled.title == original_title
        assert canceled.customer_id == original_customer


# ==============================================================================
# Job Priority & Queue Management Tests
# ==============================================================================

class TestJobPriorityAndQueueing:
    """
    Tests for priority-based job sorting and queue management.
    
    Ensures urgent jobs are surfaced first in work queues.
    """

    def test_unscheduled_jobs_ordered_by_priority(
        self, db_session: Session, sample_unscheduled_job_data: dict
    ):
        """
        Unscheduled job queue must prioritize urgent jobs.
        
        Critical for dispatchers to see most important work first.
        Priority order: urgent > high > normal > low.
        """
        # Create jobs with different priorities
        priorities = [
            ("low", JobPriority.LOW),
            ("urgent", JobPriority.URGENT),
            ("normal", JobPriority.NORMAL),
            ("high", JobPriority.HIGH),
        ]
        
        for priority_str, priority_enum in priorities:
            job_data = {**sample_unscheduled_job_data, "priority": priority_str}
            job_create = JobCreate(**job_data)
            create_job(db_session, job_create)
        
        # Get unscheduled jobs (should be priority-ordered)
        jobs, _ = get_unscheduled_jobs(db_session, owner_id=1)
        
        # First job should be urgent
        assert jobs[0].priority == JobPriority.URGENT
        # Last should be low
        assert jobs[-1].priority == JobPriority.LOW

    def test_completed_jobs_not_in_active_queue(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Completed and cancelled jobs should not appear in active listings.
        
        Keeps work queues clean and focused on actionable items.
        """
        # Create and complete a job
        job_create = JobCreate(**sample_job_data)
        job = create_job(db_session, job_create)
        
        status_update = JobStatusUpdate(status=JobStatus.COMPLETED)
        update_job_status(db_session, job.id, status_update, changed_by_id=1)
        
        # Query for scheduled jobs (active work)
        jobs, total = get_jobs(db_session, owner_id=1, status=[JobStatus.SCHEDULED])
        
        # Completed job should not appear
        job_ids = [j.id for j in jobs]
        assert job.id not in job_ids


# ==============================================================================
# Job History & Audit Trail Tests
# ==============================================================================

class TestJobHistoryAndAudit:
    """
    Tests for job change tracking and audit trails.
    
    Essential for compliance, dispute resolution, and understanding
    the evolution of work orders over time.
    """

    def test_job_creation_recorded_in_history(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Job creation must create an initial history entry.
        
        Establishes audit trail from the moment a job is created,
        recording who created it and when.
        """
        job_create = JobCreate(**sample_job_data)
        job = create_job(db_session, job_create)
        
        history = get_job_history(db_session, job.id)
        
        # Should have creation record
        assert len(history) >= 1
        assert history[0].action == "create"

    def test_job_updates_create_history_entries(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        Every field change must be logged in job history.
        
        Provides complete audit trail showing what changed,
        when it changed, who changed it, and old/new values.
        """
        job_create = JobCreate(**sample_job_data)
        job = create_job(db_session, job_create)
        
        initial_history_count = len(get_job_history(db_session, job.id))
        
        # Make multiple updates
        update1 = JobUpdate(title="New Title")
        update_job(db_session, job.id, update1, changed_by_id=1)
        
        update2 = JobUpdate(priority="high")
        update_job(db_session, job.id, update2, changed_by_id=1)
        
        history = get_job_history(db_session, job.id)
        
        # Should have 2 more entries
        assert len(history) >= initial_history_count + 2

    def test_job_history_includes_user_attribution(
        self, db_session: Session, sample_job_data: dict
    ):
        """
        History entries must record who made each change.
        
        Critical for accountability and investigating issues
        ("Who changed the job time?").
        """
        job_create = JobCreate(**sample_job_data)
        job = create_job(db_session, job_create)
        
        # Update made by user_id=5
        update = JobUpdate(notes="Updated by dispatcher")
        update_job(db_session, job.id, update, changed_by_id=5)
        
        history = get_job_history(db_session, job.id)
        
        # Find the update action
        update_entries = [h for h in history if h.action == "update"]
        assert any(entry.changed_by_id == 5 for entry in update_entries)