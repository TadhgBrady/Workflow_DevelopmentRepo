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
