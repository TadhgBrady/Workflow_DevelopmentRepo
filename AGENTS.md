# AGENTS.md — Development Guidelines for AI Coding Agents

This file provides standardized guidelines for AI coding agents working in this repository. Follow these conventions to maintain code quality, consistency, and industry best practices.

> **Living Document**: This file should be updated whenever architectural decisions, patterns, or conventions change. Update it in the same commit as the changes it documents. Review quarterly to ensure accuracy and relevance.

---

## Build, Test & Run Commands

### Docker Environment (Primary)

```bash
# Full stack startup
docker-compose up -d --build

# Rebuild single service after code changes
docker-compose build <service-name> && docker-compose up -d <service-name>

# View service logs
docker-compose logs -f <service-name>

# Stop all services
docker-compose down
```

### Testing

**IMPORTANT:** Tests are per-service, not centralized. This follows microservices best practices.

#### Quick Test Commands (Recommended)

```bash
# Run all tests across all services
make test
# Or: ./scripts/test-all.sh

# Run tests for specific service
make test-frontend
make test-job-bl
# Or: ./scripts/test-all.sh --service frontend

# Run with detailed output
./scripts/test-all.sh --verbose

# View all available commands
make help
```

#### Manual Testing (Per-Service)

```bash
# Run all tests for a service
cd services/<service-name>
pytest app/tests/ -v

# Run a single test file
pytest app/tests/test_routes.py -v

# Run a single test function
pytest app/tests/test_routes.py::test_login -v

# Run a single test class
pytest app/tests/test_routes.py::TestAuthRoutes -v

# Run with coverage report
pytest app/tests/ -v --cov=app --cov-report=html

# Run tests inside Docker container
docker-compose exec <service-name> pytest app/tests/ -v
```

**Test Execution Example:**
```bash
# Testing frontend employees page
cd services/frontend
pytest app/tests/test_employees.py::TestEmployeesPage::test_employees_page_loads -v
```

**Why Per-Service Tests?**
- ✅ Service independence - Test, deploy, version independently
- ✅ Faster CI/CD - Only test services that changed
- ✅ Clear ownership - Tests live with the code they test
- ✅ Isolated dependencies - Each service has its own test requirements
- ❌ **Don't centralize tests** - This breaks microservice principles

### Local Development

```bash
# Start infrastructure only
docker-compose up -d db redis

# Run service locally with hot-reload
cd services/<service-name>
pip install -r requirements.txt
uvicorn app.main:app --port <port> --reload
```

### Linting & Formatting

```bash
# Run from service directory
black .              # Code formatter
isort .              # Import sorter
mypy .               # Type checker
```

---

## Code Style Guidelines

### Python Backend Services

#### Imports

**Order:** Standard library → Third-party → Local imports (use `isort` to maintain)

```python
# Standard library
import sys
from datetime import datetime
from typing import Optional, Dict, Any, List

# Third-party
import httpx
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession

# Local application
from app.models import User
from app.schemas import UserResponse
from common.config import settings
from common.exceptions import NotFoundError
```

#### Type Hints

**REQUIRED on all function signatures:**

```python
# ✅ GOOD - Full type hints
async def get_user(
    user_id: int,
    db: AsyncSession,
    current_user: Dict[str, Any]
) -> UserResponse:
    """Get user by ID with tenant isolation."""
    ...

# ❌ BAD - Missing type hints
async def get_user(user_id, db, current_user):
    ...
```

**Use `Optional` for nullable values:**

```python
# ✅ GOOD
def process_customer(
    name: str,
    email: Optional[str] = None,
    phone: Optional[str] = None
) -> Dict[str, Any]:
    ...

# ❌ BAD - No indication of nullability
def process_customer(name: str, email=None, phone=None):
    ...
```

#### Documentation

**Docstrings required for:**
- All public functions/methods
- All classes
- Complex logic blocks

**Format:** Google-style docstrings

```python
def create_job(
    job_data: Dict[str, Any],
    db: AsyncSession,
    current_user: Dict[str, Any]
) -> Job:
    """
    Create a new job with tenant isolation.
    
    Args:
        job_data: Job creation payload with title, customer_id, etc.
        db: Database session for async operations.
        current_user: Authenticated user context from JWT.
        
    Returns:
        Created job instance with generated ID.
        
    Raises:
        ValidationError: If customer_id doesn't belong to user's tenant.
        DatabaseError: If job creation fails.
    """
    ...
```

#### Naming Conventions

| Type | Convention | Example |
|------|------------|---------|
| **Functions** | `snake_case` | `get_user_by_id`, `validate_token` |
| **Classes** | `PascalCase` | `UserService`, `AuthMiddleware` |
| **Constants** | `UPPER_SNAKE_CASE` | `MAX_RETRIES`, `DEFAULT_TTL` |
| **Private** | Prefix with `_` | `_validate_internal`, `_cache_key` |
| **Database models** | Singular `PascalCase` | `User`, `Customer`, `Job` |
| **Pydantic schemas** | Suffix with purpose | `UserCreate`, `UserResponse`, `JobUpdate` |

