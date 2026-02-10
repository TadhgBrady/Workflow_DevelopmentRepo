"""
Unit tests for User Service.

Tests CRUD operations and API endpoints for users and employees.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.crud import (
    create_user, get_user, get_user_by_email, update_user, delete_user,
    create_employee, get_employee_by_user_id, verify_password, get_password_hash
)
from app.schemas import UserCreate, UserUpdate, EmployeeCreate
from app.models import User, UserRole


class TestPasswordHashing:
    """Tests for password hashing utilities."""
    
    def test_password_hash_creates_different_hash(self):
        """Password hashing should create a hash different from original."""
        password = "testpassword123"
        hashed = get_password_hash(password)
        
        assert hashed != password
        assert len(hashed) > 0
    
    def test_password_verification_succeeds_with_correct_password(self):
        """Verification should succeed with correct password."""
        password = "testpassword123"
        hashed = get_password_hash(password)
        
        assert verify_password(password, hashed) is True
    
    def test_password_verification_fails_with_wrong_password(self):
        """Verification should fail with incorrect password."""
        password = "testpassword123"
        hashed = get_password_hash(password)
        
        assert verify_password("wrongpassword", hashed) is False


class TestUserCRUD:
    """Tests for User CRUD operations."""
    
    def test_create_user(self, db_session: Session, sample_user_data: dict):
        """Creating a user should persist to database."""
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        assert user.id is not None
        assert user.email == sample_user_data["email"]
        assert user.first_name == sample_user_data["first_name"]
        assert user.last_name == sample_user_data["last_name"]
        assert user.role == UserRole.EMPLOYEE
        assert user.is_active is True
    
    def test_get_user_by_id(self, db_session: Session, sample_user_data: dict):
        """Should retrieve user by ID."""
        user_data = UserCreate(**sample_user_data)
        created_user = create_user(db_session, user_data)
        
        retrieved_user = get_user(db_session, created_user.id)
        
        assert retrieved_user is not None
        assert retrieved_user.id == created_user.id
        assert retrieved_user.email == created_user.email
    
    def test_get_user_by_email(self, db_session: Session, sample_user_data: dict):
        """Should retrieve user by email."""
        user_data = UserCreate(**sample_user_data)
        created_user = create_user(db_session, user_data)
        
        retrieved_user = get_user_by_email(db_session, sample_user_data["email"])
        
        assert retrieved_user is not None
        assert retrieved_user.id == created_user.id
    
    def test_get_nonexistent_user_returns_none(self, db_session: Session):
        """Should return None for non-existent user."""
        user = get_user(db_session, 99999)
        assert user is None
    
    def test_update_user(self, db_session: Session, sample_user_data: dict):
        """Should update user fields."""
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        update_data = UserUpdate(first_name="Updated", phone="5555555555")
        updated_user = update_user(db_session, user.id, update_data)
        
        assert updated_user is not None
        assert updated_user.first_name == "Updated"
        assert updated_user.phone == "5555555555"
        assert updated_user.last_name == sample_user_data["last_name"]  # Unchanged
    
    def test_delete_user_deactivates(self, db_session: Session, sample_user_data: dict):
        """Deleting a user should deactivate, not remove."""
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        result = delete_user(db_session, user.id)
        
        assert result is True
        
        # User should still exist but be inactive
        deactivated_user = get_user(db_session, user.id)
        assert deactivated_user is not None
        assert deactivated_user.is_active is False


class TestEmployeeCRUD:
    """Tests for Employee CRUD operations."""
    
    def test_create_employee(self, db_session: Session, sample_user_data: dict, sample_employee_data: dict):
        """Creating employee details should persist to database."""
        # First create a user
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        # Create employee details
        employee_data = EmployeeCreate(user_id=user.id, **sample_employee_data)
        employee = create_employee(db_session, employee_data)
        
        assert employee.id is not None
        assert employee.user_id == user.id
        assert employee.position == sample_employee_data["position"]
        assert employee.hourly_rate == sample_employee_data["hourly_rate"]
    
    def test_get_employee_by_user_id(self, db_session: Session, sample_user_data: dict, sample_employee_data: dict):
        """Should retrieve employee by user ID."""
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        employee_data = EmployeeCreate(user_id=user.id, **sample_employee_data)
        created_employee = create_employee(db_session, employee_data)
        
        retrieved = get_employee_by_user_id(db_session, user.id)
        
        assert retrieved is not None
        assert retrieved.id == created_employee.id


class TestUserAPI:
    """Tests for User API endpoints."""
    
    def test_health_check(self, client: TestClient):
        """Health endpoint should return healthy status."""
        response = client.get("/api/v1/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "user-service"
    
    def test_create_user_endpoint(self, client: TestClient, sample_user_data: dict):
        """POST /users should create a new user."""
        response = client.post("/api/v1/users", json=sample_user_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data["email"] == sample_user_data["email"]
        assert "id" in data
        assert "password" not in data  # Password should not be in response
    
    def test_create_duplicate_user_fails(self, client: TestClient, sample_user_data: dict):
        """Creating user with existing email should fail."""
        # Create first user
        client.post("/api/v1/users", json=sample_user_data)
        
        # Try to create duplicate
        response = client.post("/api/v1/users", json=sample_user_data)
        
        assert response.status_code == 409
    
    def test_get_user_endpoint(self, client: TestClient, sample_user_data: dict):
        """GET /users/{id} should return user data."""
        # Create user
        create_response = client.post("/api/v1/users", json=sample_user_data)
        user_id = create_response.json()["id"]
        
        # Get user
        response = client.get(f"/api/v1/users/{user_id}")
        
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == user_id
        assert data["email"] == sample_user_data["email"]
    
    def test_get_nonexistent_user_returns_404(self, client: TestClient):
        """GET /users/{id} should return 404 for non-existent user."""
        response = client.get("/api/v1/users/99999")
        
        assert response.status_code == 404
    
    def test_update_user_endpoint(self, client: TestClient, sample_user_data: dict):
        """PUT /users/{id} should update user data."""
        # Create user
        create_response = client.post("/api/v1/users", json=sample_user_data)
        user_id = create_response.json()["id"]
        
        # Update user
        update_data = {"first_name": "UpdatedName"}
        response = client.put(f"/api/v1/users/{user_id}", json=update_data)
        
        assert response.status_code == 200
        data = response.json()
        assert data["first_name"] == "UpdatedName"
    
    def test_delete_user_endpoint(self, client: TestClient, sample_user_data: dict):
        """DELETE /users/{id} should deactivate user."""
        # Create user
        create_response = client.post("/api/v1/users", json=sample_user_data)
        user_id = create_response.json()["id"]
        
        # Delete user
        response = client.delete(f"/api/v1/users/{user_id}")
        
        assert response.status_code == 204
        
        # Verify user is deactivated
        get_response = client.get(f"/api/v1/users/{user_id}")
        assert get_response.json()["is_active"] is False
    
    def test_list_users_endpoint(self, client: TestClient, sample_user_data: dict):
        """GET /users should return paginated user list."""
        # Create a user
        client.post("/api/v1/users", json=sample_user_data)
        
        # List users
        response = client.get("/api/v1/users")
        
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert len(data["items"]) >= 1


class TestEmployeeAPI:
    """Tests for Employee API endpoints."""
    
    def test_create_employee_endpoint(
        self, 
        client: TestClient, 
        sample_user_data: dict, 
        sample_employee_data: dict
    ):
        """POST /employees should create employee details."""
        # Create user first
        user_response = client.post("/api/v1/users", json=sample_user_data)
        user_id = user_response.json()["id"]
        
        # Create employee details
        employee_data = {**sample_employee_data, "user_id": user_id}
        response = client.post("/api/v1/employees", json=employee_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data["user_id"] == user_id
        assert data["position"] == sample_employee_data["position"]
    
    def test_get_employee_endpoint(
        self, 
        client: TestClient, 
        sample_user_data: dict, 
        sample_employee_data: dict
    ):
        """GET /employees/{id} should return employee data."""
        # Create user and employee
        user_response = client.post("/api/v1/users", json=sample_user_data)
        user_id = user_response.json()["id"]
        
        employee_data = {**sample_employee_data, "user_id": user_id}
        employee_response = client.post("/api/v1/employees", json=employee_data)
        employee_id = employee_response.json()["id"]
        
        # Get employee
        response = client.get(f"/api/v1/employees/{employee_id}")
        
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == employee_id


# ==============================================================================
# Email Validation & Duplicate Detection
# ==============================================================================

class TestEmailValidationAndDuplicates:
    """
    Tests for email validation and edge cases.
    
    Following industry best practices for user management systems
    that prevent data integrity issues and improve user experience.
    """

    def test_invalid_email_format_rejected(self, client: TestClient):
        """
        Malformed email addresses must be rejected.
        
        Validates email format at API boundary to prevent
        storing invalid data that could cause issues later.
        """
        invalid_emails = [
            "notanemail",
            "@nodomain.com",
            "user@",
            "user @domain.com",
            "user@domain",
            "",
        ]
        
        for invalid_email in invalid_emails:
            response = client.post(
                "/api/v1/users",
                json={
                    "email": invalid_email,
                    "password": "password123",
                    "first_name": "Test",
                    "last_name": "User",
                    "role": "employee",
                    "owner_id": 1,
                },
            )
            # Should fail validation
            assert response.status_code == 422, f"Failed for: {invalid_email}"


# ==============================================================================
# User Role & Permission Tests
# ==============================================================================

class TestUserRolesAndPermissions:
    """
    Tests for user role management and validation.
    
    Ensures role-based access control (RBAC) data integrity
    at the database layer.
    """

    def test_create_owner_without_owner_id(
        self, db_session: Session, sample_user_data: dict
    ):
        """
        Creating an owner user should not require owner_id.
        
        Owners are top-level entities in the hierarchy and
        should not reference another owner (their owner_id is NULL).
        """
        owner_data = {
            **sample_user_data,
            "role": "owner",
            "owner_id": None,  # Owners have no parent owner
        }
        user_data = UserCreate(**owner_data)
        user = create_user(db_session, user_data)
        
        assert user.role == UserRole.OWNER
        assert user.owner_id is None

    def test_user_role_cannot_be_invalid(self, client: TestClient):
        """
        Invalid role values must be rejected.
        
        Ensures only predefined roles (owner, admin, employee)
        can be assigned, maintaining RBAC integrity.
        """
        response = client.post(
            "/api/v1/users",
            json={
                "email": "test@test.com",
                "password": "password123",
                "first_name": "Test",
                "last_name": "User",
                "role": "superadmin",  # Invalid role
                "owner_id": 1,
            },
        )
        # Should fail validation
        assert response.status_code == 422


# ==============================================================================
# User Lifecycle & State Management
# ==============================================================================

class TestUserLifecycleManagement:
    """
    Tests for user activation, deactivation, and state transitions.
    
    Critical for proper user account management in production systems.
    """

    def test_newly_created_user_is_active(
        self, db_session: Session, sample_user_data: dict
    ):
        """
        Users should be active by default when created.
        
        Ensures new users can immediately log in unless explicitly
        deactivated by administrators.
        """
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        assert user.is_active is True

    def test_deactivated_user_retrieval(
        self, db_session: Session, sample_user_data: dict
    ):
        """
        Deactivated users should still be retrievable (soft delete).
        
        Maintains data integrity and audit trails. Hard deletes
        should be avoided in production to preserve historical data.
        """
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        # Deactivate user
        delete_user(db_session, user.id)
        
        # User should still exist but be inactive
        retrieved = get_user(db_session, user.id)
        assert retrieved is not None
        assert retrieved.is_active is False
        assert retrieved.id == user.id

    def test_reactivate_deactivated_user(
        self, db_session: Session, sample_user_data: dict
    ):
        """
        Deactivated users should be reactivatable.
        
        Supports business scenarios where accounts are temporarily
        disabled and later restored without losing data.
        """
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        # Deactivate
        delete_user(db_session, user.id)
        
        # Reactivate via update
        update_data = UserUpdate(is_active=True)
        reactivated = update_user(db_session, user.id, update_data)
        
        assert reactivated.is_active is True


# ==============================================================================
# Employee-User Relationship Tests
# ==============================================================================

class TestEmployeeUserRelationship:
    """
    Tests for the one-to-one relationship between users and employees.
    
    Ensures referential integrity and proper cascading behavior.
    """

    def test_employee_cannot_exist_without_user(
        self, client: TestClient, sample_employee_data: dict
    ):
        """
        Creating employee details for non-existent user must fail.
        
        Enforces foreign key constraint, ensuring data integrity.
        """
        invalid_employee_data = {
            **sample_employee_data,
            "user_id": 99999,  # Non-existent user
        }
        response = client.post("/api/v1/employees", json=invalid_employee_data)
        assert response.status_code == 404

    def test_one_user_can_have_only_one_employee_record(
        self, client: TestClient, sample_user_data: dict, sample_employee_data: dict
    ):
        """
        A user can have only one employee record (one-to-one relationship).
        
        Prevents duplicate employee profiles which would cause
        data integrity and business logic issues.
        """
        # Create user
        user_response = client.post("/api/v1/users", json=sample_user_data)
        user_id = user_response.json()["id"]
        
        # Create first employee record
        employee_data = {**sample_employee_data, "user_id": user_id}
        response1 = client.post("/api/v1/employees", json=employee_data)
        assert response1.status_code == 201
        
        # Attempt to create second employee record for same user
        response2 = client.post("/api/v1/employees", json=employee_data)
        # Should fail due to unique constraint
        assert response2.status_code == 400

    def test_employee_data_is_optional_for_users(
        self, db_session: Session, sample_user_data: dict
    ):
        """
        Not all users need employee details (e.g., owners, admins).
        
        Supports flexible user management where employee-specific
        data (hourly rate, skills) is only for field workers.
        """
        user_data = UserCreate(**sample_user_data)
        user = create_user(db_session, user_data)
        
        # User should exist without employee record
        assert user.id is not None
        
        # Fetching employee details should return None
        employee = get_employee_by_user_id(db_session, user.id)
        assert employee is None


# ==============================================================================
# Query Performance & Pagination Tests
# ==============================================================================

class TestUserQueryAndPagination:
    """
    Tests for efficient querying, filtering, and pagination.
    
    Ensures application can handle large datasets efficiently.
    """

    def test_list_users_with_pagination(
        self, client: TestClient, sample_user_data: dict
    ):
        """
        User listing must support pagination for large datasets.
        
        Critical for scalability - prevents loading thousands of
        records into memory at once.
        """
        # Create multiple users
        for i in range(5):
            user_data = {
                **sample_user_data,
                "email": f"user{i}@test.com",
            }
            client.post("/api/v1/users", json=user_data)
        
        # Request with pagination
        response = client.get("/api/v1/users?skip=0&limit=3")
        assert response.status_code == 200
        
        data = response.json()
        assert len(data["items"]) <= 3
        assert data["total"] >= 5

    def test_list_users_by_owner_id(
        self, client: TestClient, sample_user_data: dict
    ):
        """
        Users must be filterable by owner_id for tenant isolation.
        
        Ensures API supports multi-tenant queries at the database layer.
        """
        # Create users for different owners
        owner1_data = {**sample_user_data, "owner_id": 1, "email": "user1@test.com"}
        owner2_data = {**sample_user_data, "owner_id": 2, "email": "user2@test.com"}
        
        client.post("/api/v1/users", json=owner1_data)
        client.post("/api/v1/users", json=owner2_data)
        
        # Filter by owner_id
        response = client.get("/api/v1/users?owner_id=1")
        assert response.status_code == 200
        
        # All returned users should belong to owner_id=1
        data = response.json()
        for user in data["items"]:
            assert user["owner_id"] == 1

    def test_list_users_with_role_filter(
        self, client: TestClient, sample_user_data: dict
    ):
        """
        Users should be filterable by role.
        
        Supports administrative UIs that need to display only
        employees, admins, or owners separately.
        """
        # Create users with different roles
        employee_data = {**sample_user_data, "role": "employee", "email": "emp@test.com"}
        admin_data = {**sample_user_data, "role": "admin", "email": "admin@test.com"}
        
        client.post("/api/v1/users", json=employee_data)
        client.post("/api/v1/users", json=admin_data)
        
        # Filter by role
        response = client.get("/api/v1/users?role=employee")
        assert response.status_code == 200
        
        # All returned users should have employee role
        data = response.json()
        for user in data["items"]:
            assert user["role"] == "employee"