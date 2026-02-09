# CRM Calendar — Microservices Application

A **multi-tenant CRM calendar** application built with a layered microservices architecture.  
The system features **11 Docker services** (NGINX gateway, 3 DB-access services, 3 business-logic services, an auth service, a frontend, PostgreSQL, and Redis), **150 automated tests**, and industry-standard security through an NGINX reverse-proxy gateway.

| Frontend Stack | Backend Stack | Infrastructure |
|---|---|---|
| HTMX 1.9.10 | FastAPI (Python 3.11) | Docker Compose 3.8 |
| Alpine.js 3.x | SQLAlchemy 2.0 (async) | NGINX 1.25-alpine |
| Tailwind CSS (CDN) | Pydantic 2.x | PostgreSQL 15-alpine |
| Jinja2 Templates | python-jose (JWT HS256) | Redis 7-alpine |

---

## Architecture Overview

```
                              ┌────────────────────────────┐
                              │       Client Browser       │
                              └─────────────┬──────────────┘
                                            │  :80
                              ┌─────────────▼──────────────┐
                              │     NGINX API Gateway      │
                              │   (rate-limit, security    │
                              │    headers, gzip, proxy)   │
                              └──┬────┬────┬────┬────┬─────┘
          ┌───────────────────────┘    │    │    │    └───────────────────────┐
          ▼                           ▼    │    ▼                            ▼
  ┌───────────────┐  ┌────────────────┐   │  ┌─────────────────┐  ┌──────────────────┐
  │   Frontend    │  │  Auth Service  │   │  │  Job BL Service │  │ Customer BL Svc  │
  │    :8000      │  │     :8005      │   │  │     :8006       │  │      :8007       │
  │ (Jinja2+HTMX)│  │ (JWT, Refresh, │   │  │  (Scheduling,   │  │  (CRUD, Notes,   │
  │               │  │  Multi-tenant) │   │  │   Conflicts,    │  │   Enrichment)    │
  └───────────────┘  └────────────────┘   │  │   Calendar)     │  └────────┬─────────┘
                                          │  └───────┬─────────┘           │
                            ┌─────────────▼──┐       │                     │
                            │ User BL Service│       │                     │
                            │     :8004      │       │                     │
                            │ (Tenant-scoped │       │                     │
                            │  Users, Roles, │       │                     │
                            │  Invitations)  │       │                     │
                            └──────┬─────────┘       │                     │
          ┌────────────────────────┼─────────────────┼─────────────────────┘
          │  DB Access Layer       │                 │   (internal only — blocked by NGINX)
          ▼                        ▼                 ▼
  ┌───────────────┐  ┌────────────────┐  ┌─────────────────┐
  │ Customer DB   │  │  User DB       │  │   Job DB        │
  │ Access :8002  │  │  Access :8001  │  │   Access :8003  │
  └───────┬───────┘  └───────┬────────┘  └────────┬────────┘
          │                  │                     │
          └──────────────────┼─────────────────────┘
                             ▼
                   ┌──────────────────┐
                   │   PostgreSQL     │
                   │     :5432        │
                   │  (8 tables,      │
                   │   triggers,      │
                   │   seed data)     │
                   └──────────────────┘
  ┌ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┐
  │  Redis 7-alpine (:6379)                                                   │
  │  ┌─────────┐  ┌────────────┐  ┌────────────┐  ┌──────────────┐           │
  │  │  DB 0   │  │   DB 1     │  │   DB 2     │  │    DB 3      │           │
  │  │  Auth   │  │  User BL   │  │  Job BL    │  │ Customer BL  │           │
  │  │ (token  │  │ (response  │  │ (calendar, │  │  (response   │           │
  │  │  black- │  │  caching)  │  │  queue,    │  │   caching)   │           │
  │  │  list)  │  │            │  │  caching)  │  │              │           │
  │  └─────────┘  └────────────┘  └────────────┘  └──────────────┘           │
  └ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┘```

### Layered Architecture

