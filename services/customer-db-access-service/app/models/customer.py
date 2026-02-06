"""
Customer database models.

Defines SQLAlchemy ORM models for customers and their notes.
These models map directly to PostgreSQL tables.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, 
    ForeignKey, Text, JSON
)
from sqlalchemy.orm import relationship, Mapped, mapped_column

import sys
sys.path.append("../../shared")
from common.database import Base


class Customer(Base):
    """
    Customer model representing clients of business owners.
    
    Attributes:
        id: Primary key
        owner_id: Reference to the business owner (user)
        name: Customer's full name or company name
        email: Contact email
        phone: Contact phone number
        address: Street address
        city: City
        eircode: Irish postal code (or other postal code)
        notes: General notes about the customer
        reminder_email: Whether to send email reminders
        reminder_sms: Whether to send SMS reminders
        reminder_whatsapp: Whether to send WhatsApp reminders
        is_active: Whether the customer is active
        metadata: Additional JSON metadata
        created_at: Record creation timestamp
        updated_at: Last update timestamp
    """
    __tablename__ = "customers"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    
    # Owner relationship (foreign key to users table in user-service)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    
    # Contact information
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    
    # Address
    address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    eircode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    
    # Preferences
    reminder_email: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reminder_sms: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reminder_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    
    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    
    # Additional data
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    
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
    notes: Mapped[List["CustomerNote"]] = relationship(
        "CustomerNote",
        back_populates="customer",
        cascade="all, delete-orphan"
    )
    
    def __repr__(self) -> str:
        return f"<Customer(id={self.id}, name='{self.name}', owner_id={self.owner_id})>"
    
    @property
    def full_address(self) -> str:
        """Return formatted full address."""
        parts = [self.address, self.city, self.eircode]
        return ", ".join(p for p in parts if p)


class CustomerNote(Base):
    """
    Customer notes model for storing communication and internal notes.
    
    Attributes:
        id: Primary key
        customer_id: Reference to parent customer
        created_by_id: User who created the note
        content: Note content text
        is_pinned: Whether the note is pinned/important
        created_at: Note creation timestamp
        updated_at: Last update timestamp
    """
    __tablename__ = "customer_notes"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    customer_id: Mapped[int] = mapped_column(
        Integer, 
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Note author (foreign key to users table)
    created_by_id: Mapped[int] = mapped_column(Integer, nullable=False)
    
    # Note content
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    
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
    customer: Mapped["Customer"] = relationship("Customer", back_populates="notes")
    
    def __repr__(self) -> str:
        return f"<CustomerNote(id={self.id}, customer_id={self.customer_id})>"
