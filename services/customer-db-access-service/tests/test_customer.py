"""
Unit tests for Customer Service.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.crud import (
    create_customer, get_customer, get_customers, update_customer, delete_customer,
    create_note, get_customer_notes
)
from app.schemas import CustomerCreate, CustomerUpdate, CustomerNoteCreate
from app.models import Customer


class TestCustomerCRUD:
    """Tests for Customer CRUD operations."""
    
    def test_create_customer(self, db_session: Session, sample_customer_data: dict):
        """Creating a customer should persist to database."""
        customer_data = CustomerCreate(**sample_customer_data)
        customer = create_customer(db_session, customer_data)
        
        assert customer.id is not None
        assert customer.name == sample_customer_data["name"]
        assert customer.email == sample_customer_data["email"]
        assert customer.owner_id == sample_customer_data["owner_id"]
        assert customer.is_active is True
    
    def test_get_customer_by_id(self, db_session: Session, sample_customer_data: dict):
        """Should retrieve customer by ID."""
        customer_data = CustomerCreate(**sample_customer_data)
        created = create_customer(db_session, customer_data)
        
        retrieved = get_customer(db_session, created.id)
        
        assert retrieved is not None
        assert retrieved.id == created.id
        assert retrieved.name == created.name
    
    def test_get_customers_with_search(self, db_session: Session, sample_customer_data: dict):
        """Should filter customers by search term."""
        # Create customer
        customer_data = CustomerCreate(**sample_customer_data)
        create_customer(db_session, customer_data)
        
        # Search by name
        customers, total = get_customers(db_session, owner_id=1, search="John")
        
        assert total == 1
        assert len(customers) == 1
        assert "John" in customers[0].name
    
    def test_update_customer(self, db_session: Session, sample_customer_data: dict):
        """Should update customer fields."""
        customer_data = CustomerCreate(**sample_customer_data)
        customer = create_customer(db_session, customer_data)
        
        update_data = CustomerUpdate(name="Jane Smith", phone="0877654321")
        updated = update_customer(db_session, customer.id, update_data)
        
        assert updated is not None
        assert updated.name == "Jane Smith"
        assert updated.phone == "0877654321"
        assert updated.email == sample_customer_data["email"]  # Unchanged
    
    def test_delete_customer_deactivates(self, db_session: Session, sample_customer_data: dict):
        """Deleting a customer should deactivate, not remove."""
        customer_data = CustomerCreate(**sample_customer_data)
        customer = create_customer(db_session, customer_data)
        
        result = delete_customer(db_session, customer.id)
        
        assert result is True
        
        deactivated = get_customer(db_session, customer.id)
        assert deactivated is not None
        assert deactivated.is_active is False


class TestCustomerNoteCRUD:
    """Tests for Customer Note CRUD operations."""
    
    def test_create_note(self, db_session: Session, sample_customer_data: dict, sample_note_data: dict):
        """Creating a note should persist to database."""
        # Create customer first
        customer_data = CustomerCreate(**sample_customer_data)
        customer = create_customer(db_session, customer_data)
        
        # Create note
        note_data = CustomerNoteCreate(customer_id=customer.id, **sample_note_data)
        note = create_note(db_session, note_data)
        
        assert note.id is not None
        assert note.customer_id == customer.id
        assert note.content == sample_note_data["content"]
        assert note.is_pinned == sample_note_data["is_pinned"]
    
    def test_get_customer_notes(self, db_session: Session, sample_customer_data: dict, sample_note_data: dict):
        """Should retrieve notes for a customer."""
        customer_data = CustomerCreate(**sample_customer_data)
        customer = create_customer(db_session, customer_data)
        
        # Create multiple notes
        for i in range(3):
            note_data = CustomerNoteCreate(
                customer_id=customer.id,
                content=f"Note {i}",
                is_pinned=(i == 0),
                created_by_id=1
            )
            create_note(db_session, note_data)
        
        notes, total = get_customer_notes(db_session, customer.id)
        
        assert total == 3
        assert len(notes) == 3
        # Pinned note should be first
        assert notes[0].is_pinned is True


class TestCustomerAPI:
    """Tests for Customer API endpoints."""
    
    def test_health_check(self, client: TestClient):
        """Health endpoint should return healthy status."""
        response = client.get("/api/v1/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "customer-service"
    
    def test_create_customer_endpoint(self, client: TestClient, sample_customer_data: dict):
        """POST /customers should create a new customer."""
        response = client.post("/api/v1/customers", json=sample_customer_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == sample_customer_data["name"]
        assert "id" in data
    
    def test_get_customer_endpoint(self, client: TestClient, sample_customer_data: dict):
        """GET /customers/{id} should return customer data."""
        # Create customer
        create_response = client.post("/api/v1/customers", json=sample_customer_data)
        customer_id = create_response.json()["id"]
        
        # Get customer
        response = client.get(f"/api/v1/customers/{customer_id}")
        
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == customer_id
        assert data["name"] == sample_customer_data["name"]
    
    def test_list_customers_requires_owner_id(self, client: TestClient):
        """GET /customers should require owner_id parameter."""
        response = client.get("/api/v1/customers")
        
        assert response.status_code == 422  # Validation error
    
    def test_list_customers_with_owner_id(self, client: TestClient, sample_customer_data: dict):
        """GET /customers should return customers for owner."""
        # Create customer
        client.post("/api/v1/customers", json=sample_customer_data)
        
        # List customers
        response = client.get("/api/v1/customers?owner_id=1")
        
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert len(data["items"]) >= 1
    
    def test_update_customer_endpoint(self, client: TestClient, sample_customer_data: dict):
        """PUT /customers/{id} should update customer data."""
        # Create customer
        create_response = client.post("/api/v1/customers", json=sample_customer_data)
        customer_id = create_response.json()["id"]
        
        # Update customer
        update_data = {"name": "Updated Name"}
        response = client.put(f"/api/v1/customers/{customer_id}", json=update_data)
        
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
    
    def test_delete_customer_endpoint(self, client: TestClient, sample_customer_data: dict):
        """DELETE /customers/{id} should deactivate customer."""
        # Create customer
        create_response = client.post("/api/v1/customers", json=sample_customer_data)
        customer_id = create_response.json()["id"]
        
        # Delete customer
        response = client.delete(f"/api/v1/customers/{customer_id}")
        
        assert response.status_code == 204
        
        # Verify customer is deactivated
        get_response = client.get(f"/api/v1/customers/{customer_id}")
        assert get_response.json()["is_active"] is False


class TestCustomerNoteAPI:
    """Tests for Customer Note API endpoints."""
    
    def test_create_note_endpoint(
        self, 
        client: TestClient, 
        sample_customer_data: dict,
        sample_note_data: dict
    ):
        """POST /customers/{id}/notes should create a note."""
        # Create customer
        customer_response = client.post("/api/v1/customers", json=sample_customer_data)
        customer_id = customer_response.json()["id"]
        
        # Create note
        note_data = {**sample_note_data, "customer_id": customer_id}
        response = client.post(f"/api/v1/customers/{customer_id}/notes", json=note_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data["customer_id"] == customer_id
        assert data["content"] == sample_note_data["content"]
    
    def test_list_notes_endpoint(
        self,
        client: TestClient,
        sample_customer_data: dict,
        sample_note_data: dict
    ):
        """GET /customers/{id}/notes should return notes."""
        # Create customer and note
        customer_response = client.post("/api/v1/customers", json=sample_customer_data)
        customer_id = customer_response.json()["id"]
        
        note_data = {**sample_note_data, "customer_id": customer_id}
        client.post(f"/api/v1/customers/{customer_id}/notes", json=note_data)
        
        # List notes
        response = client.get(f"/api/v1/customers/{customer_id}/notes")
        
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
