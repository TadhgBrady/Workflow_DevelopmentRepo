"""
Prometheus metrics configuration for microservices.

Provides centralized metrics collection for:
- HTTP request latency, count, and error rates
- Business logic operations
- Database operations
- Cache hits/misses
- Service health indicators
"""

import time
from typing import Callable

from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    CollectorRegistry,
    generate_latest,
    REGISTRY,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


# ============================================================================
# Shared Metrics (used by all services)
# ============================================================================

# HTTP Metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status", "service"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint", "status", "service"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

http_request_size_bytes = Histogram(
    "http_request_size_bytes",
    "HTTP request size in bytes",
    ["method", "endpoint", "service"],
    buckets=(100, 500, 1000, 5000, 10000, 50000, 100000),
)

http_response_size_bytes = Histogram(
    "http_response_size_bytes",
    "HTTP response size in bytes",
    ["method", "endpoint", "status", "service"],
    buckets=(100, 500, 1000, 5000, 10000, 50000, 100000),
)

# Error Metrics
errors_total = Counter(
    "errors_total",
    "Total errors by type",
    ["type", "service"],
)

errors_by_endpoint = Counter(
    "errors_by_endpoint",
    "Errors by endpoint",
    ["endpoint", "status", "service"],
)

# Exception Metrics
exceptions_total = Counter(
    "exceptions_total",
    "Total exceptions",
    ["exception_type", "service"],
)

# Service Health
service_health_status = Gauge(
    "service_health_status",
    "Service health status (1=healthy, 0=unhealthy)",
    ["service"],
)

service_info = Gauge(
    "service_info",
    "Service metadata (always 1)",
    ["service", "version", "environment"],
)

# Database Metrics
db_query_duration_seconds = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds",
    ["query_type", "table", "service"],
    buckets=(0.001, 0.01, 0.1, 0.5, 1.0, 2.5, 5.0),
)

db_pool_connections = Gauge(
    "db_pool_connections",
    "Database connection pool size",
    ["service"],
)

db_pool_available = Gauge(
    "db_pool_available",
    "Available connections in database pool",
    ["service"],
)

# Cache Metrics
cache_hits_total = Counter(
    "cache_hits_total",
    "Total cache hits",
    ["cache_type", "service"],
)

cache_misses_total = Counter(
    "cache_misses_total",
    "Total cache misses",
    ["cache_type", "service"],
)

cache_size_bytes = Gauge(
    "cache_size_bytes",
    "Cache size in bytes",
    ["cache_type", "service"],
)

# Authentication Metrics
auth_attempts_total = Counter(
    "auth_attempts_total",
    "Total authentication attempts",
    ["status", "service"],
)

auth_token_validations_total = Counter(
    "auth_token_validations_total",
    "Total token validations",
    ["status", "service"],
)

# Business Logic Metrics (can be extended per service)
business_operations_total = Counter(
    "business_operations_total",
    "Total business operations",
    ["operation", "status", "service"],
)

business_operation_duration_seconds = Histogram(
    "business_operation_duration_seconds",
    "Business operation duration in seconds",
    ["operation", "service"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0),
)


