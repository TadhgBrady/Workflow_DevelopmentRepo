# CRM Calendar — Multi-Tenant Workflow Platform

A **multi-tenant workflow and calendar management platform** for small service businesses. Built as a layered microservices application with **11 Docker services**, **260 automated tests**, and enterprise-grade security.

Business owners sign up, create their company workspace, invite employees, manage customers, and schedule jobs — all within an isolated tenant that is invisible to every other business on the platform.

---

## Table of Contents

- [What Does This App Do?](#what-does-this-app-do)
- [Architecture Overview](#architecture-overview)
- [How the Layers Work Together](#how-the-layers-work-together)
- [Authentication & Login Flow](#authentication--login-flow)
- [Multi-Tenancy — Data Isolation](#multi-tenancy--data-isolation)
- [Request Lifecycle — End to End](#request-lifecycle--end-to-end)
- [Database Schema](#database-schema)
- [Service Reference](#service-reference)
- [Redis Caching Strategy](#redis-caching-strategy)
- [Frontend & UI](#frontend--ui)
- [Getting Started](#getting-started)
- [Running Tests](#running-tests)
- [Project Structure](#project-structure)
- [Environment Variables](#environment-variables)
- [Technologies Used](#technologies-used)

---

## What Does This App Do?

CRM Calendar is a platform for trades and service businesses (plumbers, electricians, cleaning companies, etc.) to manage their day-to-day operations:

| Feature | What It Does |
|---------|-------------|
| **Calendar** | Visual month-view calendar showing all scheduled jobs. Click a day to see details, drag to reschedule. |
| **Job Management** | Create, assign, and track jobs through their lifecycle: pending → scheduled → in progress → completed. |
| **Employee Management** | Invite team members, assign roles, track skills and hourly rates. |
| **Customer Records** | Store customer contact details, addresses, and company information. |
| **Customer Notes** | Attach notes to customers — call logs, follow-ups, preferences. |
| **Scheduling** | Assign jobs to employees with automatic conflict detection (no double-booking). |
| **Job Queue** | Unscheduled jobs sit in a sidebar queue ready to be dragged onto the calendar. |
| **Multi-Business** | Multiple businesses share the platform but each one's data is completely invisible to others. |

---

## Architecture Overview

The application follows a **layered microservices** design. Each layer has a clear responsibility and communicates only with the layer directly below it.

```
                              ┌────────────────────────────┐
                              │       Client Browser       │
                              └─────────────┬──────────────┘
                                            │  Port 80
                              ┌─────────────▼──────────────┐
                              │     NGINX API Gateway      │
                              │   Rate limiting · Security  │
                              │   headers · Gzip · Routing  │
                              └──┬────┬────┬────┬────┬─────┘
          ┌───────────────────────┘    │    │    │    └───────────────────────┐
          ▼                           ▼    │    ▼                            ▼
  ┌───────────────┐  ┌────────────────┐   │  ┌─────────────────┐  ┌──────────────────┐
  │   Frontend    │  │  Auth Service  │   │  │  Job BL Service │  │ Customer BL Svc  │
  │    :8000      │  │     :8005      │   │  │     :8006       │  │      :8007       │
  │ (Jinja2+HTMX) │  │  (JWT, Login,  │   │  │  (Scheduling,   │  │   (CRUD, Notes,  │
  │               │  │  Multi-tenant) │   │  │   Conflicts,    │  │   Enrichment)    │
  └───────────────┘  └───────┬────────┘   │  │   Calendar)     │  └────────┬─────────┘
                             │            │  └───────┬─────────┘           │
                             │  ┌─────────▼──┐       │                     │
                             │  │ User BL Svc│       │                     │
                             │  │   :8004    │       │                     │
                             │  │(Users,Roles│       │                     │
                             │  │Invitations)│       │                     │
                             │  └──────┬─────┘       │                     │
       ┌───────────────────────────────┼─────────────┼─────────────────────┘
       │  DB Access Layer    │         │             │  (Internal only — blocked by NGINX)
       ▼                     ▼         ▼             ▼
  ┌───────────────┐  ┌────────────────┐  ┌─────────────────┐
  │ Customer DB   │  │   User DB      │  │    Job DB       │
  │ Access :8002  │  │  Access :8001  │  │   Access :8003  │
  └───────┬───────┘  └───────┬────────┘  └────────┬────────┘
          │                  │                     │
          └──────────────────┼─────────────────────┘
                             ▼
                   ┌──────────────────┐       ┌──────────────────┐
                   │   PostgreSQL     │       │      Redis       │
                   │     :5432        │       │      :6379       │
                   │   (9 tables)     │       │  (Caching + Auth)│
                   └──────────────────┘       └──────────────────┘
```

> **Note:** The Auth Service talks **directly** to User DB Access (`:8001`) — it calls `POST /internal/authenticate` to verify credentials and look up user details. It does not go through a BL layer.

### Layer Responsibilities

| Layer | Services | What It Does |
|-------|----------|-------------|
| **Gateway** | NGINX (:80) | The only public port. Handles rate limiting, security headers, compression, and routes requests to the correct service. Blocks direct access to DB services. |
| **Presentation** | Frontend (:8000) | Renders HTML pages using Jinja2 templates with HTMX for live partial updates and Alpine.js for interactive components. |
| **Authentication** | Auth Service (:8005) | Issues and verifies JWT tokens, manages refresh tokens, maintains a token blacklist in Redis for instant revocation. |
| **Business Logic** | User BL (:8004), Job BL (:8006), Customer BL (:8007) | Enforces permissions, tenant isolation, scheduling rules, and data enrichment. Validates every request through the Auth Service before touching data. |
| **Data Access** | User DB (:8001), Customer DB (:8002), Job DB (:8003) | Pure database CRUD. No authentication, no business rules. Only reachable from inside the Docker network. |
| **Caching** | Redis (:6379) | Token blacklist (instant logout), response caching for BL services (reduces database load). |
| **Storage** | PostgreSQL (:5432) | 9 tables with automatic timestamps, audit trails, and demo seed data. |

> **Why separate BL and DB layers?** This separation means the data layer can be replicated or optimised without affecting business rules. The BL layer benefits from Redis caching to avoid redundant database calls. Each layer scales independently.

---

## How the Layers Work Together

When a user interacts with the app, their request passes through every layer. Here is what happens when an employee views a job:

```
  Employee clicks on a job in the calendar
    │
    ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │  1. BROWSER                                                        │
  │     authFetch('/api/v1/jobs/42') automatically attaches the        │
  │     JWT token from localStorage as a Bearer header                 │
  └──────────────────────────────┬──────────────────────────────────────┘
                                 │
                                 ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │  2. NGINX GATEWAY  (Port 80)                                       │
  │     • Checks rate limit (30 req/s per IP)                          │
  │     • Adds security headers (HSTS, X-Frame-Options, etc.)          │
  │     • Path /api/v1/jobs/* → forwards to job-bl-service:8006        │
  └──────────────────────────────┬──────────────────────────────────────┘
                                 │
                                 ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │  3. JOB BL SERVICE  (Port 8006)                                    │
  │     a) Extracts the Bearer token from the request                  │
  │     b) Sends token to auth-service:8005/api/v1/auth/verify         │
  │     c) Auth service decodes JWT → returns user_id, owner_id, role  │
  │     d) BL service checks: does the job belong to this tenant?      │
  │     e) Fetches the job from job-db-access-service:8003             │
  │     f) Fetches the customer name from customer-db-access:8002      │
  │     g) Fetches the employee name from user-db-access:8001          │
  │     h) Merges everything into one enriched response                │
  └──────────────────────────────┬──────────────────────────────────────┘
                                 │
                                 ▼
  ┌─────────────────────────────────────────────────────────────────────┐
  │  4. RESPONSE                                                       │
  │     {                                                              │
  │       "id": 42,                                                    │
  │       "title": "Kitchen Renovation",                               │
  │       "customer_name": "John Smith",     ← enriched                │
  │       "assigned_to_name": "Demo Employee", ← enriched              │
  │       "status": "scheduled",                                       │
  │       "start_time": "2026-02-13T09:00:00Z"                        │
  │     }                                                              │
  └─────────────────────────────────────────────────────────────────────┘
```

**Key point:** The BL service never trusts the caller. It always verifies the JWT through the Auth Service first, then uses the `owner_id` claim to ensure the user can only see data belonging to their business.

---

## Authentication & Login Flow

### How Login Works

Authentication uses **JWT (JSON Web Tokens)** — short-lived access tokens for API requests and longer-lived refresh tokens to stay logged in.

```
  ┌──────────┐          ┌─────────┐          ┌──────────┐          ┌──────────┐
  │  Browser │          │  NGINX  │          │   Auth   │          │ User DB  │
  │          │          │  :80    │          │  Service │          │ Access   │
  └────┬─────┘          └────┬────┘          └────┬─────┘          └────┬─────┘
       │  POST /api/v1/auth/login                 │                     │
       │  { email, password }                     │                     │
       │─────────────────────►│                    │                     │
       │                      │────────────────────►                    │
       │                      │                    │                     │
       │                      │     Step 1: Forward credentials         │
       │                      │                    │──────────────────────►
       │                      │                    │  POST /internal/    │
       │                      │                    │  authenticate       │
       │                      │                    │  {email, password}  │
       │                      │                    │                     │
       │                      │                    │  Step 2: User DB    │
       │                      │                    │  looks up email,    │
       │                      │                    │  verifies bcrypt    │
       │                      │                    │  hash, returns      │
       │                      │                    │  user_id, role,     │
       │                      │                    │  owner_id,          │
       │                      │                    │  company_id         │
       │                      │                    │◄──────────────────────
       │                      │                    │                     │
       │                      │     Step 3: Auth service creates:       │
       │                      │     • JWT access token (30 min)         │
       │                      │       with user_id, email, role,        │
       │                      │       owner_id, company_id baked in     │
       │                      │     • Random refresh token              │
       │                      │       (hashed + stored in DB)           │
       │                      │                    │                     │
       │                      │◄────────────────────                    │
       │◄─────────────────────│                    │                     │
       │                      │                    │                     │
       │  Step 4: Browser stores tokens in localStorage                 │
       │  Every future request uses authFetch() which                   │
       │  attaches "Authorization: Bearer <token>"                      │
       │                      │                    │                     │
```

### What's Inside a JWT Token

Every access token contains the full tenant context so services never need a database lookup to know who's asking:

```json
{
  "sub": "2",
  "email": "employee@demo.com",
  "role": "employee",
  "owner_id": 1,
  "company_id": 1,
  "jti": "a1b2c3d4e5f6",
  "exp": 1738444800,
  "token_type": "access"
}
```

| Claim | Purpose |
|-------|---------|
| `sub` | User's database ID |
| `email` | User's email address |
| `role` | Permission level (`owner`, `admin`, `employee`, `viewer`) |
| `owner_id` | **Tenant isolation key** — all data queries are filtered by this |
| `company_id` | Company metadata reference (name, address, branding) |
| `jti` | Unique token ID — used for blacklisting on logout |
| `exp` | Expiry timestamp — tokens are valid for 30 minutes |

### How BL Services Verify Every Request

No BL service trusts a token on its own. Every incoming request triggers a verification call to the Auth Service:

```python
# Inside every BL service (dependencies.py)
async def get_current_user(token: str) -> CurrentUser:
    # 1. Send the token to auth-service for validation
    resp = await auth_client.post(
        "http://auth-service:8005/api/v1/auth/verify",
        json={"access_token": token},
    )
    # 2. Auth service decodes the JWT, checks expiry,
    #    checks if the jti is blacklisted in Redis
    # 3. Returns user context or rejects with 401
    data = resp.json()
    return CurrentUser(
        user_id=data["user_id"],
        owner_id=data["owner_id"],  # ← The tenant key
        role=data["role"],
    )
```

### Token Refresh & Logout

| Action | What Happens |
|--------|-------------|
| **Token expires** | `authFetch()` in the browser detects a 401 response, silently calls `POST /api/v1/auth/refresh` with the refresh token, stores the new access token, and retries the original request. The user never notices. |
| **User logs out** | The refresh token is revoked in the database. The access token's `jti` is added to the Redis blacklist so it's rejected instantly on the next request. `localStorage` is cleared and the user is redirected to `/login`. |
| **Revoke all sessions** | All refresh tokens for the user are revoked at once. Useful if an account is compromised. |

### Rate Limiting

NGINX protects the auth endpoints from brute-force attacks:

| Endpoint | Rate Limit | Purpose |
|----------|-----------|---------|
| `/api/v1/auth/*` | 5 requests/second per IP | Prevents password guessing |
| `/api/v1/*` (all other API) | 30 requests/second per IP | General abuse prevention |

---

## Multi-Tenancy — Data Isolation

### The Simple Explanation

Think of the platform like an **apartment building**:

- Each **company** is a separate apartment (tenant)
- Each apartment has an **owner** (the business owner account)
- The owner can invite **employees** (team members with limited permissions)
- Each apartment has its own **customers, jobs, and notes**
- Nobody can see or access another apartment's data
- The building (database) is shared, but data is kept completely separate

### How It Works Technically

The system uses a **hybrid isolation model** combining two mechanisms:

| Mechanism | What It Does |
|-----------|-------------|
| `companies` table | Stores business identity — company name, address, phone, email, logo |
| `owner_id` on every resource | Provides fast, indexed data filtering without expensive JOINs |
| `company_id` on users | Links users to their company for metadata lookups |
| `company_id` in JWT | Embedded in every token so services have instant company context |

### The owner_id Chain

```
                    ┌─────────────────────────────────────────────┐
                    │              companies                      │
                    │  id=1  "Acme Plumbing Ltd."                 │
                    └───────────────────┬─────────────────────────┘
                                        │ company_id
                    ┌───────────────────▼─────────────────────────┐
                    │              users                          │
                    │  id=1  owner@acme.ie    role=owner          │
                    │  id=2  emp1@acme.ie     role=employee       │──── owner_id → 1
                    │  id=3  emp2@acme.ie     role=employee       │──── owner_id → 1
                    └──┬──────────────────────────────────────────┘
                       │ owner_id
        ┌──────────────┼──────────────┐
        ▼              ▼              ▼
  ┌──────────┐  ┌──────────┐  ┌──────────┐
  │customers │  │employees │  │  jobs    │
  │owner_id=1│  │owner_id=1│  │owner_id=1│
  └──────────┘  └──────────┘  └──────────┘
        │
        ▼
  ┌──────────────┐
  │customer_notes│
  └──────────────┘
```

Every query is automatically scoped by `owner_id`. A user from Acme Plumbing (`owner_id=1`) can never see data belonging to Widget Services (`owner_id=10`), because every SQL query includes `WHERE owner_id = <value from JWT>`.

### Isolation is Enforced at Every Layer

```
  1. User logs in
     └─ Auth service creates JWT with owner_id=1

  2. User requests GET /api/v1/customers/
     ├─ NGINX forwards to customer-bl-service
     ├─ BL service validates JWT → extracts owner_id=1
     ├─ BL service calls customer-db-access: GET /customers/?owner_id=1
     ├─ DB layer queries: SELECT * FROM customers WHERE owner_id = 1
     └─ Response contains ONLY this tenant's customers

  3. User tries to access another tenant's customer (GET /api/v1/customers/999)
     ├─ Customer 999 has owner_id=10 (different tenant)
     ├─ BL service checks: customer.owner_id ≠ current_user.owner_id
     └─ Returns 403 Forbidden

  4. Enforcement checkpoints:
     ✓ JWT extraction         (auth layer)
     ✓ owner_id filtering     (business logic layer)
     ✓ WHERE clause in SQL    (data access layer)
```

### Role-Based Access Control

Within a tenant, different roles have different permissions:

| Role | Can View Data | Can Create/Edit | Can Delete | Can Invite Users |
|------|:---:|:---:|:---:|:---:|
| **Owner** | ✓ | ✓ | ✓ | ✓ |
| **Admin** | ✓ | ✓ | ✓ | ✓ |
| **Employee** | ✓ | ✓ (own assigned jobs) | ✗ | ✗ |
| **Viewer** | ✓ | ✗ | ✗ | ✗ |

Role enforcement happens in the BL layer using a `require_role()` dependency:

```python
# Only owners and admins can delete
@router.delete("/jobs/{job_id}")
async def delete_job(
    current_user = Depends(require_role("owner", "admin")),
):
    ...
```

---

## Request Lifecycle — End to End-TEST

This section traces a complete **create job** request from button click to database insert, showing exactly which services are involved and what each one does.

```
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 1 — BROWSER                                               │
  │                                                                  │
  │  User fills in the "New Job" form and clicks Save.               │
  │  authFetch() sends POST /api/v1/jobs with the JWT token.         │
  └──────────────────────────────┬───────────────────────────────────┘
                                 ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 2 — NGINX  (Port 80)                                      │
  │                                                                  │
  │  • Applies rate limit (30 req/s)                                 │
  │  • Matches /api/v1/jobs/* → proxies to job-bl-service:8006      │
  │  • Adds security headers to the response                        │
  └──────────────────────────────┬───────────────────────────────────┘
                                 ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 3 — JOB BL SERVICE: AUTH CHECK  (Port 8006)               │
  │                                                                  │
  │  a) Extract Bearer token from Authorization header               │
  │  b) POST token to auth-service:8005/verify                      │
  │     → Auth service checks: is the token valid? Is it expired?    │
  │       Is the jti blacklisted in Redis?                           │
  │     → Returns: user_id=2, owner_id=1, role=employee              │
  └──────────────────────────────┬───────────────────────────────────┘
                                 ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 4 — JOB BL SERVICE: VALIDATE CUSTOMER  (Port 8006)        │
  │                                                                  │
  │  Before creating a job, the BL service must verify the           │
  │  customer actually belongs to the same tenant. The job-db        │
  │  service knows nothing about customers, so this cross-domain     │
  │  check can only happen at the BL layer.                          │
  │                                                                  │
  │  a) GET customer-db-access:8002/customers/{id}                  │
  │     → Fetches customer record including its owner_id             │
  │  b) Compare: customer.owner_id == current_user.owner_id?         │
  │     → If different tenant → 400 "Customer not found"             │
  │     → If same tenant → proceed                                   │
  └──────────────────────────────┬───────────────────────────────────┘
                                 ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 5 — JOB BL SERVICE: PREPARE PAYLOAD  (Port 8006)          │
  │                                                                  │
  │  a) Validate time: start_time must be before end_time            │
  │                                                                  │
  │  b) Translate field names (BL → DB):                             │
  │       assigned_to → assigned_employee_id                         │
  │       address → location                                         │
  │                                                                  │
  │  c) Inject tenant context from JWT:                              │
  │       payload["owner_id"] = current_user.owner_id                │
  │       payload["created_by_id"] = current_user.user_id            │
  └──────────────────────────────┬───────────────────────────────────┘
                                 ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 6 — JOB DB ACCESS SERVICE  (Port 8003)                    │
  │                                                                  │
  │  • Validates the payload against the Pydantic schema             │
  │  • Creates a SQLAlchemy Job object                               │
  │  • INSERT INTO jobs (...) VALUES (...)                           │
  │  • Returns the created job with its new ID and DB field names    │
  └──────────────────────────────┬───────────────────────────────────┘
                                 ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  STEP 7 — JOB BL SERVICE: POST-PROCESSING  (Port 8006)          │
  │                                                                  │
  │  a) Translate DB field names back to public API names:           │
  │       assigned_employee_id → assigned_to                         │
  │       location → address                                         │
  │                                                                  │
  │  b) Invalidate Redis cache keys:                                 │
  │       job:bl:jobs:*       (list caches)                          │
  │       job:bl:calendar:*   (calendar views)                       │
  │       job:bl:queue:*      (job queue)                            │
  │     Ensures next GET request fetches fresh data.                 │
  │                                                                  │
  │  c) Return 201 Created with the job in the public API format.    │
  └─────────────────────────────────────────────────────────────────┘
```

### Field Translation (BL ↔ DB)

The BL layer presents a user-friendly API with readable field names, while the DB layer uses precise database column names. Translation happens automatically in the service client:

| Public API (BL) | Database Column (DB) | Service |
|-----------------|---------------------|---------|
| `assigned_to` | `assigned_employee_id` | Job BL |
| `address` | `location` | Job BL |
| `first_name` + `last_name` | `name` | Customer BL |
| `company` | `company_name` | Customer BL |

---

## Database Schema

PostgreSQL 15 with **9 tables**, automatic `updated_at` triggers, and demo seed data.
All tables are created by [`scripts/init-db.sql`](scripts/init-db.sql) on first launch.

### Entity Relationship Diagram

```
  ┌──────────────┐
  │  companies   │
  │──────────────│
  │ PK id        │◄──────────────────────┐
  │ name         │                       │
  │ address      │                       │ company_id
  │ phone        │                       │
  │ email        │                       │
  │ eircode      │          ┌────────────┼────────────────────────────┐
  │ logo_url     │          │            │                            │
  └──────────────┘          │  ┌─────────▼──────────┐                │
                            │  │      users         │                │
                            │  │────────────────────│                │
                            │  │ PK id              │◄───────┐      │
                            │  │ email (unique)     │        │      │
                            │  │ hashed_password    │  owner_id     │
                            │  │ first_name         │  (self-ref)   │
                            │  │ last_name          │        │      │
                            │  │ role               │────────┘      │
                            │  │ FK owner_id        │               │
                            │  │ FK company_id      │───────────────┘
                            │  └──┬──────┬──────┬───┘
                            │     │      │      │
          ┌─────────────────┘     │      │      └─────────────────┐
          │                       │      │                        │
          ▼                       ▼      ▼                        ▼
  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐
  │  employees   │  │  customers   │  │    jobs      │  │ refresh_tokens   │
  │──────────────│  │──────────────│  │──────────────│  │──────────────────│
  │ PK id        │  │ PK id        │  │ PK id        │  │ PK id            │
  │ FK user_id   │  │ FK owner_id  │  │ FK owner_id  │  │ FK user_id       │
  │ FK owner_id  │  │ name         │  │ FK customer  │  │ token_hash       │
  │ department   │  │ email        │  │ FK employee  │  │ expires_at       │
  │ position     │  │ phone        │  │ FK created_by│  │ is_revoked       │
  │ hourly_rate  │  │ address      │  │ title        │  └──────────────────┘
  │ skills       │  │ company_name │  │ status       │
  └──────────────┘  └──────┬───────┘  │ priority     │  ┌──────────────────┐
                           │          │ start_time   │  │ token_blacklist  │
                           ▼          │ end_time     │  │──────────────────│
                   ┌──────────────┐   │ location     │  │ PK id            │
                   │customer_notes│   └──────┬───────┘  │ jti (unique)     │
                   │──────────────│          │          │ FK user_id       │
                   │ PK id        │          ▼          │ expires_at       │
                   │ FK customer  │  ┌──────────────┐   └──────────────────┘
                   │ FK created_by│  │ job_history  │
                   │ content      │  │──────────────│
                   └──────────────┘  │ PK id        │
                                     │ FK job_id    │
                                     │ FK changed_by│
                                     │ field_changed│
                                     │ old_value    │
                                     │ new_value    │
                                     └──────────────┘
```

### Table Details

#### `companies` — Business Tenants

Each company represents one business using the platform. Links to all users via `company_id`.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `name` | `VARCHAR(255)` | `NOT NULL` | Company display name |
| `address` | `TEXT` | — | Business address |
| `phone` | `VARCHAR(50)` | — | Contact phone |
| `email` | `VARCHAR(255)` | — | Contact email |
| `eircode` | `VARCHAR(10)` | — | Irish postal code |
| `logo_url` | `VARCHAR(500)` | — | URL to company logo |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Soft-delete flag |
| `created_at` | `TIMESTAMPTZ` | auto | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | auto-trigger | Last modification |

---

#### `users` — Accounts & Authentication

Login credentials and identity. The `owner_id` self-reference creates the tenant hierarchy — owners have `NULL`, employees point to their owner.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `email` | `VARCHAR(255)` | `UNIQUE NOT NULL` | Login email |
| `hashed_password` | `VARCHAR(255)` | `NOT NULL` | Bcrypt hash |
| `first_name` | `VARCHAR(255)` | `NOT NULL` | First name |
| `last_name` | `VARCHAR(255)` | `NOT NULL` | Last name |
| `phone` | `VARCHAR(50)` | — | Contact phone |
| `role` | `VARCHAR(50)` | `CHECK IN (owner, admin, manager, employee, viewer)` | Permission level |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Soft-delete flag |
| `owner_id` | `INTEGER` | `FK → users(id)` | Tenant link — `NULL` for owners |
| `company_id` | `INTEGER` | `FK → companies(id)` | Company metadata link |
| `created_at` | `TIMESTAMPTZ` | auto | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | auto-trigger | Last modification |

---

#### `employees` — Staff Profiles

Extended details for users who work under a business owner. Linked 1:1 with a `users` row.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `user_id` | `INTEGER` | `NOT NULL FK → users(id)` | The user account |
| `owner_id` | `INTEGER` | `NOT NULL FK → users(id)` | The business owner |
| `department` | `VARCHAR(100)` | — | Department (e.g. "Operations") |
| `position` | `VARCHAR(100)` | — | Job title (e.g. "Technician") |
| `phone` | `VARCHAR(50)` | — | Contact phone |
| `hire_date` | `DATE` | — | Date hired |
| `hourly_rate` | `DECIMAL(10,2)` | — | Hourly pay rate |
| `skills` | `TEXT` | — | Comma-separated skills |
| `notes` | `TEXT` | — | Internal notes |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Active status |
| `created_at` | `TIMESTAMPTZ` | auto | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | auto-trigger | Last modification |

**Unique constraint:** `(user_id, owner_id)` — one employee record per user per tenant.

---

#### `customers` — Client Records

Customer contact details belonging to a specific business via `owner_id`.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `owner_id` | `INTEGER` | `NOT NULL FK → users(id)` | Tenant isolation |
| `name` | `VARCHAR(255)` | `NOT NULL` | Customer full name |
| `email` | `VARCHAR(255)` | — | Contact email |
| `phone` | `VARCHAR(50)` | — | Contact phone |
| `address` | `TEXT` | — | Street address |
| `eircode` | `VARCHAR(10)` | — | Irish postal code |
| `company_name` | `VARCHAR(255)` | — | Company name |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Soft-delete flag |
| `created_at` | `TIMESTAMPTZ` | auto | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | auto-trigger | Last modification |

---

#### `customer_notes` — CRM Notes

Free-text notes attached to customers for tracking interactions, follow-ups, and preferences.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `customer_id` | `INTEGER` | `NOT NULL FK → customers(id)` | The customer |
| `created_by_id` | `INTEGER` | `NOT NULL FK → users(id)` | Who wrote it |
| `content` | `TEXT` | `NOT NULL` | Note body |
| `created_at` | `TIMESTAMPTZ` | auto | When created |
| `updated_at` | `TIMESTAMPTZ` | auto-trigger | Last modification |

---

#### `jobs` — Work Orders & Calendar Events

The core scheduling entity. Jobs without a `start_time` appear in the unscheduled queue.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `title` | `VARCHAR(255)` | `NOT NULL` | Short job title |
| `description` | `TEXT` | — | Detailed description |
| `customer_id` | `INTEGER` | `FK → customers(id)` | Customer (nullable for internal tasks) |
| `owner_id` | `INTEGER` | `NOT NULL FK → users(id)` | Tenant isolation |
| `assigned_employee_id` | `INTEGER` | `FK → employees(id)` | Assigned employee |
| `created_by_id` | `INTEGER` | `NOT NULL FK → users(id)` | Who created it |
| `status` | `VARCHAR(50)` | `CHECK IN (pending, scheduled, in_progress, completed, cancelled, on_hold)` | Lifecycle state |
| `priority` | `VARCHAR(50)` | `CHECK IN (low, normal, high, urgent)` | Priority level |
| `start_time` | `TIMESTAMPTZ` | — | Scheduled start |
| `end_time` | `TIMESTAMPTZ` | — | Scheduled end |
| `all_day` | `BOOLEAN` | `DEFAULT FALSE` | All-day event flag |
| `location` | `TEXT` | — | Job site address |
| `eircode` | `VARCHAR(10)` | — | Job site postal code |
| `estimated_duration` | `INTEGER` | — | Estimated minutes |
| `actual_duration` | `INTEGER` | — | Actual minutes |
| `notes` | `TEXT` | — | Internal notes |
| `color` | `VARCHAR(20)` | — | Calendar display colour |
| `is_recurring` | `BOOLEAN` | `DEFAULT FALSE` | Recurring event flag |
| `recurrence_rule` | `VARCHAR(500)` | — | iCal-style recurrence rule |
| `parent_job_id` | `INTEGER` | `FK → jobs(id)` | Parent job (for recurring instances) |
| `created_at` | `TIMESTAMPTZ` | auto | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | auto-trigger | Last modification |

**Indexes:** `owner_id`, `customer_id`, `assigned_employee_id`, `status`, `start_time`, composite `(start_time, end_time)` for calendar range queries.

---

#### `job_history` — Audit Trail

Every change to a job is recorded here for accountability. Who changed what, when, and what the old value was.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `job_id` | `INTEGER` | `NOT NULL FK → jobs(id)` | The job that changed |
| `changed_by_id` | `INTEGER` | `NOT NULL FK → users(id)` | Who made the change |
| `change_type` | `VARCHAR(50)` | — | Type of change (e.g. update, status_change) |
| `field_changed` | `VARCHAR(100)` | — | Which field was modified |
| `old_value` | `TEXT` | — | Previous value |
| `new_value` | `TEXT` | — | New value |
| `created_at` | `TIMESTAMPTZ` | auto | When the change occurred |

---

#### `refresh_tokens` — Session Management

Stores hashed refresh tokens. The raw token is never saved — only a SHA-256 hash is kept.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `user_id` | `INTEGER` | `NOT NULL FK → users(id)` | Token owner |
| `owner_id` | `INTEGER` | `NOT NULL` | Tenant context |
| `token_hash` | `VARCHAR(64)` | `UNIQUE NOT NULL` | SHA-256 hash of the refresh token |
| `device_info` | `VARCHAR(255)` | — | Browser/device identifier |
| `ip_address` | `VARCHAR(45)` | — | IP at time of issue |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Token expiry (7 days) |
| `is_revoked` | `BOOLEAN` | `DEFAULT FALSE` | Set `TRUE` on logout |
| `created_at` | `TIMESTAMPTZ` | auto | When issued |

---

#### `token_blacklist` — Revoked Access Tokens

When a user logs out, their access token's `jti` is stored here (and in Redis) so it's rejected immediately — even before its natural 30-minute expiry.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing ID |
| `jti` | `VARCHAR(36)` | `UNIQUE NOT NULL` | The JWT ID of the revoked token |
| `user_id` | `INTEGER` | `NOT NULL FK → users(id)` | Whose token |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Can be pruned after this time |
| `created_at` | `TIMESTAMPTZ` | auto | When blacklisted |

### Database Triggers & Functions

| Object | Purpose |
|--------|---------|
| `update_updated_at_column()` | Trigger function that sets `updated_at = CURRENT_TIMESTAMP` on every `UPDATE` |
| Triggers on 6 tables | `companies`, `users`, `employees`, `customers`, `customer_notes`, `jobs` — all auto-update `updated_at` |
| `cleanup_expired_auth_tokens()` | Maintenance function that prunes expired rows from `refresh_tokens` and `token_blacklist` |

### Seed Data

The database is pre-loaded with demo data for immediate testing:

| Record | Details |
|--------|---------|
| Company | Demo Services Ltd., 456 Business Park Dublin, D04 AB12 |
| Owner | `owner@demo.com` / `password123` |
| Employee | `employee@demo.com` / `password123` (Operations, Field Technician, €35.50/hr) |
| Customer | John Smith, Smith & Co., 123 Main Street Dublin, D02 XY45 |
| Job #1 | "Kitchen Renovation Consultation" — scheduled 2 days ahead, 120 min |
| Job #2 | "Follow-up Call" — pending, high priority, 30 min |

---

## Service Reference

### NGINX API Gateway (Port 80)

The **only publicly exposed port**. All other services communicate internally on the Docker network.

| Feature | Detail |
|---------|--------|
| Rate limiting | 5 req/s on auth endpoints, 30 req/s general API |
| Security headers | X-Frame-Options, X-Content-Type-Options, HSTS, Referrer-Policy, Permissions-Policy |
| Compression | Gzip level 6 on text, JSON, JS, CSS, SVG |
| Internal blocking | `/api/v1/internal/*` returns 403 — DB services are never reachable externally |
| Static caching | `/static/*` cached 7 days with `immutable` directive |
| Logging | JSON-structured access logs |

**Routing Table:**

| Path | Upstream Service | Rate Limit |
|------|-----------------|------------|
| `/api/v1/auth/*` | auth-service:8005 | 5 req/s |
| `/api/v1/users/*`, `/api/v1/employees/*`, `/api/v1/company` | user-bl-service:8004 | 30 req/s |
| `/api/v1/jobs/*` | job-bl-service:8006 | 30 req/s |
| `/api/v1/customers/*`, `/api/v1/notes/*` | customer-bl-service:8007 | 30 req/s |
| `/static/*` | frontend:8000 | cached |
| `/*` (catch-all) | frontend:8000 | 30 req/s |

---

### Auth Service (Port 8005)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/auth/login` | POST | Exchange email + password for access token + refresh token |
| `/api/v1/auth/refresh` | POST | Get a new access token using a refresh token |
| `/api/v1/auth/verify` | POST | Service-to-service: validate a JWT (called by every BL service) |
| `/api/v1/auth/logout` | POST | Revoke one session (blacklist access token, revoke refresh token) |
| `/api/v1/auth/revoke-all` | POST | Revoke all sessions for a user |
| `/api/v1/auth/me` | GET | Return current user context from token |
| `/api/v1/health` | GET | Health check |

---

### User BL Service (Port 8004)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/users/` | GET | List users (tenant-scoped) |
| `/api/v1/users/` | POST | Create user (owner/admin only) |
| `/api/v1/users/{id}` | GET | Get user by ID |
| `/api/v1/users/{id}` | PUT | Update user |
| `/api/v1/users/{id}` | DELETE | Deactivate user (owner/admin only) |
| `/api/v1/users/invite` | POST | Invite employee (creates user + employee in one step) |
| `/api/v1/employees/` | GET | List employees in tenant |
| `/api/v1/employees/` | POST | Create employee details |
| `/api/v1/employees/{id}` | GET | Get employee by ID |
| `/api/v1/employees/{id}` | PUT | Update employee |
| `/api/v1/company` | GET | Get current user's company details |
| `/api/v1/company` | PUT | Update company (owner/admin only) |

---

### Job BL Service (Port 8006)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/jobs/` | GET | List jobs (filterable by status, employee, customer) |
| `/api/v1/jobs/` | POST | Create job (validates customer belongs to tenant) |
| `/api/v1/jobs/calendar` | GET | Calendar view — jobs grouped by day in a date range |
| `/api/v1/jobs/queue` | GET | Unscheduled job queue |
| `/api/v1/jobs/{id}` | GET | Get job enriched with customer and employee names |
| `/api/v1/jobs/{id}` | PUT | Update job |
| `/api/v1/jobs/{id}` | DELETE | Delete job (owner/admin only) |
| `/api/v1/jobs/{id}/assign` | POST | Assign job to employee (with conflict check) |
| `/api/v1/jobs/{id}/schedule` | POST | Schedule job to time slot (with conflict check) |
| `/api/v1/jobs/{id}/status` | PUT | Update job status |
| `/api/v1/jobs/{id}/check-conflicts` | POST | Preview scheduling conflicts without committing |

---

### Customer BL Service (Port 8007)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/customers/` | GET | List/search customers (tenant-scoped) |
| `/api/v1/customers/search` | GET | Dedicated search (autocomplete) |
| `/api/v1/customers/` | POST | Create customer |
| `/api/v1/customers/{id}` | GET | Get customer (enriched with jobs + notes) |
| `/api/v1/customers/{id}` | PUT | Update customer |
| `/api/v1/customers/{id}` | DELETE | Soft-delete (owner/admin only) |
| `/api/v1/notes/{customer_id}` | GET | List customer notes |
| `/api/v1/notes/{customer_id}` | POST | Add customer note |
| `/api/v1/notes/{id}` | PUT | Update a note |
| `/api/v1/notes/{id}` | DELETE | Delete a note (owner/admin only) |

---

### DB Access Services (Internal Only)

These three services handle all direct database operations. They have **no authentication** and are **blocked by NGINX** from external access. Only BL services can reach them via the Docker network.

| Service | Port | Manages | Key Operations |
|---------|------|---------|---------------|
| **User DB Access** | 8001 | `users`, `employees`, `companies` | User CRUD, employee profiles, password verification, company metadata |
| **Customer DB Access** | 8002 | `customers`, `customer_notes` | Customer CRUD, search by name/email/phone, notes management |
| **Job DB Access** | 8003 | `jobs`, `job_history` | Job CRUD, calendar views, queue (unscheduled), status tracking, audit history |

---

## Redis Caching Strategy

Redis 7 provides sub-millisecond caching across the platform. Each service uses a separate logical database to avoid key collisions.

| Redis DB | Service | What's Cached | Key Prefixes |
|----------|---------|--------------|-------------|
| DB 0 | Auth Service | Blacklisted token JTIs (instant logout) | `bl:<jti>` |
| DB 1 | User BL | User and employee query results | `user:bl:user:*`, `user:bl:users:*`, `user:bl:employees:*` |
| DB 2 | Job BL | Jobs, calendar views, job queue | `job:bl:job:*`, `job:bl:jobs:*`, `job:bl:calendar:*`, `job:bl:queue:*` |
| DB 3 | Customer BL | Customers and notes | `cust:bl:customer:*`, `cust:bl:customers:*`, `cust:bl:notes:*` |

### Cache Behaviour

| Operation | What Happens |
|-----------|-------------|
| **Read (GET)** | Check Redis first → on miss, fetch from DB service, store in Redis with TTL |
| **Write (POST/PUT/DELETE)** | Delete the specific cache key + pattern-wipe related list caches |
| **TTL (short)** | 30 seconds — paginated lists, calendar views |
| **TTL (medium)** | 120 seconds — single-resource lookups |
| **TTL (long)** | 300 seconds — rarely-changing reference data |
| **Redis failure** | Graceful degradation — errors are logged but never block the request |

### Configuration

| Setting | Value |
|---------|-------|
| Max memory | 128 MB |
| Eviction policy | `allkeys-lru` (least recently used) |
| Persistence | AOF (append-only file) on Docker volume |
| Health check | `redis-cli ping` every 3 seconds |

---

## Frontend & UI

### Technology Stack

| Technology | Purpose |
|-----------|---------|
| **Jinja2** | Server-side HTML rendering with template inheritance (`base.html` → `pages/` → `partials/`) |
| **HTMX 1.9.10** | HTML-driven AJAX — partial page updates without writing JavaScript (e.g. calendar month navigation) |
| **Alpine.js 3.x** | Lightweight reactivity for modals, dropdowns, and form state |
| **Tailwind CSS (CDN)** | Utility-first CSS framework — no build step required |

### Client-Side Authentication

Authentication is handled entirely in the browser — no server-side sessions:

1. User submits credentials on `/login` → `POST /api/v1/auth/login`
2. Tokens are stored in `localStorage` (access token, refresh token, user role, owner ID)
3. Every `fetch()` call uses the `authFetch()` wrapper which injects `Authorization: Bearer <token>` automatically
4. HTMX requests also receive the Bearer header via an `htmx:configRequest` event listener
5. On 401, `authFetch()` silently refreshes the token and retries the request
6. Logout clears `localStorage` and redirects to `/login`

### Pages

| Route | Description |
|-------|-------------|
| `/login` | Sign-in page (standalone, no navbar) |
| `/calendar` | Main page — month-view calendar with job cards |
| `/employees` | Employee list with details |
| `/customers` | Customer list with search, detail panels, and modals |

### HTMX Partials

| Route | What It Renders |
|-------|----------------|
| `/calendar/grid` | Calendar grid (month navigation) |
| `/calendar/day/{date}` | Day detail panel |
| `/calendar/job-queue` | Unscheduled job sidebar |
| `/calendar/job-modal` | Job create/edit modal |
| `/customers/create-modal` | New customer modal |
| `/customers/edit-modal/{id}` | Edit customer modal |
| `/customers/detail/{id}` | Customer detail side-panel |
| `/customers/delete-confirm/{id}` | Delete confirmation dialog |

---

## Getting Started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose
- Python 3.11+ (only for local development)

### Quick Start

```bash
# 1. Clone and navigate
git clone <repository-url>
cd yr4-projectdevelopmentrepo

# 2. Copy environment template
cp .env.example .env

# 3. Build and start all services
docker-compose up -d --build

# 4. Open the application
#    → http://localhost
```

### Demo Credentials

| Role | Email | Password |
|------|-------|----------|
| Owner | `owner@demo.com` | `password123` |
| Employee | `employee@demo.com` | `password123` |

### Useful Commands

```bash
# View logs for a specific service
docker-compose logs -f auth-service

# Restart a single service after code changes
docker-compose up -d --build job-bl-service

# Stop everything
docker-compose down

# Stop and remove all data volumes
docker-compose down -v
```

### Local Development

For running a service outside Docker with hot-reload:

```bash
# 1. Start only the database and Redis
docker-compose up -d db redis

# 2. Create a virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS/Linux

# 3. Install dependencies
pip install -r services/auth-service/requirements.txt

# 4. Run with hot-reload
cd services/auth-service
uvicorn app.main:app --port 8005 --reload
```

---

## Running Tests

The platform includes **260 automated tests** across 8 services. Tests are per-service following microservices best practices.

```bash
# Run all tests via Docker
docker-compose exec -T auth-service pytest app/tests/ -v
docker-compose exec -T user-db-access-service pytest tests/ -v
docker-compose exec -T customer-db-access-service pytest tests/ -v
docker-compose exec -T job-db-access-service pytest tests/ -v
docker-compose exec -T user-bl-service pytest app/tests/ -v
docker-compose exec -T job-bl-service pytest app/tests/ -v
docker-compose exec -T customer-bl-service pytest app/tests/ -v
docker-compose exec -T frontend pytest app/tests/ -v
```

### Test Breakdown

| Service | Tests | What's Tested |
|---------|:-----:|---------------|
| Auth Service | 40 | Login, JWT creation, token refresh, blacklisting, session revocation |
| User DB Access | 33 | User CRUD, employee profiles, password hashing, pagination, deactivation |
| Job DB Access | 31 | Job CRUD, calendar views, queue ordering, status history, date range queries |
| Customer DB Access | 30 | Customer CRUD, search, notes, soft-delete, reactivation |
| Job BL | 22 | Tenant isolation, scheduling conflicts, data enrichment, role enforcement |
| Frontend | 78 | Page rendering, HTMX partials, auth flow, UI elements, API proxy |
| User BL | 14 | Tenant scoping, role-based access, employee invitations |
| Customer BL | 12 | Tenant isolation, field translation, notes enrichment |
| **Total** | **260** | |

### Testing Methodology

| Layer | Approach | Why |
|-------|----------|-----|
| **DB Access** | In-memory SQLite database | Fast (no Docker needed), tests real CRUD logic |
| **Business Logic** | Mock downstream services | Tests rules and permissions in isolation |
| **Frontend** | Test client rendering | Verifies pages, partials, and UI elements render correctly |

---

## Project Structure

```
yr4-projectdevelopmentrepo/
├── docker-compose.yml              # Orchestrates all 11 services
├── .env.example                    # Environment variable template
├── README.md                       # This file
├── AGENTS.md                       # AI coding agent guidelines
├── scripts/
│   └── init-db.sql                 # DB schema, triggers, seed data
│
└── services/
    ├── shared/common/              # Shared library (imported by all services)
    │   ├── config.py               # Pydantic Settings — URLs, secrets, TTLs
    │   ├── database.py             # Async SQLAlchemy engine + session factory
    │   ├── redis.py                # Async Redis client + cache helpers
    │   ├── schemas.py              # Common response schemas
    │   └── exceptions.py           # Base exception hierarchy
    │
    ├── nginx/                      # API Gateway — routes, rate limits, security
    ├── auth-service/               # JWT auth — login, refresh, verify, blacklist
    ├── user-bl-service/            # Users + employees — permissions, invitations
    ├── job-bl-service/             # Jobs — scheduling, conflicts, calendar
    ├── customer-bl-service/        # Customers — CRUD, notes, enrichment
    ├── user-db-access-service/     # User/employee database operations
    ├── customer-db-access-service/ # Customer/notes database operations
    ├── job-db-access-service/      # Job/history database operations
    └── frontend/                   # Jinja2 + HTMX + Alpine.js web UI
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `POSTGRES_USER` | `crm_user` | PostgreSQL username |
| `POSTGRES_PASSWORD` | `crm_password` | PostgreSQL password |
| `POSTGRES_DB` | `crm_calendar` | Database name |
| `SECRET_KEY` | `your-secret-key-...` | JWT signing key (**change in production**) |
| `DEBUG` | `false` | Debug mode |
| `DATABASE_URL` | auto | PostgreSQL connection string |
| `REDIS_URL` | `redis://redis:6379/<db>` | Redis connection (DB 0-3 per service) |
| `USER_SERVICE_URL` | `http://user-db-access-service:8001` | User DB service |
| `CUSTOMER_SERVICE_URL` | `http://customer-db-access-service:8002` | Customer DB service |
| `JOB_SERVICE_URL` | `http://job-db-access-service:8003` | Job DB service |
| `AUTH_SERVICE_URL` | `http://auth-service:8005` | Auth service |
| `USER_BL_SERVICE_URL` | `http://user-bl-service:8004` | User BL service |
| `JOB_BL_SERVICE_URL` | `http://job-bl-service:8006` | Job BL service |
| `CUSTOMER_BL_SERVICE_URL` | `http://customer-bl-service:8007` | Customer BL service |
| `CACHE_TTL_SHORT` | `30` | Cache TTL for lists (seconds) |
| `CACHE_TTL_MEDIUM` | `120` | Cache TTL for single resources |
| `CACHE_TTL_LONG` | `300` | Cache TTL for reference data |

---

## Technologies Used

| Category | Technology | Purpose |
|----------|-----------|---------|
| **Frontend** | HTMX 1.9.10 | Partial page updates without JavaScript |
| | Alpine.js 3.x | Lightweight reactivity (modals, forms) |
| | Tailwind CSS (CDN) | Utility-first styling |
| | Jinja2 | Server-side templating |
| **Backend** | FastAPI | Async Python web framework |
| | SQLAlchemy 2.0 | Async ORM (asyncpg driver) |
| | Pydantic 2.x | Data validation and serialisation |
| | python-jose | JWT creation and verification (HS256) |
| | passlib + bcrypt | Password hashing |
| | httpx | Async HTTP client (inter-service) |
| **Infrastructure** | Docker Compose 3.8 | Multi-container orchestration |
| | NGINX 1.25 | Reverse proxy, rate limiting, security |
| | PostgreSQL 15 | Relational database (9 tables, triggers) |
| | Redis 7 | Caching + token blacklist (128 MB, LRU) |
| | pytest | Testing framework (260 tests) |

---

## Port Reference

| Port | Service | Access |
|------|---------|--------|
| **80** | NGINX Gateway | **Public** — the only exposed port |
| 5432 | PostgreSQL | Host (dev only) |
| 6379 | Redis | Docker network only |
| 8000 | Frontend | Docker network only |
| 8001 | User DB Access | Docker network only |
| 8002 | Customer DB Access | Docker network only |
| 8003 | Job DB Access | Docker network only |
| 8004 | User BL Service | Docker network only |
| 8005 | Auth Service | Docker network only |
| 8006 | Job BL Service | Docker network only |
| 8007 | Customer BL Service | Docker network only |

---

## License

MIT License
