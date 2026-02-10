# Workflow Platform — Microservices Application

A **multi-tenant workflow and calendar management platform** built with a layered microservices architecture.  
The system features **11 Docker services** (NGINX gateway, 3 DB-access services, 3 business-logic services, an auth service, a frontend, PostgreSQL, and Redis), **243 automated tests**, and industry-standard security through an NGINX reverse-proxy gateway.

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

Server-side rendered UI with HTMX for partial page updates and a client-side JWT authentication flow.

| Component | Technology |
|-----------|-----------|
| Templating | Jinja2 with template inheritance (`base.html` → `pages/` → `partials/`) |
| Interactivity | HTMX (`hx-get`, `hx-post`, `hx-swap`) for zero-JS AJAX |
| Reactivity | Alpine.js for modals, dropdowns, form state |
| Styling | Tailwind CSS via CDN |
| API proxy | All `/api/*` requests forwarded to BL services (single-origin reverse-proxy) |
| Authentication | Client-side JWT — `localStorage` tokens, `authFetch()` wrapper, HTMX header injection |

**Client-Side Auth Flow:**

Authentication is handled entirely in the browser — no server-side sessions.

1. User submits credentials on `/login` → `POST /api/auth/login`
2. On success the response contains `access_token` + `refresh_token` which are stored in `localStorage` (along with `user_id`, `owner_id`, `user_role`)
3. Every `fetch()` call uses the `authFetch()` wrapper in `base.html` which injects the `Authorization: Bearer` header automatically
4. Every HTMX request also receives the Bearer header via an `htmx:configRequest` listener
5. On a 401 response, `authFetch()` silently attempts a token refresh (`POST /api/auth/refresh`); if that also fails, the user is redirected to `/login`
6. Logout clears `localStorage` and redirects to `/login`

**Page Routes:**

| Route | Description |
|-------|-------------|
| `/` | Redirect → `/calendar` |
| `/login` | Standalone sign-in page (no navbar) — accepts `?next=` param |
| `/logout` | Clears session (client-side) → redirect to `/login` |
| `/calendar` | Calendar month-view (main page) |
| `/calendar/grid` | HTMX partial — calendar grid (optional `?year=&month=` — defaults to current month) |
| `/calendar/day/{date}` | HTMX partial — day detail panel |
| `/calendar/job-queue` | HTMX partial — unscheduled job sidebar |
| `/calendar/job-modal` | HTMX partial — job create/edit modal (`?date=` and `?job_id=`) |
| `/employees` | Employee list page |
| `/customers` | Customer list page |
| `/customers/create-modal` | HTMX partial — create customer modal |
| `/customers/{id}/edit-modal` | HTMX partial — edit customer modal |
| `/customers/{id}/detail` | HTMX partial — customer detail side-panel |
| `/customers/{id}/delete-confirm` | HTMX partial — delete confirmation dialog |

**API Proxy Routes** (mounted at `/api`):

| Frontend Path | Target Service | Methods |
|---------------|----------------|---------|
| `/api/auth/{path}` | auth-service:8005 | POST |
| `/api/users/{path}` | user-bl-service:8004 | GET, POST, PUT, DELETE |
| `/api/employees/{path}` | user-bl-service:8004 | GET, POST, PUT, DELETE |
| `/api/customers/{path}` | customer-bl-service:8007 | GET, POST, PUT, DELETE |
| `/api/notes/{path}` | customer-bl-service:8007 | GET, POST, PUT, DELETE |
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

## Data Storage & Database Access Layer

### What's Stored in the Database

The platform stores all core business data in a single PostgreSQL database with **8 interconnected tables**:

**People & Accounts**
- **User accounts** — Login credentials, names, roles (owner/admin/employee), and which business they belong to
- **Employee profiles** — Extended details like job title, department, phone number, and hire date for staff members

**Customers & Communication**
- **Customer records** — Contact details (name, email, phone, address), company name, and location
- **Customer notes** — Record of interactions, follow-ups, call logs, and important information about each customer

**Work & Scheduling**
- **Jobs** — Individual work items or appointments with scheduling details, status, priority, assigned employee, and estimated/actual duration
- **Job history** — Complete audit trail showing every change made to a job (who changed what and when)

**Security & Sessions**
- **Refresh tokens** — Secure session management for logged-in users (allows staying logged in across browser restarts)
- **Token blacklist** — Revoked access tokens to immediately block logged-out or compromised sessions

### Database Access Services — What Each One Does

