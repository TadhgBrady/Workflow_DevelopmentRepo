"""
User and Employee database models.

Defines SQLAlchemy ORM models for users and their employees.
These models map directly to PostgreSQL tables.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Date,
    ForeignKey, Enum as SQLEnum, Text, Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship, Mapped, mapped_column
import enum

import sys
sys.path.append("../../shared")
from common.database import Base


class UserRole(str, enum.Enum):
    """
    User role enumeration.
    
    Defines permission levels within the system.
    """
    OWNER = "owner"
    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "employee"
    VIEWER = "viewer"


class Company(Base):
    """
    Company model representing a business tenant.
    
    Each company is a distinct tenant in the multi-tenancy model.
    Users belong to a company, and all resources (customers, jobs)
    are scoped by the owner_id of the company's owner user.
    
    Attributes:
        id: Primary key
        name: Company display name
        address: Business address
        phone: Contact phone number
        email: Contact email address
        eircode: Irish postal code
        logo_url: URL to company logo image
        is_active: Whether the company is active
        created_at: Record creation timestamp
        updated_at: Last update timestamp
    """
    __tablename__ = "companies"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    eircode: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, 
        default=datetime.utcnow, 
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, 
        default=datetime.utcnow, 
        onupdate=datetime.utcnow,
        nullable=False
    )
    
    # Relationships
    users: Mapped[List["User"]] = relationship("User", back_populates="company")
    
    def __repr__(self) -> str:
        return f"<Company(id={self.id}, name='{self.name}')>"


class User(Base):
    """
    User model representing business owners and their team members.
    
    Attributes:
        id: Primary key
        email: Unique email address
        hashed_password: Bcrypt hashed password
        first_name: User's first name
        last_name: User's last name
        phone: User's phone number
        role: User's permission role
        is_active: Whether the user can log in
        owner_id: If employee, reference to owner user
        company_id: Reference to the company this user belongs to
        created_at: Account creation timestamp
        updated_at: Last update timestamp
    """
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    role: Mapped[str] = mapped_column(
        String(50), 
        default="employee", 
        nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    
    # Self-referential relationship for owner -> employees
    owner_id: Mapped[Optional[int]] = mapped_column(
        Integer, 
        ForeignKey("users.id"), 
        nullable=True,
        index=True
    )
    
    # Company relationship for tenant metadata
    company_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("companies.id"),
        nullable=True,
        index=True
    )
    
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, 
        default=datetime.utcnow, 
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, 
        default=datetime.utcnow, 
        onupdate=datetime.utcnow,
        nullable=False
    )
    
    # Relationships
    employees: Mapped[List["User"]] = relationship(
        "User",
        backref="owner",
        remote_side=[id],
        foreign_keys=[owner_id]
    )
    company: Mapped[Optional["Company"]] = relationship(
        "Company", back_populates="users", foreign_keys=[company_id]
    )
    
    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}', role={self.role})>"


class Employee(Base):
    """
    Employee model for detailed employee information.
    
    Extends basic user info with employee-specific fields like
    position, department, and phone.
    
    Attributes:
        id: Primary key
        user_id: Reference to User model
        owner_id: Reference to owner User
        department: Department name
        position: Job title/position
        phone: Contact phone number
        hire_date: Date of hire
        hourly_rate: Employee hourly rate
        skills: Employee skills (comma-separated)
        notes: Additional notes about employee
        is_active: Whether the employee is active
    """
    __tablename__ = "employees"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, 
        ForeignKey("users.id"), 
        nullable=False,
        index=True
    )
    owner_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )
    department: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    position: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    hire_date: Mapped[Optional[datetime]] = mapped_column(Date, nullable=True)
    hourly_rate: Mapped[Optional[float]] = mapped_column(Numeric(10, 2), nullable=True)
    skills: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=True)

    # Unique constraint matching DB schema
    __table_args__ = (
        UniqueConstraint("user_id", "owner_id", name="employees_user_id_owner_id_key"),
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, 
        default=datetime.utcnow, 
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, 
        default=datetime.utcnow, 
        onupdate=datetime.utcnow,
        nullable=False
    )
    
    # Relationship to User
    user: Mapped["User"] = relationship("User", backref="employee_details", foreign_keys=[user_id])
    
    def __repr__(self) -> str:
        return f"<Employee(id={self.id}, user_id={self.user_id}, position='{self.position}')>"