| Layer | Services | Purpose |
|-------|----------|---------|
| **Gateway** | NGINX (:80) | Single public entry point — rate limiting, OWASP security headers, gzip compression, reverse proxy |
| **Presentation** | Frontend (:8000) | Jinja2 server-side rendering with HTMX partial updates, Alpine.js reactivity, Tailwind CSS styling |
| **Authentication** | Auth Service (:8005) | JWT access/refresh token lifecycle, multi-tenant ACL, token blacklisting, session management |
| **Business Logic** | User BL (:8004), Job BL (:8006), Customer BL (:8007) | Domain logic — scheduling conflicts, tenant isolation, role enforcement, data enrichment |
| **Data Access** | User DB (:8001), Customer DB (:8002), Job DB (:8003) | Async CRUD against PostgreSQL — no auth, no business rules, internal-only |
| **Caching** | Redis (:6379) | Token blacklist (DB 0), response caching for BL services (DB 1-3), `allkeys-lru` eviction |
| **Persistence** | PostgreSQL (:5432) | 8 tables with triggers, audit trails, and demo seed data |

> **Why two layers?** Separating DB-access from business logic enables independent scaling — the data layer can be replicated without touching business rules, and the BL layer benefits from Redis response caching to avoid redundant downstream calls. This is a deliberate architectural choice demonstrating enterprise patterns.

---

## Services in Detail

### 1. NGINX API Gateway (Port 80)

The **only publicly exposed port**. All other services communicate internally on the Docker network.

| Feature | Detail |
|---------|--------|
| Rate limiting | `5 req/s` on auth endpoints (brute-force guard), `30 req/s` general API |
| Security headers | X-Frame-Options, X-Content-Type-Options, X-XSS-Protection, HSTS, Referrer-Policy, Permissions-Policy |
| Compression | Gzip level 6 on text/JSON/JS/CSS/SVG |
| Internal blocking | `/api/v1/internal/*` returns 403 — DB-access services are never reachable from outside |
| Static caching | `/static/*` cached 7 days with `immutable` directive |
| WebSocket ready | Upgrade headers configured for future live updates |
| Logging | JSON-structured access logs for observability tooling |

**Routing Table:**

| Location | Upstream | Rate Zone |
|----------|----------|-----------|
| `/api/v1/auth/*` | auth-service:8005 | `auth_limit` (5r/s) |
| `/api/v1/users/*` | user-bl-service:8004 | `api_general` (30r/s) |
| `/api/v1/employees/*` | user-bl-service:8004 | `api_general` |
| `/api/v1/jobs/*` | job-bl-service:8006 | `api_general` |
| `/api/v1/customers/*` | customer-bl-service:8007 | `api_general` |
| `/api/v1/notes/*` | customer-bl-service:8007 | `api_general` |
| `/static/*` | frontend:8000 | — (cached) |
| `/*` (catch-all) | frontend:8000 | `api_general` (40 burst) |

---

### 2. Auth Service (Port 8005)

Handles all authentication and authorisation for the platform.

| Feature | Implementation |
|---------|---------------|
| Access tokens | JWT (HS256) via python-jose, 30-min expiry |
| Refresh tokens | SHA-256 hashed, stored in DB, rotatable |
| Token blacklisting | Revoked JTIs in **Redis** (instant lookup) with Postgres fallback |
| Multi-tenancy | Tenant context embedded in JWT claims (`owner_id`) |
| Role enforcement | `owner`, `admin`, `employee` roles in token payload |

**Endpoints** — prefix `/api/v1/auth`:

| Method | Path | Description |
|--------|------|-------------|
| POST | `/login` | Exchange credentials for access + refresh tokens |
| POST | `/refresh` | Rotate access token using refresh token |
| POST | `/validate` | Service-to-service token validation |
| POST | `/revoke` | Revoke a single session |
| POST | `/revoke-all` | Revoke all sessions for a user |
| GET | `/me` | Get current authenticated user context |
| POST | `/prune` | Maintenance: clean expired tokens |
| GET | `/health` | Health check |

---

### 3. User BL Service (Port 8004)

Tenant-scoped user and employee management with role enforcement.

