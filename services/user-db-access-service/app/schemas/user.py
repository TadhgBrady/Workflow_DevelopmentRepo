"""
Pydantic schemas for User service API.

Defines request/response models for user and employee operations.
These schemas handle validation and serialization.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, EmailStr, Field, ConfigDict

from ..models.user import UserRole


# ==============================================================================
# Company Schemas
# ==============================================================================

class CompanyBase(BaseModel):
    """Base company schema with common fields."""
    name: str = Field(..., min_length=1, max_length=255)
    address: Optional[str] = None
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    eircode: Optional[str] = Field(None, max_length=10)
    logo_url: Optional[str] = Field(None, max_length=500)


class CompanyCreate(CompanyBase):
    """Schema for creating a new company."""
    pass


class CompanyUpdate(BaseModel):
    """Schema for updating company fields. All fields optional."""
    model_config = ConfigDict(extra="forbid")
    
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    address: Optional[str] = None
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    eircode: Optional[str] = Field(None, max_length=10)
    logo_url: Optional[str] = Field(None, max_length=500)
    is_active: Optional[bool] = None


class CompanyResponse(CompanyBase):
    """Schema for company API responses."""
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ==============================================================================
# Base Schemas
# ==============================================================================

class UserBase(BaseModel):
    """
    Base user schema with common fields.
    
    Used as foundation for create/update/response schemas.
    """
    email: EmailStr
    first_name: str = Field(..., min_length=1, max_length=255)
    last_name: str = Field(..., min_length=1, max_length=255)
    phone: Optional[str] = Field(None, max_length=50)
    role: UserRole = UserRole.EMPLOYEE


class EmployeeBase(BaseModel):
    """Base employee schema with common fields."""
    department: Optional[str] = Field(None, max_length=100)
    position: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=50)
    hire_date: Optional[datetime] = None
    hourly_rate: Optional[float] = Field(None, ge=0, description="Hourly rate in currency units")
    skills: Optional[str] = Field(None, description="Comma-separated list of skills")
    notes: Optional[str] = Field(None, description="Additional notes about employee")
    is_active: bool = True


# ==============================================================================
# Create Schemas (Input)
# ==============================================================================

class UserCreate(UserBase):
    """
    Schema for creating a new user.
    
    Includes password field for registration.
    """
    password: str = Field(..., min_length=8, max_length=100)
    owner_id: Optional[int] = None  # If creating an employee under an owner
    company_id: Optional[int] = None  # The company this user belongs to


class EmployeeCreate(EmployeeBase):
    """Schema for creating employee details."""
    user_id: int
    owner_id: int


# ==============================================================================
# Update Schemas (Input)
# ==============================================================================

class UserUpdate(BaseModel):
    """
    Schema for updating user fields.
    
    All fields are optional to allow partial updates.
    """
    model_config = ConfigDict(extra="forbid")
    
    email: Optional[EmailStr] = None
    first_name: Optional[str] = Field(None, min_length=1, max_length=255)
    last_name: Optional[str] = Field(None, min_length=1, max_length=255)
    phone: Optional[str] = Field(None, max_length=50)
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None


class EmployeeUpdate(BaseModel):
    """Schema for updating employee details."""
    model_config = ConfigDict(extra="forbid")
    
    department: Optional[str] = Field(None, max_length=100)
    position: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=50)
    hire_date: Optional[datetime] = None
    hourly_rate: Optional[float] = Field(None, ge=0)
    skills: Optional[str] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None


class PasswordUpdate(BaseModel):
    """Schema for password change."""
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=100)


# ==============================================================================
# Response Schemas (Output)
# ==============================================================================

class UserResponse(UserBase):
    """
    Schema for user API responses.
    
    Includes all user fields except password.
    """
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    is_active: bool
    owner_id: Optional[int] = None
    company_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class EmployeeResponse(EmployeeBase):
    """Schema for employee API responses."""
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    user_id: int
    owner_id: int
    created_at: datetime
    updated_at: datetime


class UserWithEmployeeResponse(UserResponse):
    """User response including employee details if available."""
    employee_details: Optional[EmployeeResponse] = None


class EmployeeWithUserResponse(EmployeeResponse):
    """
    Employee response enriched with user information.
    
    Contains all employee fields plus the associated user's
    first_name, last_name, and email for display purposes.
    """
    first_name: str
    last_name: str
    email: str


class UserListResponse(BaseModel):
    """Paginated user list response."""
    items: List[UserResponse]
    total: int
    page: int
    per_page: int
    pages: int


# ==============================================================================
# Internal Schemas (Service-to-Service)
# ==============================================================================

class UserInternal(UserResponse):
    """
    Internal user schema for service-to-service communication.
    
    Includes additional fields not exposed to external API.
    """
    hashed_password: str
