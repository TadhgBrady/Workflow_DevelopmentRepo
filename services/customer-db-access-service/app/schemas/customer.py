"""
Pydantic schemas for Customer service API.

Defines request/response models for customer operations.
"""

from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, EmailStr, Field, ConfigDict


# ==============================================================================
# Base Schemas
# ==============================================================================

class CustomerBase(BaseModel):
    """
    Base customer schema with common fields.
    """
    name: str = Field(..., min_length=1, max_length=200)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = Field(None, max_length=500)
    city: Optional[str] = Field(None, max_length=100)
    eircode: Optional[str] = Field(None, max_length=20)
    reminder_email: bool = True
    reminder_sms: bool = False
    reminder_whatsapp: bool = False


class CustomerNoteBase(BaseModel):
    """Base customer note schema."""
    content: str = Field(..., min_length=1)
    is_pinned: bool = False


# ==============================================================================
# Create Schemas (Input)
# ==============================================================================

class CustomerCreate(CustomerBase):
    """
    Schema for creating a new customer.
    """
    owner_id: int
    metadata_json: Optional[dict[str, Any]] = None


class CustomerNoteCreate(CustomerNoteBase):
    """Schema for creating a customer note."""
    customer_id: int
    created_by_id: int


# ==============================================================================
# Update Schemas (Input)
# ==============================================================================

class CustomerUpdate(BaseModel):
    """
    Schema for updating customer fields.
    All fields are optional to allow partial updates.
    """
    model_config = ConfigDict(extra="forbid")
    
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = Field(None, max_length=500)
    city: Optional[str] = Field(None, max_length=100)
    eircode: Optional[str] = Field(None, max_length=20)
    reminder_email: Optional[bool] = None
    reminder_sms: Optional[bool] = None
    reminder_whatsapp: Optional[bool] = None
    is_active: Optional[bool] = None
    metadata_json: Optional[dict[str, Any]] = None


class CustomerNoteUpdate(BaseModel):
    """Schema for updating customer note."""
    model_config = ConfigDict(extra="forbid")
    
    content: Optional[str] = Field(None, min_length=1)
    is_pinned: Optional[bool] = None


# ==============================================================================
# Response Schemas (Output)
# ==============================================================================

class CustomerNoteResponse(CustomerNoteBase):
    """Schema for customer note API responses."""
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    customer_id: int
    created_by_id: int
    created_at: datetime
    updated_at: datetime


class CustomerResponse(CustomerBase):
    """
    Schema for customer API responses.
    """
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    owner_id: int
    is_active: bool
    metadata_json: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime


class CustomerWithNotesResponse(CustomerResponse):
    """Customer response including notes."""
    notes: List[CustomerNoteResponse] = []


class CustomerListResponse(BaseModel):
    """Paginated customer list response."""
    items: List[CustomerResponse]
    total: int
    page: int
    per_page: int
    pages: int


# ==============================================================================
# Search/Filter Schemas
# ==============================================================================

class CustomerSearchParams(BaseModel):
    """Parameters for searching customers."""
    query: Optional[str] = None  # Search in name, email, phone
    is_active: Optional[bool] = None
    city: Optional[str] = None
