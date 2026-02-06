"""
Test configuration and fixtures for Customer Service.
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
def sample_customer_data() -> dict:
    """Provide sample customer creation data."""
    return {
        "owner_id": 1,
        "name": "John Smith",
        "email": "john.smith@example.com",
        "phone": "0871234567",
        "address": "123 Main Street",
        "city": "Dublin",
        "eircode": "D02 XY45",
        "reminder_email": True,
        "reminder_sms": False,
        "reminder_whatsapp": False
    }


@pytest.fixture
def sample_note_data() -> dict:
    """Provide sample note creation data."""
    return {
        "content": "Customer prefers morning appointments",
        "is_pinned": True,
        "created_by_id": 1
    }