The three DB-access services act as **data gatekeepers** — they're the only services allowed to read or write to the database. They provide simple, focused operations without any business rules or security checks (those happen in the Business Logic layer above them).

**User DB Access Service (Port 8001)**

*Manages:* Users and employees

*Responsibilities:*
- Create, read, update, and deactivate user accounts
- Store and retrieve employee profiles (job title, department, contact info)
- Link employees to their business owner
- Handle password checks during login (compares provided password with stored hash)

*Why it's separate:* User data is central to the entire system — jobs, customers, and notes all link back to users. Keeping user operations in one service prevents data conflicts and makes it easier to add features like password resets or account management later.

**Customer DB Access Service (Port 8002)**

*Manages:* Customers and customer notes

*Responsibilities:*
- Create, read, update, and deactivate customer records
- Search customers by name, email, phone, or company
- Store notes attached to customers (call logs, preferences, follow-ups)
- Update and delete notes

*Why it's separate:* Customer data is high-volume and changes frequently (addresses update, contact details change, notes get added daily). Isolating customer operations means this service can be scaled independently if the business grows and has thousands of customers.

**Job DB Access Service (Port 8003)**

*Manages:* Jobs and job history

*Responsibilities:*
- Create, read, update, and delete jobs (appointments, work orders, tasks)
- Filter jobs by date, status, assigned employee, or customer
- Retrieve the job queue (unscheduled jobs waiting to be booked)
- Build calendar views showing all jobs in a date range
- Record change history every time a job is modified (audit trail)

*Why it's separate:* Jobs are the heart of the workflow platform — they drive the calendar, scheduling, and daily operations. Separating job data access allows complex queries (calendar views, conflict detection, history tracking) to be optimized without affecting other services. If scheduling becomes slow, only this service needs performance tuning.

### How They Work Together

When you view a job in the application:
1. The **Job BL Service** receives your request and fetches the job from **Job DB Access**
2. It sees the job has a `customer_id` and an `assigned_employee_id`
3. It makes additional calls to **Customer DB Access** to get the customer's name
4. It calls **User DB Access** to get the employee's name
5. It combines everything and sends back a "rich" job object with all the related information filled in

This separation means:
- Each service has a clear, single responsibility
- Database changes only affect one service at a time
- Services can be scaled independently based on load
- Testing is simpler because each piece is isolated

---

## Database Schema

PostgreSQL 15-alpine with **8 tables**, automatic triggers, and demo seed data.  
All objects are created by [`scripts/init-db.sql`](scripts/init-db.sql) on first launch.

```
  users ─────────────┬──────────── employees
    │                │
    │ (owner_id FK)  │ (owner_id / user_id FKs)
    │                │
    ├── customers    │
    │     └── customer_notes
    │
    ├── jobs ────────┘ (assigned_employee_id FK)
    │     └── job_history
    │
    ├── refresh_tokens
    └── token_blacklist
```

### User Service Tables

#### `users`

Business owners and their employees. The `owner_id` self-reference implements multi-tenancy — every employee row points back to its owner.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `email` | `VARCHAR(255)` | `UNIQUE NOT NULL` | Login email — used as the unique identifier for authentication |
| `hashed_password` | `VARCHAR(255)` | `NOT NULL` | Bcrypt hash of the user's password |
| `full_name` | `VARCHAR(255)` | `NOT NULL` | Display name |
| `role` | `VARCHAR(50)` | `NOT NULL DEFAULT 'employee'`, `CHECK (role IN ('owner','admin','employee'))` | Access level — determines what the user can do across the platform |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Soft-delete flag — inactive users cannot log in |
| `owner_id` | `INTEGER` | `FK → users(id) ON DELETE SET NULL` | Tenant link — `NULL` for owners, points to the owner for employees/admins |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Last modification (auto-updated by trigger) |

**Indexes:** `idx_users_email` (email), `idx_users_owner_id` (owner_id)

#### `employees`

Extended profile for users who are employees under a business owner. Linked 1:1 with a `users` row.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `user_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The user account this employee profile belongs to |
| `owner_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The business owner this employee works for |
| `department` | `VARCHAR(100)` | — | Department name (e.g. "Operations") |
| `position` | `VARCHAR(100)` | — | Job title (e.g. "Technician") |
| `phone` | `VARCHAR(50)` | — | Contact phone number |
| `hire_date` | `DATE` | — | Date the employee was hired |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Whether the employee is currently active |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Last modification (auto-updated by trigger) |

**Unique constraint:** `(user_id, owner_id)` — an employee can only appear once per tenant  
**Indexes:** `idx_employees_owner_id` (owner_id)

