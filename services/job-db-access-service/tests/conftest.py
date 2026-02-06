"""
Test configuration and fixtures for Job Service.
"""

import pytest
from typing import Generator
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "shared"))

from common.database import Base, get_db
from app.main import app


SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    autocommit=False, 
    autoflush=False, 
    bind=engine
)


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Create a fresh database session for each test."""
    Base.metadata.create_all(bind=engine)
    
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Create a test client with database dependency override."""
    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass
    
    app.dependency_overrides[get_db] = override_get_db
    
    with TestClient(app) as test_client:
        yield test_client
    
    app.dependency_overrides.clear()


@pytest.fixture
def sample_job_data() -> dict:
    """Provide sample job creation data."""
    start = datetime.utcnow() + timedelta(days=1)
    return {
        "owner_id": 1,
        "created_by_id": 1,
        "title": "Kitchen Renovation",
        "description": "Full kitchen renovation including cabinets and plumbing",
        "start_time": start.isoformat(),
        "end_time": (start + timedelta(hours=4)).isoformat(),
        "all_day": False,
        "status": "scheduled",
        "priority": "normal",
        "assigned_employee_id": 1,
        "customer_id": 1,
        "location": "123 Main Street, Dublin",
        "eircode": "D02 XY45",
        "estimated_duration": 240,
        "notes": "Customer prefers morning work",
        "color": "#3B82F6"
    }


@pytest.fixture
def sample_unscheduled_job_data() -> dict:
    """Provide sample unscheduled job data."""
    return {
        "owner_id": 1,
        "created_by_id": 1,
        "title": "Emergency Repair",
        "description": "Urgent plumbing repair needed",
        "status": "pending",
        "priority": "urgent",
        "customer_id": 1,
        "location": "456 Oak Avenue, Dublin"
    }
