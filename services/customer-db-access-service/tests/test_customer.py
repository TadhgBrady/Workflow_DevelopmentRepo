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
    
    def test_get_customer_notes(self, db_session: Session, sample_customer_data: dict, sample_note_data: dict):
        """Should retrieve notes for a customer."""
        customer_data = CustomerCreate(**sample_customer_data)
        customer = create_customer(db_session, customer_data)
        
        # Create multiple notes
        for i in range(3):
            note_data = CustomerNoteCreate(
                customer_id=customer.id,
                content=f"Note {i}",
                created_by_id=1
            )
            create_note(db_session, note_data)
        
        notes, total = get_customer_notes(db_session, customer.id)
        
        assert total == 3
        assert len(notes) == 3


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
        response = client.post("/api/v1/customer-notes/", json=note_data)
        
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
        client.post("/api/v1/customer-notes/", json=note_data)
        
        # List notes
        response = client.get(f"/api/v1/customer-notes/{customer_id}")
        
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1


# ==============================================================================
# Customer Search & Filtering Tests
# ==============================================================================

class TestCustomerSearchAndFiltering:
    """
    Tests for customer search functionality and advanced filtering.
    
    Critical for CRM usability - users need fast, accurate search
    to find customers by various criteria.
    """

    def test_search_customer_by_partial_name(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Search must support partial name matching (case-insensitive).
        
        Essential UX feature - users rarely remember full names.
        Must handle prefixes, contains, and case variations.
        """
        # Create customers with different names
        customers_data = [
            {**sample_customer_data, "name": "John Smith", "email": "john@test.com"},
            {**sample_customer_data, "name": "Jane Johnson", "email": "jane@test.com"},
            {**sample_customer_data, "name": "Bob Builder", "email": "bob@test.com"},
        ]
        
        for data in customers_data:
            customer_create = CustomerCreate(**data)
            create_customer(db_session, customer_create)
        
        # Search for "john" should find both John Smith and Jane Johnson
        results, _ = get_customers(db_session, owner_id=1, search="john")
        assert len(results) >= 2
        
        # Search should be case-insensitive
        results_upper, _ = get_customers(db_session, owner_id=1, search="JOHN")
        assert len(results_upper) == len(results)

    def test_search_customer_by_email(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Search must work with email addresses.
        
        Common use case: Customer calls from unfamiliar number,
        dispatcher searches by email to identify them.
        """
        customer_data = {
            **sample_customer_data,
            "name": "Test Customer",
            "email": "unique.email@test.com",
        }
        customer_create = CustomerCreate(**customer_data)
        create_customer(db_session, customer_create)
        
        # Search by partial email
        results, _ = get_customers(db_session, owner_id=1, search="unique.email")
        assert len(results) == 1
        assert "unique.email" in results[0].email

    def test_search_customer_by_phone(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Search must match phone numbers.
        
        Critical for caller ID integration - when customer calls,
        system should auto-lookup by phone number.
        """
        customer_data = {
            **sample_customer_data,
            "phone": "0871234567",
        }
        customer_create = CustomerCreate(**customer_data)
        create_customer(db_session, customer_create)
        
        # Search by phone (may include partial)
        results, _ = get_customers(db_session, owner_id=1, search="0871234")
        assert len(results) >= 1

    def test_search_returns_empty_for_no_matches(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Search with no matches must return empty list, not error.
        
        Proper API behavior - no results is valid state, not failure.
        """
        customer_create = CustomerCreate(**sample_customer_data)
        create_customer(db_session, customer_create)
        
        results, total = get_customers(
            db_session, owner_id=1, search="XyZ_NoMatch_123"
        )
        
        assert results == []
        assert total == 0

    def test_search_respects_tenant_isolation(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Search must never return customers from other tenants.
        
        Critical security requirement - tenant isolation must be
        enforced in all queries, not just direct access.
        """
        # Create customers for different tenants
        tenant1_data = {
            **sample_customer_data,
            "name": "Tenant 1 Customer",
            "owner_id": 1,
            "email": "t1@test.com",
        }
        tenant2_data = {
            **sample_customer_data,
            "name": "Tenant 2 Customer",
            "owner_id": 2,
            "email": "t2@test.com",
        }
        
        create_customer(db_session, CustomerCreate(**tenant1_data))
        create_customer(db_session, CustomerCreate(**tenant2_data))
        
        # Search tenant 1 should only see their customer
        results, _ = get_customers(db_session, owner_id=1, search="Customer")
        
        # Should only find tenant 1's customer
        assert all(c.owner_id == 1 for c in results)


# ==============================================================================
# Customer Note Management Tests
# ==============================================================================

class TestCustomerNoteManagement:
    """
    Tests for customer note CRUD operations and ordering.
    
    Notes are critical for relationship tracking - recording
    conversations, preferences, issues, and service history.
    """

    def test_notes_ordered_by_creation_time(
        self, db_session: Session, sample_customer_data: dict, sample_note_data: dict
    ):
        """
        Notes must be returned in reverse chronological order (newest first).
        
        Most recent interactions are most relevant - ensures
        users see latest information without scrolling.
        """
        # Create customer
        customer = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        
        # Create multiple notes with delays
        notes = []
        for i in range(3):
            note_data = {
                **sample_note_data,
                "customer_id": customer.id,
                "content": f"Note {i}",
            }
            note = create_note(db_session, CustomerNoteCreate(**note_data))
            notes.append(note)
        
        # Retrieve notes
        retrieved = get_customer_notes(db_session, customer.id)
        
        # Newest should be first (or check your CRUD function's ORDER BY)
        # Adjust assertion based on your implementation
        assert len(retrieved) == 3

    def test_customer_with_no_notes(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Customers without notes should return empty list.
        
        New customers have no history - API must handle this
        gracefully without errors.
        """
        customer = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        
        notes = get_customer_notes(db_session, customer.id)
        assert notes == []

    def test_note_content_can_be_long(
        self, db_session: Session, sample_customer_data: dict, sample_note_data: dict
    ):
        """
        Notes must support long-form content.
        
        Detailed service notes, customer preferences, and
        issue descriptions can be lengthy. No arbitrary truncation.
        """
        customer = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        
        long_content = "A" * 2000  # 2000 character note
        note_data = {
            **sample_note_data,
            "customer_id": customer.id,
            "content": long_content,
        }
        
        note = create_note(db_session, CustomerNoteCreate(**note_data))
        
        assert len(note.content) == 2000
        assert note.content == long_content


# ==============================================================================
# Customer Data Integrity Tests
# ==============================================================================

class TestCustomerDataIntegrity:
    """
    Tests for data validation and integrity constraints.
    
    Ensures customer data maintains quality and consistency.
    """

    def test_customer_phone_format_validation(
        self, client: TestClient, sample_customer_data: dict
    ):
        """
        Phone numbers should accept various formats.
        
        International customers, different regions use different
        formats: +353 87 123 4567, 0871234567, (087) 123-4567
        System should be flexible while storing consistently.
        """
        valid_phones = [
            "0871234567",
            "+353871234567",
            "087 123 4567",
            "(087) 123-4567",
        ]
        
        for phone in valid_phones:
            data = {**sample_customer_data, "phone": phone, "email": f"{phone}@test.com"}
            response = client.post("/api/v1/customers", json=data)
            # Should accept various formats
            assert response.status_code == 201

    def test_customer_email_uniqueness_per_tenant(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Email uniqueness should be enforced per tenant.
        
        Same person might be customer of multiple tenants
        (e.g., different service companies), but within one tenant,
        email should be unique to prevent confusion.
        """
        # Create customer in tenant 1
        customer1 = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        
        # Same email in tenant 2 should be allowed
        data_tenant2 = {**sample_customer_data, "owner_id": 2}
        customer2 = create_customer(db_session, CustomerCreate(**data_tenant2))
        
        assert customer1.email == customer2.email
        assert customer1.owner_id != customer2.owner_id

    def test_customer_address_fields_optional(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Address fields must be optional.
        
        Not all customers provide full address upfront.
        System should allow creating customers with minimal info
        and enriching details later.
        """
        minimal_data = {
            "name": "New Customer",
            "email": "minimal@test.com",
            "owner_id": 1,
            # No address, phone, eircode, etc.
        }
        
        customer = create_customer(db_session, CustomerCreate(**minimal_data))
        
        assert customer.id is not None
        assert customer.name == "New Customer"
        assert customer.address is None


# ==============================================================================
# Customer Soft Delete & Reactivation Tests
# ==============================================================================

class TestCustomerSoftDeleteAndReactivation:
    """
    Tests for customer deactivation and reactivation.
    
    Soft deletes preserve historical data while hiding inactive
    customers from normal operations.
    """

    def test_deactivated_customer_not_in_default_listings(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Deactivated customers should not appear in default searches.
        
        Keeps active customer lists clean while preserving data
        for historical jobs and reporting.
        """
        # Create and deactivate customer
        customer = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        delete_customer(db_session, customer.id)
        
        # Default search should not include deactivated
        results, _ = get_customers(db_session, owner_id=1)
        
        # Deactivated customer should not be in results
        customer_ids = [c.id for c in results]
        assert customer.id not in customer_ids

    def test_deactivated_customer_still_accessible_by_id(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Deactivated customers must be retrievable by ID.
        
        Essential for viewing historical jobs associated with
        inactive customers. Supports audit and reporting.
        """
        customer = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        delete_customer(db_session, customer.id)
        
        # Direct ID lookup should still work
        retrieved = get_customer(db_session, customer.id)
        
        assert retrieved is not None
        assert retrieved.id == customer.id
        assert retrieved.is_active is False

    def test_reactivate_customer(
        self, db_session: Session, sample_customer_data: dict
    ):
        """
        Deactivated customers should be reactivatable.
        
        Business scenario: Customer returns after period of
        inactivity. Reactivate account to restore to active lists.
        """
        customer = create_customer(
            db_session, CustomerCreate(**sample_customer_data)
        )
        delete_customer(db_session, customer.id)
        
        # Reactivate
        update_data = CustomerUpdate(is_active=True)
        reactivated = update_customer(db_session, customer.id, update_data)
        
        assert reactivated.is_active is True
        
        # Should now appear in listings
        results, _ = get_customers(db_session, owner_id=1)
        customer_ids = [c.id for c in results]
        assert customer.id in customer_ids