---

### Customer Service Tables

#### `customers`

Customers belonging to a business owner. Tenant-isolated via `owner_id`.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `owner_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The business owner who owns this customer record |
| `name` | `VARCHAR(255)` | `NOT NULL` | Customer's full name |
| `email` | `VARCHAR(255)` | — | Contact email |
| `phone` | `VARCHAR(50)` | — | Contact phone number |
| `address` | `TEXT` | — | Full street address |
| `eircode` | `VARCHAR(10)` | — | Irish postal code (Eircode) |
| `company_name` | `VARCHAR(255)` | — | Company or trading name |
| `is_active` | `BOOLEAN` | `DEFAULT TRUE` | Soft-delete flag |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Last modification (auto-updated by trigger) |

**Indexes:** `idx_customers_owner_id` (owner_id), `idx_customers_email` (email)

#### `customer_notes`

Free-text notes attached to a customer, useful for CRM context (call logs, follow-ups, etc.).

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `customer_id` | `INTEGER` | `NOT NULL`, `FK → customers(id) ON DELETE CASCADE` | The customer this note belongs to |
| `created_by_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The user who wrote the note |
| `content` | `TEXT` | `NOT NULL` | Note body |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | When the note was created |
| `updated_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Last modification (auto-updated by trigger) |

**Indexes:** `idx_customer_notes_customer_id` (customer_id)

---

### Job Service Tables

#### `jobs`

Calendar events / appointments / work orders. The core scheduling entity.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `title` | `VARCHAR(255)` | `NOT NULL` | Short job title |
| `description` | `TEXT` | — | Detailed description of the work |
| `customer_id` | `INTEGER` | `FK → customers(id) ON DELETE SET NULL` | Customer the job is for (nullable for internal tasks) |
| `owner_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | Business owner — tenant isolation |
| `assigned_employee_id` | `INTEGER` | `FK → employees(id) ON DELETE SET NULL` | Employee assigned to carry out the job |
| `created_by_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | User who created the job |
| `status` | `VARCHAR(50)` | `NOT NULL DEFAULT 'pending'`, `CHECK (… IN ('pending','scheduled','in_progress','completed','cancelled'))` | Current lifecycle state |
| `priority` | `VARCHAR(50)` | `NOT NULL DEFAULT 'normal'`, `CHECK (… IN ('low','normal','high','urgent'))` | Priority level |
| `start_time` | `TIMESTAMPTZ` | — | Scheduled start (null = unscheduled → appears in queue) |
| `end_time` | `TIMESTAMPTZ` | — | Scheduled end |
| `all_day` | `BOOLEAN` | `DEFAULT FALSE` | Whether this is an all-day event |
| `location` | `TEXT` | — | Job site address |
| `eircode` | `VARCHAR(10)` | — | Irish postal code for the job location |
| `estimated_duration` | `INTEGER` | — | Estimated time in minutes |
| `actual_duration` | `INTEGER` | — | Actual time taken in minutes (filled after completion) |
| `notes` | `TEXT` | — | Internal notes about the job |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Record creation time |
| `updated_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Last modification (auto-updated by trigger) |

**Indexes:** `idx_jobs_owner_id`, `idx_jobs_customer_id`, `idx_jobs_assigned_employee_id`, `idx_jobs_status`, `idx_jobs_start_time`, `idx_jobs_date_range` (composite: `start_time, end_time`)

#### `job_history`

Audit trail — every field change on a job is recorded here for accountability.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `job_id` | `INTEGER` | `NOT NULL`, `FK → jobs(id) ON DELETE CASCADE` | The job that was changed |
| `changed_by_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The user who made the change |
| `field_name` | `VARCHAR(100)` | `NOT NULL` | Which column was modified (e.g. `"status"`, `"assigned_employee_id"`) |
| `old_value` | `TEXT` | — | Previous value (as text) |
| `new_value` | `TEXT` | — | New value (as text) |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | When the change occurred |

**Indexes:** `idx_job_history_job_id` (job_id)

---

### Auth Service Tables

#### `refresh_tokens`

Stores hashed refresh tokens for the JWT refresh flow. Each row represents one active session.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `user_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The user this token belongs to |
| `owner_id` | `INTEGER` | `NOT NULL` | Tenant context (denormalised for fast queries) |
| `token_hash` | `VARCHAR(64)` | `NOT NULL UNIQUE` | SHA-256 hash of the refresh token (raw token is never stored) |
| `device_info` | `VARCHAR(255)` | — | User-Agent or device identifier |
| `ip_address` | `VARCHAR(45)` | — | IP address at time of issue (supports IPv6) |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | When this refresh token expires |
| `is_revoked` | `BOOLEAN` | `DEFAULT FALSE` | Set to `TRUE` on logout / revoke |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | When the token was issued |