**Endpoints** — prefix `/api/v1`:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/users/` | List users (tenant-scoped) |
| POST | `/users/` | Create user (owner/admin only) |
| GET | `/users/{id}` | Get user by ID |
| PUT | `/users/{id}` | Update user |
| DELETE | `/users/{id}` | Deactivate user (owner/admin) |
| POST | `/users/invite` | Invite employee (creates user + employee record) |
| GET | `/employees/` | List employees in tenant |
| POST | `/employees/` | Create employee details |
| GET | `/employees/{id}` | Get employee by ID |
| PUT | `/employees/{id}` | Update employee details |
| GET | `/health` | Health check |

---

### 4. Job BL Service (Port 8006)

Scheduling, conflict detection, employee assignment, and calendar orchestration.

**Endpoints** — prefix `/api/v1`:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/jobs/` | List jobs (tenant-scoped, filterable) |
| POST | `/jobs/` | Create job (validates customer belongs to tenant) |
| GET | `/jobs/calendar` | Calendar view grouped by day |
| GET | `/jobs/queue` | Unscheduled job queue |
| GET | `/jobs/{id}` | Get job with enriched details |
| PUT | `/jobs/{id}` | Update job |
| DELETE | `/jobs/{id}` | Delete job (owner/admin only) |
| POST | `/jobs/{id}/assign` | Assign job to employee |
| POST | `/jobs/{id}/schedule` | Schedule job to time slot |
| PUT | `/jobs/{id}/status` | Update job status |
| POST | `/jobs/check-conflicts` | Check scheduling conflicts |
| GET | `/health` | Health check |

---

### 5. Customer BL Service (Port 8007)

Tenant-isolated customer CRUD with notes and job-history enrichment.

**Endpoints** — prefix `/api/v1`:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/customers/` | List/search customers (tenant-scoped) |
| GET | `/customers/search` | Dedicated search (autocomplete) |
| POST | `/customers/` | Create customer |
| GET | `/customers/{id}` | Get customer (enriched with jobs + notes) |
| PUT | `/customers/{id}` | Update customer |
| DELETE | `/customers/{id}` | Soft-delete (owner/admin only) |
| GET | `/notes/{customer_id}` | List customer notes |
| POST | `/notes/{customer_id}` | Add customer note |
| PUT | `/notes/{id}` | Update a note |
| DELETE | `/notes/{id}` | Delete a note (owner/admin only) |
| GET | `/health` | Health check |

---

### 6. User DB Access Service (Port 8001) — Internal Only

Pure CRUD for users and employees — **no authentication, blocked by NGINX**.

**Endpoints** — prefix `/api/v1`:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/users/` | List users (with filtering/pagination) |
| POST | `/users/` | Create user |
| GET | `/users/{id}` | Get user by ID (with employee details) |
| PUT | `/users/{id}` | Update user |
| DELETE | `/users/{id}` | Deactivate user |
| POST | `/employees/` | Create employee details |
| GET | `/employees/{id}` | Get employee by ID |
| PUT | `/employees/{id}` | Update employee details |
| GET | `/employees/owner/{id}` | List employees under an owner |
| POST | `/internal/authenticate` | Service-to-service: verify credentials |
| GET | `/health` | Health check |

---

### 7. Customer DB Access Service (Port 8002) — Internal Only

Pure CRUD for customers and notes — **no authentication, blocked by NGINX**.

**Endpoints** — prefix `/api/v1`:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/customers/` | List customers (owner_id required) |
| POST | `/customers/` | Create customer |
| GET | `/customers/{id}` | Get customer by ID |
| PUT | `/customers/{id}` | Update customer |
| DELETE | `/customers/{id}` | Deactivate customer |
| GET | `/customer-notes/{customer_id}` | List customer notes |
| POST | `/customer-notes/` | Create note |
| PUT | `/customer-notes/{id}` | Update note |
| DELETE | `/customer-notes/{id}` | Delete note |
| GET | `/health` | Health check |

---

### 8. Job DB Access Service (Port 8003) — Internal Only

Pure CRUD for jobs, calendar queries, and audit history — **no authentication, blocked by NGINX**.

**Endpoints** — prefix `/api/v1`:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/jobs/` | List jobs (owner_id required, filterable) |
| POST | `/jobs/` | Create job |
| GET | `/jobs/queue` | Unscheduled jobs |
| GET | `/jobs/calendar` | Calendar view (date range) |
| GET | `/jobs/{id}` | Get job by ID (with optional history) |
| PUT | `/jobs/{id}` | Update job |
| PATCH | `/jobs/{id}/status` | Update job status |
| DELETE | `/jobs/{id}` | Delete job |
| GET | `/jobs/{id}/history` | Get job change history |
| GET | `/health` | Health check |

---

### 9. Frontend Service (Port 8000)

Server-side rendered UI with HTMX for partial page updates.

| Component | Technology |
|-----------|-----------|
| Templating | Jinja2 with template inheritance (`base.html` → `pages/` → `partials/`) |
| Interactivity | HTMX (`hx-get`, `hx-post`, `hx-swap`) for zero-JS AJAX |
| Reactivity | Alpine.js for modals, dropdowns, form state |
| Styling | Tailwind CSS via CDN |
| API proxy | All `/api/*` requests forwarded to BL services |