class PrometheusMiddleware(BaseHTTPMiddleware):
    """
    Middleware to collect HTTP metrics for Prometheus.
    
    Tracks:
    - Request count and latency
    - Request/response sizes
    - Error rates
    - HTTP status codes
    """

    def __init__(self, app, service_name: str):
        super().__init__(app)
        self.service_name = service_name

    async def dispatch(self, request: Request, call_next) -> Response:
        """Process request and collect metrics."""
        # Skip metrics endpoint itself
        if request.url.path == "/metrics":
            return await call_next(request)

        start_time = time.time()
        
        # Try to get request size
        request_size = 0
        try:
            if request.headers.get("content-length"):
                request_size = int(request.headers.get("content-length", 0))
        except (ValueError, TypeError):
            pass

        # Get endpoint (without query params)
        endpoint = request.url.path
        method = request.method

        try:
            response = await call_next(request)
        except Exception as exc:
            # Record exception
            exceptions_total.labels(
                exception_type=type(exc).__name__,
                service=self.service_name,
            ).inc()
            raise

        # Calculate latency
        latency = time.time() - start_time

        # Get response size
        response_size = 0
        if response.headers.get("content-length"):
            try:
                response_size = int(response.headers.get("content-length", 0))
            except (ValueError, TypeError):
                pass

        status_code = response.status_code

        # Record metrics
        http_requests_total.labels(
            method=method,
            endpoint=endpoint,
            status=status_code,
            service=self.service_name,
        ).inc()

        http_request_duration_seconds.labels(
            method=method,
            endpoint=endpoint,
            status=status_code,
            service=self.service_name,
        ).observe(latency)

        http_request_size_bytes.labels(
            method=method,
            endpoint=endpoint,
            service=self.service_name,
        ).observe(request_size)

        http_response_size_bytes.labels(
            method=method,
            endpoint=endpoint,
            status=status_code,
            service=self.service_name,
        ).observe(response_size)

        # Track errors
        if status_code >= 400:
            errors_by_endpoint.labels(
                endpoint=endpoint,
                status=status_code,
                service=self.service_name,
            ).inc()

        return response


def init_metrics(service_name: str, version: str = "1.0.0", environment: str = "development") -> None:
    """
    Initialize Prometheus metrics for a service.
    
    Call this early in your application startup.
    
    Args:
        service_name: Name of the service
        version: Service version
        environment: Environment name (dev, staging, prod)
    """
    # Set service info metric
    service_info.labels(
        service=service_name,
        version=version,
        environment=environment,
    ).set(1)
    
    # Set initial health status
    service_health_status.labels(service=service_name).set(1)


def get_metrics() -> bytes:
    """
    Get Prometheus metrics in text format.
    
    Returns:
        Prometheus metrics as bytes
    """
    return generate_latest(REGISTRY)


def record_db_query(query_type: str, table: str, duration: float, service_name: str) -> None:
    """
    Record a database query metric.
    
    Args:
        query_type: Type of query (SELECT, INSERT, UPDATE, DELETE)
        table: Table name
        duration: Query duration in seconds
        service_name: Service name
    """
    db_query_duration_seconds.labels(
        query_type=query_type,
        table=table,
        service=service_name,
    ).observe(duration)


def record_cache_hit(cache_type: str, service_name: str) -> None:
    """Record a cache hit."""
    cache_hits_total.labels(cache_type=cache_type, service=service_name).inc()


def record_cache_miss(cache_type: str, service_name: str) -> None:
    """Record a cache miss."""
    cache_misses_total.labels(cache_type=cache_type, service=service_name).inc()


def record_auth_attempt(status: str, service_name: str) -> None:
    """Record an authentication attempt."""
    auth_attempts_total.labels(status=status, service=service_name).inc()


def record_business_operation(
    operation: str, status: str, duration: float, service_name: str
) -> None:
    """
    Record a business operation metric.
    
    Args:
        operation: Operation name (e.g., 'create_customer', 'schedule_job')
        status: Operation status (success, failure, error)
        duration: Operation duration in seconds
        service_name: Service name
    """
    business_operations_total.labels(
        operation=operation,
        status=status,
        service=service_name,
    ).inc()
    
    business_operation_duration_seconds.labels(
        operation=operation,
        service=service_name,
    ).observe(duration)


def update_service_health(healthy: bool, service_name: str) -> None:
    """
    Update service health status.
    
    Args:
        healthy: True if service is healthy, False otherwise
        service_name: Service name
    """
    service_health_status.labels(service=service_name).set(1 if healthy else 0)


def update_db_pool_status(
    pool_size: int, available: int, service_name: str
) -> None:
    """
    Update database pool metrics.
    
    Args:
        pool_size: Total pool size
        available: Available connections
        service_name: Service name
    """
    db_pool_connections.labels(service=service_name).set(pool_size)
    db_pool_available.labels(service=service_name).set(available)
