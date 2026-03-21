# Workflow Platform — Presentation Slide Outline

> **Per-slide breakdown for the CRM Calendar MVP presentation — 25/03/2026**
> 24 slides covering: MVP features, architecture, security, CI/CD, testing, deployment, and key achievements.
> All numbers verified from deep codebase research (March 2026).

---

## Slide 1 — Title Slide

- **Workflow Platform** — CRM Calendar MVP
- Final Year Project 2025/2026 — 25 March 2026
- Multi-Tenant Workforce Scheduling for Service Businesses
- Presenters: Tadgh & Bence

---

## Slide 2 — Agenda

- MVP Functionality & User Experience
- Architecture & Tech Stack
- Security Architecture (Authentication, Multi-Tenancy, Defence in Depth)
- CI/CD Pipeline & Testing
- Key Achievements

---

## Slide 3 — The Problem

- Small service businesses (plumbers, electricians, cleaners) manage scheduling on paper/whiteboards
- Customer info is scattered across phones, notebooks, and memory
- No role-based access control as team grows from 1→5→20 people
- Enterprise tools (Salesforce, ServiceTitan) are too expensive and complex
- **Gap**: No affordable, purpose-built scheduling + CRM for small trades

---

## Slide 4 — The Solution: Workflow Platform

- Interactive drag-and-drop calendar with 3 views
- Full CRM with customer records and notes
- 6 role levels from Viewer to Superadmin
- Complete multi-tenant business isolation
- Google Maps integration with route planning
- Zero-build-step frontend — no npm, no webpack, no node_modules
- **13 containers** running as microservices

---

## Slide 5 — Interactive Calendar

- **3 views**: Month, Week, Day — switch seamlessly
- Jobs colour-coded by status (amber=pending, blue=scheduled, green=in-progress, slate=completed, red=cancelled)
- **Multi-day jobs** visually span across cells like Google Calendar
- **HTMX partial-page updates** — only the calendar grid refreshes, not the entire page
- **Drag-and-drop** from the unscheduled job queue sidebar directly onto the calendar
- View Transitions API for smooth navigation animations
- **How it helps users**: See their entire team's schedule at a glance, spot gaps, avoid double-bookings

---

## Slide 6 — Job Management & Smart Scheduling

- **5-stage job lifecycle**: Pending → Scheduled → In Progress → Completed → Cancelled
- **4 priority levels**: Low, Medium, High, Urgent — visually badged
- **Automatic conflict detection**: System warns before double-booking an employee
- **Conflict preview** endpoint — check conflicts before committing
- **Job history** tracking with immutable audit trail
- Field translation layer: public API uses `assigned_to`, DB uses `assigned_employee_id`
- **How it helps users**: Never miss a booking, no more shouting across the office about who's free

---

## Slide 7 — Google Maps Integration

- **Route Planning** with waypoint optimization — plan the most efficient order for a day's jobs
- **Traffic-aware routing** using `duration_in_traffic` — real-time travel time estimates
- **MarkerClusterer** — cleanly groups job pins when zoomed out
- **Dual marker support**: AdvancedMarkerElement (modern) + legacy Marker fallback
- **Address autocomplete** restricted to Ireland with Eircode geocoding (client + server)
- **Smart bounds fitting** — map auto-zooms to show all day's jobs
- Accessible via both the calendar view and standalone maps page
- **How it helps users**: Reduce fuel costs, get to more jobs per day, never get lost

---

## Slide 8 — Customer Management & CRM

- Full customer database: name, email, phone, address, Eircode, company
- **Searchable and filterable** customer list
- **Timestamped CRM notes** — call logs, follow-up reminders, service preferences
- Each customer linked to their jobs — instant service history
- **Name splitting**: API accepts `first_name` + `last_name`, DB stores as single `name` (translated in BL layer)
- Pagination with `PaginatedResponse[T]` generic schema
- **How it helps users**: When a customer calls, pull up everything in seconds — no more "let me check"

---

## Slide 9 — Employee Management & RBAC

