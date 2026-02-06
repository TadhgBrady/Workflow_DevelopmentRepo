"""
User and Employee database models.

Defines SQLAlchemy ORM models for users and their employees.
These models map directly to PostgreSQL tables.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, 
    ForeignKey, Enum as SQLEnum, Text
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


class User(Base):
    """
    User model representing business owners and their team members.
    
    Attributes:
        id: Primary key
        email: Unique email address
        hashed_password: Bcrypt hashed password
        first_name: User's first name
        last_name: User's last name
        phone: Optional phone number
        role: User's permission role
        is_active: Whether the user can log in
        owner_id: If employee, reference to owner user
        created_at: Account creation timestamp
        updated_at: Last update timestamp
    """
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        SQLEnum(UserRole), 
        default=UserRole.EMPLOYEE, 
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
    
    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}', role={self.role})>"
    
    @property
    def full_name(self) -> str:
        """Return user's full name."""
        return f"{self.first_name} {self.last_name}"


class Employee(Base):
    """
    Employee model for detailed employee information.
    
    Extends basic user info with employee-specific fields like
    position, skills, and hourly rate.
    
    Attributes:
        id: Primary key
        user_id: Reference to User model
        position: Job title/position
        hourly_rate: Pay rate per hour
        skills: Comma-separated skills list
        notes: Internal notes about employee
    """
    __tablename__ = "employees"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, 
        ForeignKey("users.id"), 
        unique=True, 
        nullable=False,
        index=True
    )
    position: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    hourly_rate: Mapped[Optional[float]] = mapped_column(nullable=True)
    skills: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON or comma-separated
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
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
    user: Mapped["User"] = relationship("User", backref="employee_details")
    
    def __repr__(self) -> str:
        return f"<Employee(id={self.id}, user_id={self.user_id}, position='{self.position}')>"
