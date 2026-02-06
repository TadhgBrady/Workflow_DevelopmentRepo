"""
Shared common library for CRM Calendar microservices.

This module contains shared utilities, database configurations,
base models, and common schemas used across all microservices.
"""

from .config import settings
from .database import get_db, get_async_db, async_init_db, Base

__all__ = ["settings", "get_db", "get_async_db", "async_init_db", "Base"]