- Owners invite team members and assign **1 of 6 roles**
- Employee profiles track: skills, hourly rate, phone, email
- **6-role numeric hierarchy**:
  - Superadmin (100) — platform-wide, can impersonate any tenant
  - Owner (80) — full tenant control
  - Admin (60) — functionally identical to owner within tenant
  - Manager (40) — limited deletion rights
  - Employee (20) — can update own jobs only
  - Viewer (10) — read-only access
- `require_role()` checks `>=` against hierarchy — clean, extensible
- **How it helps users**: New hires see only what they need, owners retain full control

---

## Slide 10 — Admin Portal & Platform Management

- **Superadmin-only dashboard** for platform-level administration
- **Organization CRUD** — create, view, suspend, unsuspend businesses
- Suspension includes **reason tracking** for compliance
- **Immutable audit logs** — every admin action logged with timestamps, actor ID, action type
- **Platform settings** — key-value JSON store for feature flags and configuration
- **User impersonation** for debugging (covered in detail on its own slide)
- 4 tabs: Organizations, Users, Audit Logs, Settings
- **How it helps**: Platform operators manage multiple businesses from a single pane

---

## Slide 11 — User Impersonation System

- Superadmin can impersonate any non-superadmin user for debugging
- **4-cookie lifecycle**: `impersonation_active`, `original_token`, `impersonating_user`, `impersonated_user`
- Creates a **15-minute shadow JWT** with `acting_as` and `impersonator_id` claims
- **Blocked for superadmin-to-superadmin** — prevents privilege escalation
- **Full audit trail** — every action during impersonation is traceable back to the real superadmin
- Frontend shows a top-banner warning "You are impersonating [user]" with one-click exit
- Two-phase logout: impersonation exit vs. full logout
- **Why it matters**: Debug production issues as the affected user without asking for their password

---

## Slide 12 — Technology Stack

| Layer | Tools |
|-------|-------|
| **Backend** | Python 3.11, FastAPI (async), SQLAlchemy 2.0, Pydantic 2.x |
| **Database** | PostgreSQL 15 (10+ tables, 5 migrations), Redis 7 (6 DBs) |
| **Frontend** | Jinja2, HTMX 1.9.10, Alpine.js 3.x, Tailwind CSS (CDN) |
| **Maps** | Google Maps JavaScript API, Places API, Directions API, Geocoding API |
| **Infrastructure** | Docker (13 containers), NGINX, Kubernetes (Kustomize) |
| **Testing** | pytest (1,045 tests), Ruff, Bandit, Gitleaks, Trivy, SonarCloud, Aikido |

- **~51,500 lines of code** across 200+ files
- **132 API endpoints** + 40 frontend routes
- Zero frontend build step — no npm, no webpack

---

## Slide 13 — Microservice Architecture

- **Strict 3-tier + 2 infrastructure layers**:
  1. **NGINX** (Port 80) — Gateway, security headers, rate limiting, internal endpoint blocking
  2. **Frontend** (Port 8000) — Jinja2 + HTMX rendering, API proxy routing
  3. **Business Logic** (Ports 8004–8008) — Auth, User BL, Job BL, Customer BL, Admin BL
  4. **DB-Access** (Ports 8001–8003) — Pure CRUD, no auth, no business rules
  5. **Data** — PostgreSQL 15 + Redis 7
- **Maps-Access Service** (Port 8009) — Isolated Google Maps API proxy
- **Rule**: Each layer ONLY talks to its immediate neighbour. BL never touches DB directly.
- Two request paths: Browser→Frontend Proxy→BL→DB-Access, or Direct API→NGINX→BL→DB-Access

---

## Slide 14 — Field Translation & Service Communication

- BL services translate between **public API names** and **DB column names**:
  - `assigned_to` ↔ `assigned_employee_id`
  - `address` ↔ `location`
  - `first_name + last_name` ↔ `name`
  - `company` ↔ `company_name`
- Translation happens in `service_client.py` via `_to_db_payload()` / `_from_db_response()`
- All inter-service HTTP via **httpx.AsyncClient** with 10s timeout
- Connection errors → 503 Service Unavailable (never silent swallowing)
- Service URLs from `common/config.py` Pydantic Settings — never hardcoded, overridable via env vars
- **Why it matters**: Clean API contracts for external consumers, while internal schema stays optimized