**Pages:**

| Route | Description |
|-------|-------------|
| `/` | Calendar page (main view) |
| `/calendar` | Calendar with grid partial |
| `/calendar/grid` | HTMX partial — calendar grid |
| `/calendar/day/{date}` | HTMX partial — day detail |
| `/calendar/queue` | HTMX partial — job queue panel |
| `/calendar/job-form` | HTMX partial — job create/edit modal |

---

### 10. Redis Cache (Port 6379) — Internal Only

Async Redis 7-alpine instance providing sub-millisecond caching across the platform.

| Feature | Detail |
|---------|--------|
| Image | `redis:7-alpine` |
| Max memory | 128 MB with `allkeys-lru` eviction |
| Persistence | AOF (append-only file) on `redis_data` volume |
| Healthcheck | `redis-cli ping` every 10 s |
| DB isolation | Each service uses a separate logical database |

**Database Allocation:**

| DB | Service | Purpose | Key Prefixes |
|----|---------|---------|-------------|
| 0 | Auth Service | Token blacklist — JTIs stored with TTL matching token expiry | `blacklist:jti:<jti>` |
| 1 | User BL Service | Response caching for user/employee queries | `user:bl:user:*`, `user:bl:users:*`, `user:bl:employees:*` |
| 2 | Job BL Service | Calendar, queue, and job response caching | `job:bl:job:*`, `job:bl:jobs:*`, `job:bl:calendar:*`, `job:bl:queue:*` |
| 3 | Customer BL Service | Customer and notes response caching | `cust:bl:customer:*`, `cust:bl:customers:*`, `cust:bl:notes:*` |

**Cache Strategy:**

| Operation | Behaviour |
|-----------|-----------|
| GET (read) | **Read-through** — check Redis first; on miss, fetch from downstream service, then populate cache |
| POST/PUT/DELETE (write) | **Cache invalidation** — delete the specific key and pattern-wipe related list caches |
| TTL (short) | 30 s — paginated lists, calendar views |
| TTL (medium) | 120 s — single-resource lookups |
| TTL (long) | 300 s — rarely-changing reference data |
| Failure mode | Graceful degradation — Redis errors are logged but never block the request |

---

## Database Schema

**8 tables** initialised by `scripts/init-db.sql`:

| Table | Service Domain | Key Columns |
|-------|---------------|-------------|
| `users` | User | id, email, hashed_password, role, owner_id, tenant isolation |
| `employees` | User | id, user_id (FK), phone, specialisation, hourly_rate |
| `customers` | Customer | id, owner_id, name, email, phone, address |
| `customer_notes` | Customer | id, customer_id (FK), content, created_by |
| `jobs` | Job | id, owner_id, customer_id, assigned_to, status, scheduled dates |
| `job_history` | Job | id, job_id (FK), changed_by, field, old/new values (audit trail) |
| `refresh_tokens` | Auth | id, user_id, token_hash (SHA-256), expires_at, revoked |
| `token_blacklist` | Auth | id, jti, blacklisted_at |

Additional database objects: `uuid-ossp` extension, `update_updated_at_column()` trigger function, automatic `updated_at` triggers on 5 tables, `cleanup_expired_auth_tokens()` maintenance function, and demo seed data.

---

## Quick Start

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose
- Python 3.11+ (for local development only)

### Running with Docker (Recommended)

```bash
# 1. Clone and navigate
git clone <repository-url>
cd yr4-projectdevelopmentrepo

# 2. Copy environment template
cp .env.example .env

# 3. Build and start all 10 services
docker-compose up -d --build

# 4. Open the application
#    → http://localhost (NGINX gateway on port 80)
```

All services start behind NGINX — **port 80 is the only exposed port** (plus 5432 for direct DB access during development).

### Demo Credentials

| Role | Email | Password |
|------|-------|----------|
| Owner | `owner@demo.com` | `password123` |
| Employee | `employee@demo.com` | `password123` |

### Useful Commands

```bash
# View logs for a specific service
docker-compose logs -f auth-service

# Restart a single service
docker-compose restart job-bl-service

# Stop everything
docker-compose down

# Stop and remove data volumes
docker-compose down -v

# Rebuild a single service after code changes
docker-compose up -d --build customer-bl-service
```

---

## Local Development

