"""
Test configuration and fixtures for Auth Service.

Provides pytest fixtures for:
- In-memory SQLite database sessions.
- FastAPI ``TestClient`` wired to the test DB.
- Pre-created access / refresh tokens and sample user data.

All database fixtures use function scope so every test starts with
a clean schema.
"""

from datetime import datetime, timedelta
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import sys
from pathlib import Path

# Ensure the shared module is importable
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "shared"))

from common.database import Base, get_db
from app.main import app
from app.crud.auth import (
    create_access_token,
    create_refresh_token,
    hash_token,
    store_refresh_token,
)
from app.models.auth import RefreshToken


# ---------------------------------------------------------------------------
# In-memory SQLite engine
# ---------------------------------------------------------------------------

SQLALCHEMY_DATABASE_URL: str = "sqlite:///:memory:"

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


# ---------------------------------------------------------------------------
# Database session
# ---------------------------------------------------------------------------

@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """
    Create a fresh database session for each test.

    Creates all tables before the test and tears them down after.

    Yields:
        Session: SQLAlchemy test database session.
    """
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


# ---------------------------------------------------------------------------
# FastAPI TestClient
# ---------------------------------------------------------------------------

@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """
    FastAPI ``TestClient`` with the DB dependency overridden.

    Yields:
        TestClient: Configured test client.
    """

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------

@pytest.fixture()
def sample_user() -> dict:
    """
    Minimal user dictionary matching the fields returned by user-db-access-service.

    Returns:
        dict: ``id``, ``email``, ``role``, ``owner_id``.
    """
    return {
        "id": 1,
        "email": "owner@demo.com",
        "role": "owner",
        "owner_id": 1,
    }


@pytest.fixture()
def sample_employee() -> dict:
    """
    Employee-level sample user for role-restricted tests.

    Returns:
        dict: ``id``, ``email``, ``role``, ``owner_id``.
    """
    return {
        "id": 2,
        "email": "employee@demo.com",
        "role": "employee",
        "owner_id": 1,
    }


# ---------------------------------------------------------------------------
# Token fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def access_token_for_owner(sample_user: dict) -> tuple[str, str, datetime]:
    """
    Pre-created JWT access token for the sample owner user.

    Returns:
        Tuple of (jwt_string, jti, expiry_datetime).
    """
    return create_access_token(
        user_id=sample_user["id"],
        email=sample_user["email"],
        role=sample_user["role"],
        owner_id=sample_user["owner_id"],
    )


@pytest.fixture()
def access_token_for_employee(sample_employee: dict) -> tuple[str, str, datetime]:
    """
    Pre-created JWT access token for the sample employee user.

    Returns:
        Tuple of (jwt_string, jti, expiry_datetime).
    """
    return create_access_token(
        user_id=sample_employee["id"],
        email=sample_employee["email"],
        role=sample_employee["role"],
        owner_id=sample_employee["owner_id"],
    )


@pytest.fixture()
def stored_refresh_token(
    db_session: Session,
    sample_user: dict,
) -> tuple[str, RefreshToken]:
    """
    A refresh token that has been stored in the test database.

    Returns:
        Tuple of (raw_token_string, RefreshToken ORM row).
    """
    raw: str = create_refresh_token()
    row: RefreshToken = store_refresh_token(
        db=db_session,
        user_id=sample_user["id"],
        owner_id=sample_user["owner_id"],
        raw_token=raw,
        device_info="pytest",
        ip_address="127.0.0.1",
    )
    return raw, row
