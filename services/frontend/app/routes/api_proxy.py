"""
API proxy routes.

Proxies requests to backend microservices.
This allows the frontend to make requests to a single origin.
"""

from typing import Optional
import httpx
from fastapi import APIRouter, Request, HTTPException, status
from fastapi.responses import JSONResponse

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent.parent / "shared"))

from common.config import settings

router = APIRouter(tags=["api-proxy"])

# HTTP client for service communication
http_client = httpx.AsyncClient(timeout=30.0)


async def proxy_request(
    service_url: str,
    path: str,
    request: Request,
    method: str = "GET"
) -> JSONResponse:
    """
    Proxy a request to a backend service.
    
    Args:
        service_url: Base URL of the target service
        path: Path to append to base URL
        request: Original request
        method: HTTP method
        
    Returns:
        JSONResponse: Proxied response
    """
    url = f"{service_url}{path}"
    
    # Get query params
    query_params = dict(request.query_params)
    
    # Get body for POST/PUT/PATCH
    body = None
    if method in ["POST", "PUT", "PATCH"]:
        body = await request.body()
    
    # Get headers (exclude host)
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ["host", "content-length"]
    }
    
    try:
        response = await http_client.request(
            method=method,
            url=url,
            params=query_params,
            content=body,
            headers=headers
        )
        
        return JSONResponse(
            content=response.json() if response.content else None,
            status_code=response.status_code
        )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Backend service unavailable"
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


# ==============================================================================
# User Service Proxy
# ==============================================================================

@router.api_route("/users/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy_user_service(path: str, request: Request) -> JSONResponse:
    """Proxy requests to user-service."""
    return await proxy_request(
        settings.user_service_url,
        f"/api/v1/users/{path}" if path else "/api/v1/users",
        request,
        request.method
    )


@router.api_route("/employees/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy_employee_service(path: str, request: Request) -> JSONResponse:
    """Proxy requests to user-service (employees)."""
    return await proxy_request(
        settings.user_service_url,
        f"/api/v1/employees/{path}" if path else "/api/v1/employees",
        request,
        request.method
    )


# ==============================================================================
# Customer Service Proxy
# ==============================================================================

@router.api_route("/customers/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy_customer_service(path: str, request: Request) -> JSONResponse:
    """Proxy requests to customer-service."""
    return await proxy_request(
        settings.customer_service_url,
        f"/api/v1/customers/{path}" if path else "/api/v1/customers",
        request,
        request.method
    )


# ==============================================================================
# Job Service Proxy
# ==============================================================================

@router.api_route("/jobs/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy_job_service(path: str, request: Request) -> JSONResponse:
    """Proxy requests to job-service."""
    return await proxy_request(
        settings.job_service_url,
        f"/api/v1/jobs/{path}" if path else "/api/v1/jobs",
        request,
        request.method
    )


@router.get("/jobs/calendar")
async def proxy_calendar_jobs(request: Request) -> JSONResponse:
    """Proxy calendar view requests to job-service."""
    return await proxy_request(
        settings.job_service_url,
        "/api/v1/jobs/calendar",
        request,
        "GET"
    )


@router.get("/jobs/queue")
async def proxy_job_queue(request: Request) -> JSONResponse:
    """Proxy job queue requests to job-service."""
    return await proxy_request(
        settings.job_service_url,
        "/api/v1/jobs/queue",
        request,
        "GET"
    )
