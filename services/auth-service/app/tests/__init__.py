"""
Test configuration and fixtures for Auth Service.

Provides an in-memory SQLite database, a FastAPI test client,
and reusable token / user fixtures for unit tests.
"""

import pytest
from datetime import datetime, timedelta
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
from app.crud.auth import (
    create_access_token,
    create_refresh_token,
    hash_token,
    store_refresh_token,
)

# ==============================================================================
# In-memory test database
# ==============================================================================

SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


# ==============================================================================
# Fixtures
# ==============================================================================

@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """
    Create a fresh database session for each test.

    Tables are created before and dropped after every test
    to guarantee full isolation.
    """
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """
    Create a test client with the DB dependency overridden.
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


# ---- Sample data fixtures --------------------------------------------------

@pytest.fixture
def sample_user() -> dict:
    """Minimal user payload mirroring user-db-access-service responses."""
    return {
        "id": 1,
        "email": "owner@example.com",
        "role": "owner",
        "owner_id": 1,
        "first_name": "Test",
        "last_name": "Owner",
        "is_active": True,
    }


@pytest.fixture
def sample_employee_user() -> dict:
    """Sample employee user payload."""
    return {
        "id": 2,
        "email": "employee@example.com",
        "role": "employee",
        "owner_id": 1,
        "first_name": "Test",
        "last_name": "Employee",
        "is_active": True,
    }


@pytest.fixture
def access_token_for_owner(sample_user: dict) -> tuple[str, str, datetime]:
    """
    Generate a valid access token for the sample owner user.

    Returns:
        Tuple of (encoded_jwt, jti, expiry).
    """
    return create_access_token(
        user_id=sample_user["id"],
        email=sample_user["email"],
        role=sample_user["role"],
        owner_id=sample_user["owner_id"],
    )


@pytest.fixture
def access_token_for_employee(sample_employee_user: dict) -> tuple[str, str, datetime]:
    """Generate a valid access token for the sample employee user."""
    return create_access_token(
        user_id=sample_employee_user["id"],
        email=sample_employee_user["email"],
        role=sample_employee_user["role"],
        owner_id=sample_employee_user["owner_id"],
    )


@pytest.fixture
def refresh_token_raw() -> str:
    """Generate a raw refresh token string (not yet stored)."""
    return create_refresh_token()


@pytest.fixture
def stored_refresh_token(
    db_session: Session,
    sample_user: dict,
    refresh_token_raw: str,
):
    """
    Store a refresh token in the test database and return
    (raw_token, db_row) so tests can verify lookup.
    """
    db_row = store_refresh_token(
        db=db_session,
        user_id=sample_user["id"],
        owner_id=sample_user["owner_id"],
        raw_token=refresh_token_raw,
        device_info="pytest",
        ip_address="127.0.0.1",
    )
    return refresh_token_raw, db_row