---

## Slide 15 — Redis Caching Strategy

- **6 Redis databases** — one per concern:
  - DB0: Auth token blacklist
  - DB1: User BL cache
  - DB2: Job BL cache
  - DB3: Customer BL cache
  - DB4–5: Reserved
- **3-tier TTL**: Short (60s) for lists, Medium (300s) for single entities, Long (3600s) for calendar views
- **Pattern-based invalidation**: On write, invalidate specific key + pattern (`job:bl:jobs:*`)
- **Redis is 100% optional** — all cache ops wrapped in try/catch, app works without Redis
- Auth blacklist falls back to PostgreSQL if Redis is down
- **Key format**: `{domain}:bl:{resource}:{id}` (e.g., `job:bl:calendar:2026-03`)

---

## Slide 16 — JWT Authentication Flow

- **Login** → auth-service validates credentials via user-db-access → issues JWT (HS256, 30-min) + refresh token (7-day, SHA-256 hashed)
- **Verification**: BL services POST the Bearer token to `auth-service /api/v1/auth/verify` — they never decode JWTs locally
- **Only auth-service holds the JWT secret** — compromising any BL service cannot forge tokens
- JWT payload: `sub`, `email`, `role`, `owner_id`, `company_id`, `jti`, `exp`, `token_type`
- **Token blacklisting**: Redis-first (by `jti`), PostgreSQL fallback
- **Coalesced refresh**: Frontend tracks in-flight refresh to prevent duplicate token refresh calls
- `authFetch()` helper in base.html auto-injects Bearer token on every authenticated request

---

## Slide 17 — Multi-Tenant Data Isolation

- Every tenant-scoped table has an `owner_id` column
- Owner's `owner_id` = their own `user_id` (self-referential FK)
- Employees inherit the owner's `owner_id` on creation
- **3-level enforcement**:
  1. JWT embeds `owner_id` at login
  2. BL service extracts and passes `owner_id` downstream
  3. DB-access includes `WHERE owner_id = ?` in every SQL query — no exceptions
- Superadmin has `owner_id = NULL` — platform-level, above all tenants
- SQLAlchemy parameterized queries prevent SQL injection bypassing the WHERE clause
- **Integration tests prove it**: `test_cross_tenant_isolation.py` — Tenant A truly cannot see Tenant B's data

---

## Slide 18 — Defence in Depth

- **NGINX Security Headers** (8+): X-Frame-Options, HSTS (365 days), CSP, Permissions-Policy, X-Content-Type-Options, X-XSS-Protection, Referrer-Policy, proxy headers
- **Rate Limiting**: 5 req/sec on auth (brute-force protection), 30 req/sec general, 100 connections/IP
- **Internal Endpoint Blocking**: `/api/v1/internal/*` returns 403 from outside Docker network
- **HttpOnly Cookies** (SameSite=lax) for impersonation tokens
- **Soft Delete**: `is_active = false` — preserves audit trail, prevents orphaned records
- **Token Sanitization**: Input validation and Pydantic schema enforcement on every request
- **bcrypt** password hashing — 12 rounds by default
- **Connection pooling**: 5 base + 10 overflow with `pre_ping` for stale connection detection

---

## Slide 19 — CI/CD Pipeline: 8 Stages

- **Philosophy**: FOSS tools = hard gates, commercial tools = informational dashboards
- **Stage 1 — Lint**: Ruff (format + imports) + mypy (type checking)
- **Stage 2 — Test**: 10 parallel test jobs (one per service), 80% min coverage, Bandit SAST, Gitleaks (full git history), Trivy filesystem scan
- **Stage 3 — Build + Scan**: 11 Docker images built + Trivy CVE scan on each
- **Stage 4 — Integration**: Full Docker Compose stack, 212 integration tests through NGINX gateway
- **Stage 5 — Quality**: SonarCloud analysis (informational, never blocks)
- **Stage 6 — Push**: Push verified images to container registry
- **Stage 7 — Release**: Aikido Security continuous monitoring (informational)
- **Stage 8 — Deploy**: Manual approval gate → GitOps (Kustomize) → Kubernetes
- **1,864 lines** of CI/CD configuration

