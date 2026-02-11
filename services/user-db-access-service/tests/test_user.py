"""
Unit tests for User Service.

Covers CRUD operations and API endpoints for users and employees,
including password hashing, role assignment, and lifecycle management.

All database interactions are async (matching the production layer).
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud import (
    create_user,
    get_user,
    get_user_by_email,
    update_user,
    delete_user,
    create_employee,
    get_employee_by_user_id,
    verify_password,
    get_password_hash,
)
from app.schemas import UserCreate, UserUpdate, EmployeeCreate
from app.models import User, UserRole


# ==============================================================================
# Password Hashing Tests  (sync — no DB required)
# ==============================================================================


class TestPasswordHashing:
    """Verify password hashing utilities."""

    def test_password_hash_creates_different_hash(self) -> None:
        password = "testpassword123"
        hashed = get_password_hash(password)
        assert hashed != password
        assert len(hashed) > 0

    def test_password_verification_succeeds_with_correct_password(self) -> None:
        password = "testpassword123"
        hashed = get_password_hash(password)
        assert verify_password(password, hashed) is True

    def test_password_verification_fails_with_wrong_password(self) -> None:
        hashed = get_password_hash("testpassword123")
        assert verify_password("wrongpassword", hashed) is False


# ==============================================================================
# User CRUD Tests
# ==============================================================================


class TestUserCRUD:
    """Tests for async User CRUD operations."""

    async def test_create_user(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        assert user.id is not None
        assert user.email == sample_user_data["email"]
        assert user.first_name == sample_user_data["first_name"]
        assert user.role == UserRole.EMPLOYEE
        assert user.is_active is True

    async def test_get_user_by_id(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        created = await create_user(db_session, UserCreate(**sample_user_data))
        retrieved = await get_user(db_session, created.id)
        assert retrieved is not None
        assert retrieved.id == created.id

    async def test_get_user_by_email(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        created = await create_user(db_session, UserCreate(**sample_user_data))
        retrieved = await get_user_by_email(db_session, sample_user_data["email"])
        assert retrieved is not None
        assert retrieved.id == created.id

    async def test_get_nonexistent_user_returns_none(
        self, db_session: AsyncSession
    ) -> None:
        assert await get_user(db_session, 99999) is None

    async def test_update_user(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        updated = await update_user(
            db_session, user.id, UserUpdate(first_name="Updated", phone="5555555555")
        )
        assert updated is not None
        assert updated.first_name == "Updated"
        assert updated.phone == "5555555555"
        assert updated.last_name == sample_user_data["last_name"]

    async def test_delete_user_deactivates(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        result = await delete_user(db_session, user.id)
        assert result is True
        deactivated = await get_user(db_session, user.id)
        assert deactivated is not None
        assert deactivated.is_active is False


# ==============================================================================
# Employee CRUD Tests
# ==============================================================================


class TestEmployeeCRUD:
    """Tests for async Employee CRUD operations."""

    async def test_create_employee(
        self,
        db_session: AsyncSession,
        sample_owner_data: dict,
        sample_user_data: dict,
        sample_employee_data: dict,
    ) -> None:
        owner = await create_user(db_session, UserCreate(**sample_owner_data))
        user_data = {**sample_user_data, "owner_id": owner.id}
        user = await create_user(db_session, UserCreate(**user_data))
        emp = await create_employee(
            db_session, EmployeeCreate(user_id=user.id, owner_id=owner.id, **sample_employee_data)
        )
        assert emp.id is not None
        assert emp.user_id == user.id
        assert emp.position == sample_employee_data["position"]

    async def test_get_employee_by_user_id(
        self,
        db_session: AsyncSession,
        sample_owner_data: dict,
        sample_user_data: dict,
        sample_employee_data: dict,
    ) -> None:
        owner = await create_user(db_session, UserCreate(**sample_owner_data))
        user_data = {**sample_user_data, "owner_id": owner.id}
        user = await create_user(db_session, UserCreate(**user_data))
        created = await create_employee(
            db_session, EmployeeCreate(user_id=user.id, owner_id=owner.id, **sample_employee_data)
        )
        retrieved = await get_employee_by_user_id(db_session, user.id)
        assert retrieved is not None
        assert retrieved.id == created.id


# ==============================================================================
# User API Endpoint Tests
# ==============================================================================


class TestUserAPI:
    """Tests for User HTTP API endpoints."""

    async def test_health_check(self, client: AsyncClient) -> None:
        response = await client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "user-service"

    async def test_create_user_endpoint(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        response = await client.post("/api/v1/users", json=sample_user_data)
        assert response.status_code == 201
        data = response.json()
        assert data["email"] == sample_user_data["email"]
        assert "id" in data
        assert "password" not in data

    async def test_create_duplicate_user_fails(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        await client.post("/api/v1/users", json=sample_user_data)
        response = await client.post("/api/v1/users", json=sample_user_data)
        assert response.status_code == 409

    async def test_get_user_endpoint(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        create_resp = await client.post("/api/v1/users", json=sample_user_data)
        user_id: int = create_resp.json()["id"]
        response = await client.get(f"/api/v1/users/{user_id}")
        assert response.status_code == 200
        assert response.json()["id"] == user_id

    async def test_get_nonexistent_user_returns_404(
        self, client: AsyncClient
    ) -> None:
        response = await client.get("/api/v1/users/99999")
        assert response.status_code == 404

    async def test_update_user_endpoint(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        create_resp = await client.post("/api/v1/users", json=sample_user_data)
        user_id: int = create_resp.json()["id"]
        response = await client.put(
            f"/api/v1/users/{user_id}", json={"first_name": "UpdatedName"}
        )
        assert response.status_code == 200
        assert response.json()["first_name"] == "UpdatedName"

    async def test_delete_user_endpoint(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        create_resp = await client.post("/api/v1/users", json=sample_user_data)
        user_id: int = create_resp.json()["id"]
        response = await client.delete(f"/api/v1/users/{user_id}")
        assert response.status_code == 204
        get_resp = await client.get(f"/api/v1/users/{user_id}")
        assert get_resp.json()["is_active"] is False

    async def test_list_users_endpoint(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        await client.post("/api/v1/users", json=sample_user_data)
        response = await client.get("/api/v1/users")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["total"] >= 1


# ==============================================================================
# Employee API Endpoint Tests
# ==============================================================================


class TestEmployeeAPI:
    """Tests for Employee HTTP API endpoints."""

    async def test_create_employee_endpoint(
        self,
        client: AsyncClient,
        sample_owner_data: dict,
        sample_user_data: dict,
        sample_employee_data: dict,
    ) -> None:
        owner_resp = await client.post("/api/v1/users", json=sample_owner_data)
        owner_id: int = owner_resp.json()["id"]
        user_resp = await client.post("/api/v1/users", json={**sample_user_data, "owner_id": owner_id})
        user_id: int = user_resp.json()["id"]
        response = await client.post(
            "/api/v1/employees",
            json={**sample_employee_data, "user_id": user_id, "owner_id": owner_id},
        )
        assert response.status_code == 201
        assert response.json()["user_id"] == user_id

    async def test_get_employee_endpoint(
        self,
        client: AsyncClient,
        sample_owner_data: dict,
        sample_user_data: dict,
        sample_employee_data: dict,
    ) -> None:
        owner_resp = await client.post("/api/v1/users", json=sample_owner_data)
        owner_id: int = owner_resp.json()["id"]
        user_resp = await client.post("/api/v1/users", json={**sample_user_data, "owner_id": owner_id})
        user_id: int = user_resp.json()["id"]
        emp_resp = await client.post(
            "/api/v1/employees",
            json={**sample_employee_data, "user_id": user_id, "owner_id": owner_id},
        )
        emp_id: int = emp_resp.json()["id"]
        response = await client.get(f"/api/v1/employees/{emp_id}")
        assert response.status_code == 200
        assert response.json()["id"] == emp_id


# ==============================================================================
# Email Validation Tests
# ==============================================================================


class TestEmailValidationAndDuplicates:
    """Tests for email format validation."""

    async def test_invalid_email_format_rejected(
        self, client: AsyncClient
    ) -> None:
        invalid_emails = [
            "notanemail",
            "@nodomain.com",
            "user@",
            "user @domain.com",
            "",
        ]
        for email in invalid_emails:
            response = await client.post(
                "/api/v1/users",
                json={
                    "email": email,
                    "password": "password123",
                    "first_name": "Test",
                    "last_name": "User",
                    "role": "employee",
                    "owner_id": 1,
                },
            )
            assert response.status_code == 422, f"Accepted invalid email: {email}"


# ==============================================================================
# User Roles & Permissions Tests
# ==============================================================================


class TestUserRolesAndPermissions:
    """Tests for role assignment and validation."""

    async def test_create_owner_without_owner_id(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        owner_data = {**sample_user_data, "role": "owner", "owner_id": None}
        user = await create_user(db_session, UserCreate(**owner_data))
        assert user.role == UserRole.OWNER
        assert user.owner_id is None

    async def test_user_role_cannot_be_invalid(
        self, client: AsyncClient
    ) -> None:
        response = await client.post(
            "/api/v1/users",
            json={
                "email": "test@test.com",
                "password": "password123",
                "first_name": "Test",
                "last_name": "User",
                "role": "superadmin",
                "owner_id": 1,
            },
        )
        assert response.status_code == 422


# ==============================================================================
# User Lifecycle Management Tests
# ==============================================================================


class TestUserLifecycleManagement:
    """Tests for user activation/deactivation lifecycle."""

    async def test_newly_created_user_is_active(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        assert user.is_active is True

    async def test_deactivated_user_retrieval(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        await delete_user(db_session, user.id)
        retrieved = await get_user(db_session, user.id)
        assert retrieved is not None
        assert retrieved.is_active is False

    async def test_reactivate_deactivated_user(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        await delete_user(db_session, user.id)
        reactivated = await update_user(
            db_session, user.id, UserUpdate(is_active=True)
        )
        assert reactivated.is_active is True


# ==============================================================================
# Employee–User Relationship Tests
# ==============================================================================


class TestEmployeeUserRelationship:
    """Tests for Employee ↔ User integrity constraints."""

    async def test_employee_cannot_exist_without_user(
        self, client: AsyncClient, sample_employee_data: dict
    ) -> None:
        response = await client.post(
            "/api/v1/employees",
            json={**sample_employee_data, "user_id": 99999, "owner_id": 99999},
        )
        assert response.status_code == 404

    async def test_one_user_can_have_only_one_employee_record(
        self,
        client: AsyncClient,
        sample_owner_data: dict,
        sample_user_data: dict,
        sample_employee_data: dict,
    ) -> None:
        owner_resp = await client.post("/api/v1/users", json=sample_owner_data)
        owner_id: int = owner_resp.json()["id"]
        user_resp = await client.post("/api/v1/users", json={**sample_user_data, "owner_id": owner_id})
        user_id: int = user_resp.json()["id"]
        emp_data = {**sample_employee_data, "user_id": user_id, "owner_id": owner_id}
        resp1 = await client.post("/api/v1/employees", json=emp_data)
        assert resp1.status_code == 201
        resp2 = await client.post("/api/v1/employees", json=emp_data)
        assert resp2.status_code == 409

    async def test_employee_data_is_optional_for_users(
        self, db_session: AsyncSession, sample_user_data: dict
    ) -> None:
        user = await create_user(db_session, UserCreate(**sample_user_data))
        emp = await get_employee_by_user_id(db_session, user.id)
        assert emp is None


# ==============================================================================
# User Query & Pagination Tests
# ==============================================================================


class TestUserQueryAndPagination:
    """Tests for listing, filtering, and pagination."""

    async def test_list_users_with_pagination(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        for i in range(5):
            await client.post(
                "/api/v1/users",
                json={**sample_user_data, "email": f"user{i}@test.com"},
            )
        response = await client.get("/api/v1/users?skip=0&limit=3")
        assert response.status_code == 200
        data = response.json()
        assert len(data["items"]) <= 3
        assert data["total"] >= 5

    async def test_list_users_by_owner_id(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        await client.post(
            "/api/v1/users",
            json={**sample_user_data, "owner_id": 1, "email": "u1@test.com"},
        )
        await client.post(
            "/api/v1/users",
            json={**sample_user_data, "owner_id": 2, "email": "u2@test.com"},
        )
        response = await client.get("/api/v1/users?owner_id=1")
        assert response.status_code == 200
        for user in response.json()["items"]:
            assert user["owner_id"] == 1

    async def test_list_users_with_role_filter(
        self, client: AsyncClient, sample_user_data: dict
    ) -> None:
        await client.post(
            "/api/v1/users",
            json={**sample_user_data, "role": "employee", "email": "emp@test.com"},
        )
        await client.post(
            "/api/v1/users",
            json={**sample_user_data, "role": "admin", "email": "admin@test.com"},
        )
        response = await client.get("/api/v1/users?role=employee")
        assert response.status_code == 200
        for user in response.json()["items"]:
            assert user["role"] == "employee"
