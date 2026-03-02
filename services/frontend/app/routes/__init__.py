"""Routes package for frontend service."""

from . import api_proxy, auth, calendar, customers, employees

__all__ = ["auth", "calendar", "api_proxy", "customers", "employees"]