---

## Slide 20 — Security Scanning (6 Tools)

| Tool | Type | Gate? | What It Catches |
|------|------|-------|----------------|
| **Ruff** | Linter | Hard | Code style, import ordering, unused imports |
| **Bandit** | SAST | Hard | SQL injection, hardcoded passwords, unsafe deserialization |
| **Gitleaks** | Secret Scanner | Hard | API keys, passwords, tokens in git history |
| **Trivy** | CVE Scanner | Hard | Known vulnerabilities in Python deps + Docker images |
| **SonarCloud** | Quality | Soft | Code smells, duplication, complexity metrics |
| **Aikido** | Monitoring | Soft | Continuous security posture tracking |

- FOSS tools enforce quality; commercial tools provide visibility
- If SonarCloud's API is down, the build still passes — open-source gates already verified everything

---

## Slide 21 — Testing: 1,045 Automated Tests

- **833 unit tests** across 11 services (27 test files):
  - Frontend: 162, Auth: 126, User DB-Access: 87, Job BL: 65, User BL: 58, Admin BL: 50+, Job DB-Access: 44, Customer BL: 43, Customer DB-Access: 41, Maps-Access: 35+, Migration Runner: 20+
- **212 integration tests** across 16 suites:
  - Auth flow, User flow, Job flow, Customer flow, Admin flow, Frontend pages, E2E smoke, Cross-tenant isolation, RBAC negative testing, Impersonation E2E, Scheduling conflicts, Data validation, Field translation, Pagination, Admin extended
- **Unit test infra**: Async in-memory SQLite (no Postgres needed), Redis mocked to raise exceptions (forces DB fallback), HTTP calls mocked at client level
- **Integration test infra**: Full Docker Compose stack, real PostgreSQL, real Redis, real NGINX, real service-to-service HTTP
- **80% minimum coverage per service** enforced by `pytest --cov-fail-under=80`

---

## Slide 22 — Frontend Architecture (No Build Step)

- Server-rendered HTML via **Jinja2** templates (21 templates)
- **HTMX 1.9.10** — partial page swaps without full reload
- **Alpine.js 3.x** — 9 components (calendar, sidebar, modals, job forms, customer forms, employee forms, notes panel, settings tabs, admin portal)
- **Tailwind CSS** from CDN — utility-first styling
- **View Transitions API** for smooth page navigation animations
- `authFetch()` in base.html auto-injects JWT from localStorage
- **Coalesced auth refresh** — prevents duplicate token refresh race conditions
- **Two-phase logout** — impersonation exit vs. full logout
- **No npm, no webpack, no node_modules** — deploys are instant, no build pipeline for frontend

---

## Slide 23 — Deployment & GitOps

- **13 Docker containers** orchestrated by Docker Compose (dev) / Kubernetes (production)
- Health checks on **every service** — auto-restart on failure
- **Kustomize** for Kubernetes manifests with environment overlays:
  - Dev: auto-deploy on merge to `develop`
  - Staging/Production: manual promotion with approval gate
- **Migration runner** init-container — Alembic migrations run before services start
- PostgreSQL connection pool: 5 base + 10 overflow with `pre_ping`
- Redis: 128MB max, LRU eviction, AOF persistence
- Demo data seeding via `scripts/seed-demo-data.sql`
- **Shared library** (`services/shared/common/`) — config, database, redis, exceptions, schemas, auth, audit — imported by all services

---

## Slide 24 — Key Achievements & Closing

| Metric | Number |
|--------|--------|
| Total Lines of Code | **~51,500** |
| Microservices | **13 containers** |
| API Endpoints | **132 backend + 40 frontend** |
| Automated Tests | **1,045** (833 unit + 212 integration) |
| CI/CD Stages | **8** with 6 security tools |
| RBAC Roles | **6** (numeric hierarchy) |
| Security Headers | **8+** via NGINX |
| Redis Databases | **6** (scoped caching) |
| Frontend Build Step | **Zero** |
| Google Maps Features | Route planning, traffic-aware, clustering, autocomplete |

- **Thank you — questions?**