**Indexes:** `idx_refresh_tokens_user_id`, `idx_refresh_tokens_token_hash`, `idx_refresh_tokens_expires_at`

#### `token_blacklist`

Stores JTIs (JWT IDs) of access tokens that have been explicitly revoked before their natural expiry. Redis is the primary lookup; this table is the durable fallback.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `SERIAL` | **PK** | Auto-incrementing primary key |
| `jti` | `VARCHAR(36)` | `NOT NULL UNIQUE` | The JWT ID claim from the revoked access token |
| `user_id` | `INTEGER` | `NOT NULL`, `FK → users(id) ON DELETE CASCADE` | The user whose token was revoked |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Original token expiry — rows can be pruned after this time |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | When the token was blacklisted |

**Indexes:** `idx_token_blacklist_jti`, `idx_token_blacklist_expires_at`

---

### Database Objects & Triggers

| Object | Type | Description |
|--------|------|-------------|
| `uuid-ossp` | Extension | Enables `uuid_generate_v4()` for UUID generation |
| `update_updated_at_column()` | Function | Sets `updated_at = CURRENT_TIMESTAMP` on row update |
| Trigger on `users` | Trigger | Auto-updates `updated_at` before every `UPDATE` |
| Trigger on `employees` | Trigger | Auto-updates `updated_at` before every `UPDATE` |
| Trigger on `customers` | Trigger | Auto-updates `updated_at` before every `UPDATE` |
| Trigger on `customer_notes` | Trigger | Auto-updates `updated_at` before every `UPDATE` |
| Trigger on `jobs` | Trigger | Auto-updates `updated_at` before every `UPDATE` |
| `cleanup_expired_auth_tokens()` | Function | Deletes expired rows from `refresh_tokens` and `token_blacklist` — designed to be called periodically |

### Seed Data

The init script inserts demo data for immediate testing:

| Record | Details |
|--------|---------|
| Owner user | `owner@demo.com` / `password123` — role `owner` |
| Employee user | `employee@demo.com` / `password123` — role `employee`, linked to owner |
| Employee profile | Department: "Operations", Position: "Technician" |
| Demo customer | John Smith, `john.smith@example.com`, Smith & Co., Dublin (D02 XY45) |
| Demo job #1 | "Kitchen Renovation Consultation" — scheduled 2 days ahead, 120 min |
| Demo job #2 | "Follow-up Call" — pending, high priority, 30 min |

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

The project contains **243 test functions** across **10 test files** using pytest.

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

###  Unit Test Breakdown

| Service | Test File | Tests |
|---------|-----------|:-----:|
| auth-service | `app/tests/test_auth.py` | 40 |
| user-db-access-service | `tests/test_user.py` | 33 |
| job-db-access-service | `tests/test_job.py` | 31 |
| customer-db-access-service | `tests/test_customer.py` | 30 |
| job-bl-service | `app/tests/test_jobs.py` | 22 |
| user-bl-service | `app/tests/test_users.py` | 14 |
| customer-bl-service | `app/tests/test_customers.py` | 12 |
| frontend | `app/tests/test_calendar.py` | 14 |
| frontend | `app/tests/test_customers.py` | 41 |
| frontend | `app/tests/test_api_proxy.py` | 6 |
| | **Total** | **243** |

---

### Unit Testing Methodology

All **243 tests** were reviewed against the actual source code to make sure every test checks something the application genuinely does — no tests for features that don't exist. Any tests that didn't match reality were removed or corrected.

#### How the Tests Are Organised

The tests follow the same layered architecture as the application itself. Each layer is tested differently depending on what it's responsible for.

**Database Services** — *"Does the data get stored and retrieved correctly?"*

These services (auth, user-db, job-db, customer-db) handle all direct database operations. Their tests use a lightweight **in-memory database** so they run in seconds without needing Docker or PostgreSQL.

What's tested:
- Creating, reading, updating, and deleting records
- Searching and filtering (e.g. searching customers by name or phone number)
- Pagination (fetching page 1-of-5 results)
- Soft-deleting records and bringing them back (reactivation)
- Date range queries for the calendar
- Priority ordering in the job queue (urgent jobs show first)
- Audit history — recording who changed what and when
- Input validation — rejecting invalid emails, unknown roles, etc.
- Duplicate detection — blocking two users from registering with the same email

