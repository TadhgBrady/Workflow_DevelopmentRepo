"""
Service clients for Customer Service inter-service communication.

Encapsulates HTTP calls to:
- customer-db-access-service  (persistence)
- job-db-access-service  (job history enrichment)

GET operations are **Redis-cached** with configurable TTLs.
Mutations automatically invalidate the relevant cache entries.
"""

import logging
from typing import Any, Optional

import httpx
from fastapi import HTTPException, status

import sys
sys.path.append("../../shared")
from common.config import settings
from common.redis import cache_get, cache_set, cache_delete, cache_delete_pattern

logger = logging.getLogger(__name__)

_customer_client = httpx.AsyncClient(
    base_url=settings.customer_service_url,
    timeout=10.0,
)

_job_client = httpx.AsyncClient(
    base_url=settings.job_service_url,
    timeout=10.0,
)

_API = "/api/v1"

# Cache key prefixes
_CK_CUSTOMER = "cust:bl:customer"
_CK_CUSTOMERS = "cust:bl:customers"
_CK_NOTES = "cust:bl:notes"
_CK_JOBS = "cust:bl:jobs_for"


# ==============================================================================
# Helpers
# ==============================================================================

async def _handle(response: httpx.Response) -> dict | list:
    """Parse response or raise appropriate HTTPException."""
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="Resource not found")
    if response.status_code == 409:
        raise HTTPException(status_code=409, detail=response.json().get("detail", "Conflict"))
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code, detail=response.text)
    return response.json()


def _unavailable(service: str) -> HTTPException:
    return HTTPException(status_code=503, detail=f"{service} is unavailable")


# ==============================================================================
# Customer DB Access Service
# ==============================================================================

async def get_customers(
    *,
    skip: int = 0,
    limit: int = 100,
    owner_id: Optional[int] = None,
    search: Optional[str] = None,
    is_active: Optional[bool] = None,
) -> dict:
    """Fetch paginated customers (cached)."""
    cache_key = f"{_CK_CUSTOMERS}:{owner_id}:{skip}:{limit}:{search}:{is_active}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    params: dict[str, Any] = {"skip": skip, "limit": limit}
    if owner_id is not None:
        params["owner_id"] = owner_id
    if search:
        params["search"] = search
    if is_active is not None:
        params["is_active"] = is_active

    try:
        resp = await _customer_client.get(f"{_API}/customers", params=params)
        data = await _handle(resp)
        await cache_set(cache_key, data, settings.cache_ttl_short)
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def get_customer(customer_id: int) -> dict:
    """Fetch a single customer (cached)."""
    cache_key = f"{_CK_CUSTOMER}:{customer_id}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        resp = await _customer_client.get(f"{_API}/customers/{customer_id}")
        data = await _handle(resp)
        await cache_set(cache_key, data, settings.cache_ttl_medium)
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def create_customer(payload: dict) -> dict:
    """Create a new customer and invalidate cache."""
    try:
        resp = await _customer_client.post(f"{_API}/customers", json=payload)
        data = await _handle(resp)
        await cache_delete_pattern(f"{_CK_CUSTOMERS}:*")
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def update_customer(customer_id: int, payload: dict) -> dict:
    """Update a customer and invalidate cache."""
    try:
        resp = await _customer_client.put(f"{_API}/customers/{customer_id}", json=payload)
        data = await _handle(resp)
        await cache_delete(f"{_CK_CUSTOMER}:{customer_id}")
        await cache_delete_pattern(f"{_CK_CUSTOMERS}:*")
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def delete_customer(customer_id: int) -> None:
    """Delete (soft-delete) a customer and invalidate cache."""
    try:
        resp = await _customer_client.delete(f"{_API}/customers/{customer_id}")
        if resp.status_code == 404:
            raise HTTPException(status_code=404, detail="Customer not found")
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        await cache_delete(f"{_CK_CUSTOMER}:{customer_id}")
        await cache_delete_pattern(f"{_CK_CUSTOMERS}:*")
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


# ==============================================================================
# Customer Notes
# ==============================================================================

async def get_customer_notes(customer_id: int) -> list[dict]:
    """Fetch notes for a customer (cached)."""
    cache_key = f"{_CK_NOTES}:{customer_id}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        resp = await _customer_client.get(f"{_API}/customers/{customer_id}/notes")
        data = await _handle(resp)
        await cache_set(cache_key, data, settings.cache_ttl_short)
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def create_customer_note(customer_id: int, payload: dict) -> dict:
    """Create a note for a customer and invalidate cache."""
    try:
        resp = await _customer_client.post(f"{_API}/customers/{customer_id}/notes", json=payload)
        data = await _handle(resp)
        await cache_delete(f"{_CK_NOTES}:{customer_id}")
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def update_customer_note(note_id: int, payload: dict) -> dict:
    """Update a customer note and invalidate cache."""
    try:
        resp = await _customer_client.put(f"{_API}/notes/{note_id}", json=payload)
        data = await _handle(resp)
        # We don't know which customer the note belongs to, so wipe all note caches
        await cache_delete_pattern(f"{_CK_NOTES}:*")
        return data
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


async def delete_customer_note(note_id: int) -> None:
    """Delete a customer note and invalidate cache."""
    try:
        resp = await _customer_client.delete(f"{_API}/notes/{note_id}")
        if resp.status_code == 404:
            raise HTTPException(status_code=404, detail="Note not found")
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        await cache_delete_pattern(f"{_CK_NOTES}:*")
    except httpx.ConnectError:
        raise _unavailable("Customer DB Access Service")


# ==============================================================================
# Job DB Access Service (for enrichment)
# ==============================================================================

async def get_jobs_for_customer(
    customer_id: int,
    owner_id: int,
    limit: int = 10,
) -> list[dict]:
    """Fetch recent jobs for a customer (cached, for enrichment)."""
    cache_key = f"{_CK_JOBS}:{customer_id}:{owner_id}:{limit}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        resp = await _job_client.get(
            f"{_API}/jobs",
            params={
                "customer_id": customer_id,
                "owner_id": owner_id,
                "limit": limit,
            },
        )
        data = await _handle(resp)
        items = data.get("items", []) if isinstance(data, dict) else data
        await cache_set(cache_key, items, settings.cache_ttl_short)
        return items
    except httpx.ConnectError:
        # Graceful degradation — enrichment failure shouldn't block the response
        return []