For running services outside Docker (useful for debugging with hot-reload):

```bash
# 1. Start the database and Redis
docker-compose up -d db redis

# 2. Create a virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS/Linux

# 3. Install dependencies for any service
pip install -r services/auth-service/requirements.txt
pip install -r services/user-bl-service/requirements.txt
# ... etc.

# 4. Run a service with hot-reload
cd services/user-bl-service
uvicorn app.main:app --port 8004 --reload
```

Each service has its own `requirements.txt`. The shared library at `services/shared/common/` is automatically added to the Python path.

---

## Running Tests

The project contains **150 test functions** across **9 test files** using pytest.

```bash
# Run tests for a specific service
cd services/auth-service && pytest app/tests/ -v

# Run with coverage report
cd services/job-bl-service && pytest app/tests/ -v --cov=app --cov-report=html

# Run ALL tests across all services (from project root)
for dir in services/*/; do
  if [ -d "$dir/app/tests" ]; then
    echo "Testing $dir..."
    cd "$dir" && pytest app/tests/ -v && cd ../..
  fi
done
```

### Test Breakdown

| Service | Test File | Tests |
|---------|-----------|:-----:|
| auth-service | `app/tests/test_auth.py` | 35 |
| user-db-access-service | `app/tests/test_user.py` | 21 |
| job-db-access-service | `app/tests/test_job.py` | 20 |
| customer-db-access-service | `app/tests/test_customer.py` | 16 |
| user-bl-service | `app/tests/test_users.py` | 14 |
| frontend | `app/tests/test_calendar.py` | 14 |
| customer-bl-service | `app/tests/test_customers.py` | 12 |
| job-bl-service | `app/tests/test_jobs.py` | 12 |
| frontend | `app/tests/test_api_proxy.py` | 6 |
| | **Total** | **150** |

Tests use `TestClient`, `AsyncMock` for service-to-service calls, and in-memory SQLite for DB-access service tests.

---

## Project Structure

```
yr4-projectdevelopmentrepo/
├── docker-compose.yml                    # Orchestrates all 11 services
├── .env.example                          # Environment variable template
├── README.md                             # This file
├── scripts/
│   └── init-db.sql                       # DB schema, triggers, seed data (8 tables)
│
└── services/
    ├── shared/
    │   └── common/                       # Shared library (all services import this)
    │       ├── __init__.py
    │       ├── config.py                 # Pydantic Settings — all service URLs, DB, Redis config
    │       ├── database.py               # SQLAlchemy async engine + session factory
    │       ├── redis.py                  # Async Redis client + cache helpers (get/set/delete/pattern)
    │       ├── schemas.py                # Common Pydantic response schemas
    │       └── exceptions.py             # Base exception classes
    │
    ├── nginx/                            # API Gateway
    │   ├── nginx.conf                    # Full NGINX config (rate-limit, security, routing)
    │   └── Dockerfile
    │
    ├── auth-service/                     # Authentication & Authorisation
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── models/                   # SQLAlchemy models (refresh_tokens, blacklist)
    │   │   ├── schemas/                  # Pydantic request/response schemas
    │   │   ├── crud/                     # Token CRUD operations
    │   │   ├── api/                      # FastAPI routes
    │   │   ├── dependencies.py           # Auth dependency injection
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    ├── user-bl-service/                  # User Business Logic
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── schemas.py                # BL-specific schemas
    │   │   ├── service_client.py         # HTTP client → user-db-access-service
    │   │   ├── dependencies.py           # Auth + tenant injection
    │   │   ├── api/routes.py
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    ├── job-bl-service/                   # Job Business Logic
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── schemas.py
    │   │   ├── service_client.py         # HTTP client → job-db-access + customer-db-access
    │   │   ├── dependencies.py
    │   │   ├── logic/
    │   │   │   └── scheduling.py         # Conflict detection algorithms
    │   │   ├── api/routes.py
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    ├── customer-bl-service/              # Customer Business Logic
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── schemas.py
    │   │   ├── service_client.py         # HTTP client → customer-db-access + job-db-access
    │   │   ├── dependencies.py
    │   │   ├── api/routes.py
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    ├── user-db-access-service/           # User Data Access (internal)
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── models/                   # SQLAlchemy: users, employees tables
    │   │   ├── schemas/                  # Pydantic CRUD schemas
    │   │   ├── crud/                     # Raw DB operations
    │   │   ├── api/routes.py
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    ├── customer-db-access-service/       # Customer Data Access (internal)
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── models/
    │   │   ├── schemas/
    │   │   ├── crud/
    │   │   ├── api/routes.py
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    ├── job-db-access-service/            # Job Data Access (internal)
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── models/
    │   │   ├── schemas/
    │   │   ├── crud/
    │   │   ├── api/routes.py
    │   │   └── tests/
    │   ├── Dockerfile
    │   └── requirements.txt
    │
    └── frontend/                         # Web UI
        ├── app/
        │   ├── main.py
        │   ├── routes/
        │   │   ├── calendar.py           # Page routes (Jinja2 templates)
        │   │   └── api_proxy.py          # /api/* → BL services
        │   ├── templates/
        │   │   ├── base.html             # Layout with Tailwind + HTMX + Alpine
        │   │   ├── pages/                # Full page templates
        │   │   └── partials/             # HTMX partial fragments
        │   ├── static/                   # CSS, JS assets
        │   └── tests/
        ├── Dockerfile
        └── requirements.txt
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `POSTGRES_USER` | `crm_user` | PostgreSQL username |
| `POSTGRES_PASSWORD` | `crm_password` | PostgreSQL password |
| `POSTGRES_DB` | `crm_calendar` | PostgreSQL database name |
| `SECRET_KEY` | `your-secret-key-...` | JWT signing key (**change in production**) |
| `DEBUG` | `false` | Enable debug mode |
| `DATABASE_URL` | auto-constructed | Full PostgreSQL connection string (`postgresql+asyncpg://`) |
| `REDIS_URL` | `redis://redis:6379/<db>` | Redis connection — DB 0 (auth), 1 (user-bl), 2 (job-bl), 3 (customer-bl) |
| `CACHE_TTL_SHORT` | `30` | Short cache TTL in seconds (lists, calendar) |
| `CACHE_TTL_MEDIUM` | `120` | Medium cache TTL in seconds (single resources) |
| `CACHE_TTL_LONG` | `300` | Long cache TTL in seconds (reference data) |