**Business Logic Services** — *"Are the rules enforced correctly?"*

These services (user-bl, job-bl, customer-bl) sit between the frontend and the database, enforcing permissions and adding extra data. Their tests use **mock data** instead of calling real downstream services — this keeps tests fast and focused on the logic itself.

What's tested:
- **Tenant isolation** — users from Business A can't see Business B's data (returns 403 Forbidden)
- **Role-based access** — employees can't delete records, only owners/admins can
- **Data enrichment** — when you view a job, the system automatically looks up and attaches the customer's name and the assigned employee's name
- **Scheduling conflicts** — the system detects when two jobs overlap in time and warns before double-booking an employee
- **Automatic context injection** — the logged-in user's tenant ID is automatically attached to every request so users only ever see their own data

Each BL service is tested from two perspectives: an **owner** account (full permissions) and an **employee** account (limited permissions).

**Frontend Service** — *"Do the pages render correctly?"*

The frontend serves HTML pages, so its tests check that the right content appears on each page.

What's tested:
- Pages load successfully (HTTP 200)
- Required UI elements are present — search bars, tables, modals, buttons, pagination controls
- HTMX partials return valid HTML fragments (create/edit modals, detail panels, delete confirmations)
- JavaScript files are served and contain the expected functions
- Navigation works — the navbar has the right links, and the root URL redirects to the calendar

#### What's Not Tested In Unit Testing

| Area | Why |
|------|-----|
| Full user journeys across all services | That would need the entire Docker stack running — better suited for a CI/CD pipeline than unit tests |
| Real PostgreSQL | An in-memory database is used instead for speed; the queries are simple enough that the behaviour is identical |
| Redis caching | Caching improves performance but doesn't change what data is returned — validated manually |
| NGINX routing and rate limiting | Infrastructure config tested manually with browser/curl, not automated |
| Interactive browser behaviour | The tests check that the right HTML and JS is served, but don't simulate actual clicks or form submissions |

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
        │   ├── main.py                   # FastAPI entry point (lifespan, routers)
        │   ├── routes/
        │   │   ├── auth.py               # /login, /logout page routes
        │   │   ├── calendar.py           # /calendar page + HTMX partials
        │   │   ├── customers.py          # /customers page + HTMX partials
        │   │   ├── employees.py          # /employees page route
        │   │   └── api_proxy.py          # /api/* → BL services (reverse-proxy)
        │   ├── templates/
        │   │   ├── base.html             # Layout + authFetch() + HTMX token injection
        │   │   ├── pages/
        │   │   │   ├── login.html        # Standalone sign-in (no navbar)
        │   │   │   ├── calendar.html     # Calendar month-view
        │   │   │   ├── customers.html    # Customer list
        │   │   │   └── employees.html    # Employee list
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
| `USER_SERVICE_URL` | `http://user-db-access-service:8001` | User DB-access service URL (used by BL services) |
| `CUSTOMER_SERVICE_URL` | `http://customer-db-access-service:8002` | Customer DB-access service URL |
| `JOB_SERVICE_URL` | `http://job-db-access-service:8003` | Job DB-access service URL |
| `AUTH_SERVICE_URL` | `http://auth-service:8005` | Auth service URL (used by BL services and frontend) |
| `USER_BL_SERVICE_URL` | `http://user-bl-service:8004` | User BL service URL (used by frontend proxy) |
| `JOB_BL_SERVICE_URL` | `http://job-bl-service:8006` | Job BL service URL (used by frontend proxy) |
| `CUSTOMER_BL_SERVICE_URL` | `http://customer-bl-service:8007` | Customer BL service URL (used by frontend proxy) |
| `CACHE_TTL_SHORT` | `30` | Short cache TTL in seconds (lists, calendar) |
| `CACHE_TTL_MEDIUM` | `120` | Medium cache TTL in seconds (single resources) |
| `CACHE_TTL_LONG` | `300` | Long cache TTL in seconds (reference data) |

Service URLs are resolved automatically via Docker Compose DNS (service names). Defaults in `services/shared/common/config.py` are correct for the Docker Compose environment.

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
| PostgreSQL | 15-alpine | Relational database with triggers and audit trails |
| Redis | 7-alpine | In-memory cache — token blacklist, response caching (128 MB, LRU, AOF) |
| pytest | latest | Testing framework (243 unit tests) |

---

## License

MIT License