#### Error Handling

**Use custom exceptions from `common/exceptions.py`:**

```python
# ✅ GOOD - Structured exceptions
from common.exceptions import NotFoundError, UnauthorizedError, ValidationError

if not user:
    raise NotFoundError(
        message="User not found",
        resource_type="user",
        resource_id=user_id
    )

if user.owner_id != current_user["owner_id"]:
    raise UnauthorizedError("Access denied: tenant mismatch")

# ❌ BAD - Generic exceptions
if not user:
    raise Exception("User not found")
```

**HTTP exception mapping (FastAPI):**

```python
# Exceptions auto-convert to JSON responses
# NotFoundError → 404
# ValidationError → 422
# UnauthorizedError → 401
# ForbiddenError → 403
# ConflictError → 409
```

#### Async/Await Patterns

**Always use async for I/O operations:**

```python
# ✅ GOOD - Async database & HTTP calls
async def enrich_job(job_id: int) -> Dict[str, Any]:
    job = await db.get(Job, job_id)
    customer = await get_customer(job.customer_id)
    return {**job.dict(), "customer": customer}

# ❌ BAD - Blocking I/O in async function
async def get_user(user_id: int) -> User:
    return db.query(User).get(user_id)  # Blocking!
```

---

### Frontend (JavaScript/Alpine.js)

#### JSDoc Type Annotations

**REQUIRED for all functions and variables:**

```javascript
/**
 * Load all employees from the backend API.
 * Uses authFetch to automatically inject JWT authentication token.
 * 
 * @returns {Promise<void>}
 * @throws {Error} If authentication fails or server returns error
 */
async loadEmployees() {
    /** @type {Array<Object>} */
    this.employees = [];
    ...
}
```

#### Authentication

**ALWAYS use `authFetch()` for authenticated API calls:**

```javascript
// ✅ GOOD - Uses authFetch helper (auto-injects JWT)
const response = await authFetch('/api/employees/', {
    method: 'GET',
    headers: { 'Content-Type': 'application/json' }
});

// ❌ BAD - Plain fetch (missing auth token)
const response = await fetch('/api/employees/');
```

**Location:** `authFetch()` is defined in `base.html` (lines 306-329)

#### Error Handling

```javascript
// ✅ GOOD - Comprehensive error handling
try {
    const resp = await authFetch('/api/employees/');
    
    if (resp.status === 401) {
        throw new Error('Missing authentication credentials');
    }
    if (resp.status === 403) {
        throw new Error('Permission denied');
    }
    if (!resp.ok) {
        const data = await resp.json().catch(() => null);
        throw new Error(data?.detail || `Server error (${resp.status})`);
    }
    
    return await resp.json();
} catch (err) {
    console.error('Failed to load employees:', err);
    this.error = err.message || 'Failed to load data';
}
```

---

## Testing Standards

### Test File Structure

```python
"""
Module description.

Test coverage for [component/feature].
"""

import pytest
from fastapi.testclient import TestClient


class TestFeatureName:
    """Test suite for [feature] functionality."""
    
    def test_specific_behavior(self, client: TestClient) -> None:
        """
        Test that [specific behavior] works correctly.
        
        Verifies:
        - [Assertion 1]
        - [Assertion 2]
        """
        response = client.get("/endpoint")
        assert response.status_code == 200
        assert "expected" in response.text
```

### Test Naming

```python
# Format: test_<action>_<expected_result>
def test_get_user_returns_200()
def test_create_job_with_invalid_customer_returns_422()
def test_delete_customer_requires_owner_role()
def test_employees_page_uses_authfetch()  # Frontend tests
```

### Fixtures

Use fixtures from `conftest.py` - don't duplicate setup:

```python
# Available fixtures (see services/<service>/app/tests/conftest.py)
def test_example(client: TestClient, sample_users: List[Dict]) -> None:
    """Use provided fixtures - don't create new ones."""
    ...
```

---

## Architecture Patterns

### Multi-Tenancy

**ALWAYS scope queries by `owner_id`:**

```python
# ✅ GOOD - Tenant-isolated query
users = await db.execute(
    select(User).where(
        User.owner_id == current_user["owner_id"],
        User.is_active == True
    )
)

# ❌ BAD - Missing tenant isolation (security vulnerability!)
users = await db.execute(select(User))
```

### Field Name Translation (BL Services)

BL services translate between public API names and internal DB names:

