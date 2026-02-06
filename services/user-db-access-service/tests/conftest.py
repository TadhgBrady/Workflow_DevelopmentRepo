"""
Test configuration and fixtures for User Service.

Provides pytest fixtures for database setup, test client,
and common test utilities.
"""

import pytest
from typing import Generator
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "shared"))

from common.database import Base, get_db
from app.main import app


# Create in-memory SQLite database for testing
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
    """
    Create a fresh database session for each test.
    
    Creates all tables before the test and drops them after.
    
    Yields:
        Session: SQLAlchemy test database session
    """
    # Create tables
    Base.metadata.create_all(bind=engine)
    
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        # Drop all tables after test
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """
    Create a test client with database dependency override.
    
    Args:
        db_session: Test database session fixture
        
    Yields:
        TestClient: FastAPI test client
    """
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
def sample_user_data() -> dict:
    """
    Provide sample user creation data.
    
    Returns:
        dict: Valid user creation payload
    """
    return {
        "email": "test@example.com",
        "password": "testpassword123",
        "first_name": "Test",
        "last_name": "User",
        "phone": "1234567890",
        "role": "employee"
    }


@pytest.fixture
def sample_owner_data() -> dict:
    """
    Provide sample owner user creation data.
    
    Returns:
        dict: Valid owner creation payload
    """
    return {
        "email": "owner@example.com",
        "password": "ownerpassword123",
        "first_name": "Owner",
        "last_name": "User",
        "phone": "0987654321",
        "role": "owner"
    }


@pytest.fixture
def sample_employee_data() -> dict:
    """
    Provide sample employee details data.
    
    Returns:
        dict: Valid employee creation payload (without user_id)
    """
    return {
        "position": "Plumber",
        "hourly_rate": 25.50,
        "skills": "plumbing,heating,gas",
        "notes": "Certified gas engineer"
    }