Service URLs are resolved automatically via Docker Compose DNS (service names).

---

## Port Reference

| Port | Service | Exposed To |
|------|---------|-----------|
| **80** | NGINX Gateway | **Public** (only exposed port) |
| 5432 | PostgreSQL | Host (dev only) |
| 6379 | Redis | Internal (Docker network) |
| 8000 | Frontend | Internal (Docker network) |
| 8001 | User DB Access | Internal |
| 8002 | Customer DB Access | Internal |
| 8003 | Job DB Access | Internal |
| 8004 | User BL Service | Internal (via NGINX) |
| 8005 | Auth Service | Internal (via NGINX) |
| 8006 | Job BL Service | Internal (via NGINX) |
| 8007 | Customer BL Service | Internal (via NGINX) |

---

## Technologies Used

### Frontend
| Technology | Version | Purpose |
|-----------|---------|---------|
| HTMX | 1.9.10 | HTML-driven AJAX — partial page updates without writing JavaScript |
| Alpine.js | 3.x | Lightweight reactivity for modals, dropdowns, form state |
| Tailwind CSS | CDN | Utility-first CSS framework |
| Jinja2 | — | Server-side templating with inheritance |

### Backend
| Technology | Version | Purpose |
|-----------|---------|---------|
| FastAPI | latest | Async Python web framework with auto-generated OpenAPI docs |
| SQLAlchemy | 2.0 | Async ORM (`AsyncSession`, `asyncpg` driver) with type hints |
| asyncpg | latest | High-performance async PostgreSQL driver |
| Pydantic | 2.x | Data validation, serialisation, and settings management |
| python-jose | — | JWT token creation and validation (HS256) |
| passlib[bcrypt] | — | Password hashing |
| httpx | — | Async HTTP client for inter-service communication |
| redis (aio) | ≥ 5.0 | Async Redis client for caching and token blacklist |

### Infrastructure
| Technology | Version | Purpose |
|-----------|---------|---------|
| Docker Compose | 3.8 | Multi-container orchestration |
| NGINX | 1.25-alpine | Reverse proxy, rate limiting, security headers |
| PostgreSQL | 15-alpine | Relational database with triggers and audit trails || Redis | 7-alpine | In-memory cache — token blacklist, response caching (128 MB, LRU, AOF) || pytest | latest | Testing framework (150 tests) |

---

## License

MIT License