```python
# Public API: first_name, last_name
# Database: name (concatenated)

def _to_db_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Convert public field names to DB field names."""
    if "first_name" in data or "last_name" in data:
        first = data.pop("first_name", "")
        last = data.pop("last_name", "")
        data["name"] = f"{first} {last}".strip()
    return data
```

### Redis Caching

```python
# Pattern: cache_get → if miss → fetch from DB → cache_set
cache_key = f"user:bl:user:{user_id}"
cached = await cache_get(cache_key)

if cached:
    return cached

user = await fetch_from_db(user_id)
await cache_set(cache_key, user, ttl=settings.cache_ttl_medium)
return user

# On write operations: invalidate cache
await cache_delete(cache_key)
await cache_delete_pattern("user:bl:users:*")  # Wipe list caches
```

---

## File Organization

### Backend Service Structure

```
services/<service-name>/
├── app/
│   ├── main.py                 # FastAPI app, lifespan, routers
│   ├── models/                 # SQLAlchemy ORM models
│   ├── schemas/                # Pydantic request/response schemas
│   ├── crud/                   # Database operations
│   ├── api/
│   │   └── routes.py           # FastAPI route handlers
│   ├── dependencies.py         # FastAPI dependency injection
│   ├── service_client.py       # HTTP client to other services (BL only)
│   └── tests/
│       ├── conftest.py         # Pytest fixtures
│       └── test_*.py           # Test modules
├── Dockerfile
└── requirements.txt
```

### Frontend Structure

```
services/frontend/
├── app/
│   ├── main.py
│   ├── routes/
│   │   ├── auth.py             # Login/logout page routes
│   │   ├── calendar.py         # Calendar page + HTMX partials
│   │   ├── customers.py        # Customer page + HTMX partials
│   │   ├── employees.py        # Employees page route
│   │   └── api_proxy.py        # Proxy /api/* to BL services
│   ├── templates/
│   │   ├── base.html           # Layout + authFetch()
│   │   ├── pages/              # Full pages
│   │   └── partials/           # HTMX fragments
│   ├── static/
│   │   ├── css/
│   │   └── js/
│   └── tests/
```

---

## Common Pitfalls to Avoid

❌ **Don't create tests for features that don't exist**
✅ Verify the actual code before writing tests

❌ **Don't use plain `fetch()` for authenticated endpoints**
✅ Use `authFetch()` helper in frontend

❌ **Don't forget tenant isolation in queries**
✅ Always filter by `owner_id` from JWT context

❌ **Don't expose DB-access services externally**
✅ They're internal-only, blocked by NGINX at `/api/v1/internal/*`

❌ **Don't use blocking I/O in async functions**
✅ Use `await` for database, Redis, HTTP calls

❌ **Don't hardcode service URLs**
✅ Use `settings.<service>_url` from `common/config.py`

❌ **Don't create new test files when one already exists**
✅ Add to existing test modules (e.g., `test_employees.py`)

---

## Demo Credentials

For testing and development:

| Role | Email | Password |
|------|-------|----------|
| Owner | `owner@demo.com` | `password123` |
| Employee | `employee@demo.com` | `password123` |

---

## Quick Reference

### Service Ports

| Service | Port | Access |
|---------|------|--------|
| NGINX Gateway | 80 | **PUBLIC** |
| Frontend | 8000 | Internal |
| User DB Access | 8001 | Internal (blocked by NGINX) |
| Customer DB Access | 8002 | Internal (blocked by NGINX) |
| Job DB Access | 8003 | Internal (blocked by NGINX) |
| User BL | 8004 | Internal (via NGINX) |
| Auth | 8005 | Internal (via NGINX) |
| Job BL | 8006 | Internal (via NGINX) |
| Customer BL | 8007 | Internal (via NGINX) |
| PostgreSQL | 5432 | Exposed (dev only) |
| Redis | 6379 | Internal |

### Key Files

| Purpose | Location |
|---------|----------|
| Service URLs & config | `services/shared/common/config.py` |
| Custom exceptions | `services/shared/common/exceptions.py` |
| Database schema | `scripts/init-db.sql` |
| JWT helper (frontend) | `services/frontend/app/templates/base.html:306-329` |
| NGINX routing | `services/nginx/nginx.conf` |
| Architecture docs | `CLAUDE.md`, `README.md` |

---

## Commit Standards

When making changes:

1. **Test first** — Run tests before committing
2. **One concern per commit** — Don't mix unrelated changes
3. **Clear messages** — Describe *why*, not just *what*

```bash
# Good commit messages
git commit -m "fix(auth): use authFetch in employees page to include JWT token"
git commit -m "test(frontend): add comprehensive tests for employees page auth"

# Bad commit messages
git commit -m "fixed stuff"
git commit -m "updates"
```

---

**Last Updated:** February 11, 2026  
**Maintained By:** Development Team
