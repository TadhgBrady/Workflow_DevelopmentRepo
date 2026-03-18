# Workflow Platform — Presentation Speaker Notes

> **Pointer file for the CRM Calendar MVP presentation — 25/03/2026**
> Each slide section includes: what to say, key numbers to emphasize, demo suggestions, and transition phrases.

---

## Slide 1 — Title: "Workflow Platform"

### What's on the slide
- "Workflow Platform" — large title
- "CRM Calendar MVP — Final Year Project 2025/2026 — 25 March 2026"
- "Multi-Tenant Workforce Scheduling for Service Businesses"
- Brand colors: navy (#1e3a5f), teal (#14b8a6), orange (#f97316)

### Talking Points
- "Welcome everyone. Today I'm presenting **Workflow Platform** — my final year project."
- "It's a multi-tenant CRM and workforce scheduling platform designed specifically for **small service businesses** — plumbers, electricians, cleaning companies, landscapers — any business that sends workers out to job sites."
- "The platform handles everything from scheduling and calendar management to customer records and team access control."
- "I'll walk you through what it does, how I secured it, and how the CI/CD pipeline ensures code quality."

### Key Numbers to Mention
- None yet — save the big numbers for later slides.

### Transition
> "Let me start by showing you what we'll cover today."

---

## Slide 2 — Presentation Overview (Agenda)

### What's on the slide
- 01 — MVP Functionality
- 02 — Security Architecture
- 03 — CI/CD Pipeline

### Talking Points
- "The presentation is structured into **three main sections**."
- "First, I'll walk through the **core MVP features** — what the platform actually does and how users interact with it. This is where I'll show screenshots and demo the calendar."
- "Second, I'll deep-dive into the **security architecture** — specifically how authentication works, how tenant data is isolated, and the multiple layers of defence."
- "Third, I'll cover the **CI/CD pipeline** — 7 stages of automated testing and security scanning that run on every commit."
- If asked about demo: "I can do a live demo at any point — just let me know."

### Transition
> "Before I show the solution, let me explain the problem it solves."

---

## Slide 3 — The Problem

### What's on the slide
- 5 pain points facing small service businesses

### Talking Points
- "Small service businesses have a **fundamental scheduling and organisation problem**."
- "Most start with a **paper diary or a whiteboard** — and that works when it's one person. But the moment you hire a second employee, you start getting double-bookings."
- "Customer information ends up **scattered** — some in a phone, some in a notebook, some in the owner's head. When a customer calls back 3 months later, nobody remembers the details."
- "As teams grow from **1 to 5 to 20 people**, you need proper access control. The new hire shouldn't be able to delete customers or see financial data."
- "Existing tools like **Salesforce or ServiceTitan** exist — but they're designed for enterprise. They're expensive, complex, and way more than a small business needs."
- "The gap is: **no affordable, purpose-built scheduling and CRM tool for small service trades**. That's what Workflow Platform fills."

### Key Numbers to Mention
- The UK has **~5.5 million small businesses**, many in the service trades
- Most scheduling tools start at **£50-100/month per user** — too expensive for a 3-person team

### Transition
> "So — this is exactly what the Workflow Platform was designed to solve."

---

## Slide 4 — The Solution: Workflow Platform

### What's on the slide
- 6 value propositions in a grid

### Talking Points
- "Workflow Platform addresses **all of those pain points** in a single platform."
- **Interactive calendar**: "The centrepiece is a drag-and-drop calendar. You can view by month, week, or day. Jobs are colour-coded by status. Multi-day jobs visually span across cells."
- **CRM**: "Full customer relationship management — contact details, notes, service history. When a customer calls, you can pull up everything instantly."
- **6 role levels**: "From viewer — who can only see the calendar — all the way up to business owner who controls everything. An employee can update their own jobs but can't delete customers."
- **Multi-tenancy**: "This is the technical highlight — **multiple completely separate businesses** run on the same platform. Business A cannot see *anything* belonging to Business B. Complete isolation."
- **Zero build step**: "The frontend uses no webpack, no npm, no node_modules at all. It's server-rendered HTML with HTMX for interactivity. This makes it extremely fast and lightweight."
- **11 microservices**: "Under the hood, it's not a monolith — it's **11 separate microservices**, each with a single responsibility. This makes it scalable and independently deployable."

### Key Numbers to Emphasise (in orange on slide)
- **6** role levels
- **11** microservices
- **0** build step (zero)

### Transition
> "Let me break down each of the 8 core features in more detail."

---

## Slide 5 — MVP Functionality: 8 Core Features

### What's on the slide
- 2×4 grid of feature cards

### Talking Points (go through each briefly — ~30 seconds per feature)

1. **Interactive Calendar**
   - "Month, week, and day views. Navigating between months uses **HTMX** — only the calendar grid refreshes, not the entire page. Multi-day jobs span across cells just like Google Calendar. Jobs are colour-coded: amber for pending, blue for scheduled, green for in-progress, slate for completed, red for cancelled."
   - 🖥️ *Demo suggestion: Show the calendar, click between months, point out the colour coding.*

2. **Job Management**
   - "Jobs have a **5-stage lifecycle**: pending → scheduled → in progress → completed → cancelled. Each job also has a priority level: low, medium, high, or urgent. You can track the full history of status changes."
   - 🖥️ *Demo suggestion: Open a job, show the status dropdown, show priority badges.*

3. **Smart Scheduling**
   - "When you assign a job to an employee at a specific time, the system **automatically checks for conflicts**. If that employee already has a job at that time, you get a warning. You can also drag unscheduled jobs from a sidebar queue directly onto the calendar."
   - 🖥️ *Demo suggestion: Try to double-book an employee — show the conflict warning.*

4. **Employee Management**
   - "Owners can invite team members and assign them one of **6 roles**. Each employee profile tracks their skills, hourly rate, phone number, and email. The role hierarchy controls what they can see and do."
   - 🖥️ *Demo suggestion: Show the employees page, point out role badges.*

5. **Customer Records**
   - "Full customer database — name, email, phone, address, Irish Eircode postcode, and company name. Searchable and filterable. Each customer links to their jobs."
   - 🖥️ *Demo suggestion: Search for a customer, show linked jobs.*

6. **Customer Notes**
   - "Timestamped CRM notes attached to each customer — call logs, follow-up reminders, service preferences. Free-text so employees can log anything relevant."
   - 🖥️ *Demo suggestion: Show the notes panel on a customer, add a note.*

7. **Multi-Tenancy**
   - "Every row in the database has an `owner_id` column. This completely isolates businesses from each other with no shared data whatsoever. I'll explain the technical mechanism in the security section."

8. **Admin Portal**
   - "A superadmin dashboard for platform management — create and suspend organisations, view immutable audit logs, manage platform settings, and impersonate any user for debugging."
   - 🖥️ *Demo suggestion: Login as superadmin, show the organisations list and audit logs.*

### Key Numbers to Emphasise
- **8** core features
- **5** job statuses
- **4** priority levels
- **6** role levels

### Transition
> "Now let me show you the technology stack that powers all of this."

---

## Slide 6 — Technology Stack

### What's on the slide
- 5 categories: Backend, Database, Frontend, Infrastructure, Testing & Quality

### Talking Points
- **Backend**: "Entirely Python-based. **FastAPI** gives us async performance — all I/O is non-blocking. **SQLAlchemy 2.0** with asyncpg for database access. **Pydantic 2.x** for request/response validation — it catches invalid data before it ever hits the database."
- **Database**: "**PostgreSQL 15** with **12 tables** — users, employees, customers, jobs, companies, notes, tokens, audit logs, and more. Schema managed by **Alembic** migrations. **Redis 7** provides **4 separate cache databases** — one per business logic service — so cache invalidation is scoped."
- **Frontend**: "This was a deliberate design choice — **zero build step**. The server renders HTML via **Jinja2** templates. **HTMX** handles partial page updates — when you navigate the calendar, only the grid refreshes, not the full page. **Alpine.js** adds lightweight reactivity for modals and form state. **Tailwind CSS** loaded from CDN."
  - "The benefits: no npm, no webpack, no node_modules folder, no build pipeline for the frontend. Deploys are instant."
- **Infrastructure**: "**11 Docker containers** orchestrated by Docker Compose. **NGINX** as a reverse proxy handling security headers and rate limiting. **Kubernetes** deployment manifests ready for production."
- **Testing**: "**778 tests** using pytest. **Ruff** for linting (replaces black + isort + flake8 in one tool). **Bandit** for static security analysis, **Gitleaks** for secret scanning, **Trivy** for CVE detection."

### Key Numbers to Emphasise (in orange)
- **778** tests
- **12** tables
- **11** containers
- **4** Redis databases

### If Asked About Choices
- "Why FastAPI?" → "Async performance, automatic OpenAPI docs, Pydantic integration, modern Python."
- "Why not React/Next.js for frontend?" → "HTMX gives the same interactivity with zero JavaScript build complexity. For a CRUD/scheduling app, server-rendered HTML is ideal."
- "Why Redis per service?" → "Scoped cache invalidation. When job-bl-service writes, it only needs to invalidate its own cache — not user or customer caches."

### Transition
> "Let me show how all these components are organised architecturally."

---

## Slide 7 — Microservice Architecture: 11 Services

### What's on the slide
- 5-layer architecture diagram

### Talking Points
- "The architecture follows a **strict layered pattern** with 5 tiers. The core rule is: **each layer has exactly one responsibility**, and **no layer reaches past its immediate neighbour**."

- **Layer 1 — NGINX (Port 80)**: "The gateway. Every request passes through NGINX first. It adds **7 security headers** to every response, enforces **rate limiting** (5 req/sec on auth, 30 req/sec general), and **blocks internal endpoints** — any request to `/api/v1/internal/*` from outside gets a 403."

- **Layer 2 — Frontend (Port 8000)**: "Renders HTML pages using Jinja2 and HTMX. Also acts as an **API proxy** — browser requests to `/api/employees/` get proxied to the user-bl-service at port 8004. The frontend adds `/v1/` and routes to the correct backend."

- **Layer 3 — Business Logic (Ports 8004-8008)**: "This is where the magic happens. **5 BL services**: auth (8005), user-bl (8004), job-bl (8006), customer-bl (8007), admin-bl (8008). They handle:
  - **JWT verification** — by calling auth-service via HTTP, not by decoding locally
  - **Tenant isolation** — extracting `owner_id` from the verified token and passing it downstream
  - **Redis caching** — read-through cache with pattern-based invalidation on writes
  - **Field name translation** — public API uses `assigned_to`, database uses `assigned_employee_id`"

- **Layer 4 — DB-Access (Ports 8001-8003)**: "**Pure CRUD services** — they have **no authentication logic**, **no business rules**, **no caching**. They just translate HTTP requests into SQL queries. This makes them extremely simple and testable. 3 services: user-db-access (8001), customer-db-access (8002), job-db-access (8003)."

- **Layer 5 — Data**: "**PostgreSQL 15** with 12 tables and ~15 indexes. **Redis 7** with 4 databases — DB0 for auth token blacklisting, DB1-3 for BL service caches."

### Critical Architecture Decision to Highlight
- "**BL services NEVER touch the database directly**. They always go through DB-access services via HTTP. This means you can scale, version, or replace the data layer independently."
- "**Only auth-service holds the JWT secret.** BL services verify tokens by making an HTTP POST to auth-service — they never decode JWTs locally."

### If Asked
- "Why not a monolith?" → "The layered microservice approach gives independent deployability, clear separation of concerns, and forced API contracts between layers."
- "Isn't the extra HTTP hop slow?" → "For this scale, the latency is negligible (~1-5ms per hop). The benefits in maintainability and security isolation far outweigh it."

### Transition
> "This strict architecture directly enables the security model — let me walk through that now."

---

## Slide 8 — Security: JWT Authentication Flow

### What's on the slide
- 6-step authentication flow diagram

### Talking Points
- "Authentication uses **JSON Web Tokens** with a critical security design decision."

- **Step 1-2**: "User submits email and password. The auth-service calls user-db-access-service to validate credentials. Passwords are hashed with **bcrypt** — never stored in plaintext."

- **Step 3**: "On success, auth-service issues a **JWT access token**. It uses **HS256 signing** with a **30-minute expiry**. The payload contains: `user_id`, `email`, `role`, `owner_id`, `company_id`, and a unique `jti` (JWT ID) for blacklisting."

- **Step 4**: "Simultaneously, a **refresh token** is issued — valid for **7 days**. This is NOT a JWT — it's a random string generated with `secrets.token_urlsafe(48)`. Before storage, it's **hashed with SHA-256** — so even a full database breach doesn't expose usable tokens."

- **Step 5-6**: "Here's the critical part. When any BL service receives an API request, it **does NOT decode the JWT itself**. Instead, it makes an **HTTP POST to auth-service `/api/v1/auth/verify`** passing the Bearer token. The auth-service decodes it, checks expiry, and checks the **Redis blacklist** for revoked `jti` values. It returns `{valid: true/false}` — never throws an HTTP error."

- **Key security decision**: "**Only auth-service holds the JWT signing secret.** It's never shared with other services. This means compromising any single BL service doesn't expose the ability to forge tokens."

### Key Numbers to Emphasise
- **30 minutes** — access token expiry
- **7 days** — refresh token expiry
- **HS256** — signing algorithm
- **SHA-256** — refresh token hash before storage
- **1 service** — only auth-service holds the JWT secret

### If Asked
- "Why not RS256 (asymmetric)?" → "HS256 is simpler for this architecture since only one service needs the secret. RS256 would add complexity without benefit since BL services don't decode tokens at all."
- "Why not store tokens in cookies?" → "Frontend uses `localStorage` for the access token. This is a conscious tradeoff — cookies would add CSRF complexity. The short 30-minute expiry limits the window of XSS token theft."

### Transition
> "Authentication tells us WHO the user is. Multi-tenancy controls WHAT data they can see."

---

## Slide 9 — Security: Multi-Tenant Data Isolation

### What's on the slide
- 3-level enforcement diagram

### Talking Points
- "Multi-tenancy is **the most critical security feature** in the entire platform."

- "The mechanism is elegantly simple. Every single table that stores tenant data has an **`owner_id` column**. This one field creates complete business isolation."

- **How it works**:
  - "When a business owner **registers**, their `owner_id` is set to their own `user_id`. So if their user ID is 1, their `owner_id` is also 1. This is a **self-referential foreign key**."
  - "When an owner **invites an employee**, the new user's `owner_id` is set to the owner's ID — so all employees within one business share the same `owner_id` value."
  - "Every single database query — **every SELECT, every UPDATE, every DELETE** — includes `WHERE owner_id = ?` with the value extracted from the JWT."

- **Three enforcement levels** (this is the key point — emphasize this):
  - "**Level 1 — JWT**: The auth-service embeds `owner_id` in the access token at login time."
  - "**Level 2 — BL Service**: The business logic service extracts `owner_id` from the verified token and passes it as a query parameter to the DB-access service."
  - "**Level 3 — Database**: The DB-access service includes `WHERE owner_id = ?` in every SQL query. There are **no exceptions**."
  - "To access another tenant's data, an attacker would need to **bypass all three layers simultaneously**."

- **Superadmin exception**: "`owner_id` is NULL for superadmins — they sit above the tenant model entirely and can access all data for platform administration."

### If Asked
- "Can't someone just change the owner_id in the JWT?" → "They'd need the JWT signing secret, which only auth-service has. And even if they forge a token, the BL service verifies it via HTTP to auth-service, which would catch the tampered signature."
- "What about SQL injection changing the WHERE clause?" → "SQLAlchemy uses parameterised queries exclusively — the `owner_id` value is bound as a parameter, not concatenated into the SQL string."

### Transition
> "Beyond tenancy, we have multiple additional security layers stacked on top."

---

## Slide 10 — Security: Defence in Depth

### What's on the slide
- 6 security layers stacked

### Talking Points
- "Security is **defence in depth** — multiple overlapping layers. If one fails, others still protect the system."

- **NGINX Security Headers** (7 total):
  - "`X-Frame-Options: DENY` — prevents clickjacking"
  - "`Strict-Transport-Security` with **365-day** max-age — forces HTTPS"
  - "`Content-Security-Policy` — restricts which scripts/styles can load"
  - "`Permissions-Policy` — blocks camera, microphone, geolocation access"
  - "Plus X-Content-Type-Options, X-XSS-Protection, and Referrer-Policy"

- **Rate Limiting**:
  - "Auth endpoints: **5 requests per second** — prevents brute-force password attacks"
  - "General API: **30 requests per second** — prevents abuse"
  - "Both use NGINX's `limit_req_zone` with burst handling"

- **Internal Endpoint Blocking**:
  - "DB-access services expose routes under `/api/v1/internal/*`. NGINX **returns 403** for any external request to these paths. The DB layer is completely hidden — you can't reach it from outside the Docker network."

- **RBAC (6 Roles)**:
  - "Uses a **numeric hierarchy**: Superadmin (100), Owner (80), Admin (60), Manager (40), Employee (20), Viewer (10)"
  - "The `require_role()` function checks `>=` against the hierarchy — so a role check for 'manager' (40) allows anyone at 40 or above"
  - "In practice: viewers are read-only, employees can update their own jobs, managers have limited deletion, owners/admins have full tenant control"

- **Soft Delete**: "Users are never physically deleted — just set `is_active = false`. This preserves the audit trail and prevents orphaned records."

- **Audit Logging**: "All admin actions — creating organisations, suspending tenants, impersonating users — are logged to an immutable `audit_logs` table with timestamps, actor IDs, and action descriptions."

### Key Numbers to Emphasise
- **7** security headers
- **6** RBAC roles
- **5** req/sec on auth
- **30** req/sec on API
- **365** days HSTS

### Transition
> "So that's the security model — authentication, multi-tenancy, and defence in depth. Now let's look at how I ensure all of this works correctly with the CI/CD pipeline."

---

## Slide 11 — CI/CD Pipeline: 7 Stages

### What's on the slide
- Pipeline flow diagram with 7 stages
- FOSS = hard gates, Commercial = informational

### Talking Points
- "The CI/CD pipeline is the backbone of code quality. It runs **7 stages** on the main branch."

- **Philosophy — explain this first, it's the most interesting point**:
  - "The guiding principle is **FOSS-first, defence-in-depth**."
  - "Open-source tools — Ruff, Bandit, Gitleaks, Trivy, pytest — are **HARD GATES**. If they fail, the pipeline stops. No code gets through."
  - "Commercial tools — SonarCloud, Aikido Security — are **informational dashboards**. They scan and report, but never block."
  - "**Why?** Because commercial tools on free tiers have API rate limits and quotas. If SonarCloud's API is down, or I've hit my monthly quota, I don't want a perfectly verified build to be blocked. The open-source tools already caught everything that matters."

- **Stage 1 — LINT (~15 seconds)**:
  - "**Ruff** checks formatting and import ordering. **mypy** does type checking. This catches syntax issues and style violations instantly."

- **Stage 2 — TEST (~3 minutes)**:
  - "**9 parallel test jobs** — one per testable service. Each runs independently with its own in-memory SQLite database."
  - "Every service must hit **80% code coverage minimum** — enforced by `pytest --cov-fail-under=80`."
  - "In parallel: **Bandit** SAST scan for security anti-patterns, **Gitleaks** scans for accidentally committed secrets, **Trivy** scans Python dependencies for known CVEs."

- **Stage 3 — INTEGRATION (~5-8 minutes)**:
  - "Spins up the **entire Docker Compose stack** — all 11 services + Postgres + Redis."
  - "**166 integration tests** run through the NGINX gateway — real HTTP requests, real database, real service-to-service communication."
  - "Tests cover: auth flow, tenant isolation, RBAC enforcement, impersonation, frontend page rendering, and a full E2E smoke suite."

- **Stage 4 — QUALITY (informational)**: "SonarCloud analyses code quality, duplication, and technical debt. Reports to a dashboard. Never blocks."

- **Stage 5 — BUILD + SCAN**: "**10 Docker images** built in parallel. Each image then gets a **Trivy CVE scan** checking for OS-level and library-level vulnerabilities."

- **Stage 6 — RELEASE (informational)**: "Aikido Security provides continuous monitoring. Tracks the security posture over time. Never blocks."

- **Stage 7 — DEPLOY**: "**Manual approval gate** — a human must click 'approve' in GitLab. Then it triggers the **deployment repository** (GitOps pattern) which updates Kubernetes manifests."

### Key Numbers to Emphasise
- **7** stages
- **9** parallel test jobs
- **166** integration tests
- **80%** minimum coverage
- **10** Docker images scanned
- **~15s / ~3min / ~8min** stage durations

### If Asked
- "Why not GitHub Actions?" → "GitLab CI/CD is the university standard. But the pipeline design is platform-agnostic."
- "What does Trivy catch?" → "Known CVEs in Python packages (dependency scan) and in Docker base images (image scan). Recent example: flagged a critical vulnerability in a transitive dependency."
- "How long does the full pipeline take?" → "About 12-15 minutes end-to-end for the full 7 stages."

### Transition
> "Let me zoom into the test numbers specifically — because testing is a major part of this project."

---

## Slide 12 — Test Coverage: 778 Automated Tests

### What's on the slide
- Breakdown of 612 unit tests + 166 integration tests

### Talking Points
- "Testing is **comprehensive** — 778 total automated tests split across unit and integration."

- **612 Unit Tests** (go through the top ones):
  - "**Frontend: 134 tests** — page rendering, HTMX partial responses, authentication checks, admin portal access, error handling"
  - "**Auth Service: 126 tests** — JWT lifecycle, token refresh, blacklisting, logout, impersonation, session management"
  - "**User DB-Access: 87 tests** — CRUD operations, employee management, organisation queries, audit logging"
  - "**Job BL: 58 tests** — scheduling logic, conflict detection, field translation, role-based access"
  - "**User BL: 48 tests** — tenant isolation, invitation flow, role enforcement"
  - "**Job DB-Access: 44 tests** — calendar view queries, queue management, job history"
  - "**Customer BL: 43 tests** — tenant scoping, field translation, notes API"
  - "**Customer DB-Access: 41 tests** — customer CRUD, notes, search, soft-delete"
  - "**Admin BL: 31 tests** — organisation lifecycle, superadmin enforcement, audit trail"

- **How unit tests work**:
  - "Each service uses an **async in-memory SQLite** database — no real Postgres needed. Tables are created before each test and dropped after."
  - "Redis is **mocked to raise exceptions** — this forces the application to use the database fallback path, proving the app works without Redis."
  - "Service-to-service HTTP calls are **mocked** at the client level — no real network I/O."

- **166 Integration Tests**:
  - "These are the **real deal** — all 11 services running live in Docker, connected through NGINX."
  - "Every request is a real HTTP call through the gateway → frontend proxy → BL service → DB-access → Postgres."
  - "Test suites: Auth flow (21), Frontend pages (22), Admin flow (20), User flow (18), Job flow (17), Customer flow (12), E2E smoke (9), Cross-tenant isolation, RBAC negative testing, Impersonation E2E, Scheduling conflicts, Data validation, Field translation, Pagination"

- **80% coverage enforcement**: "Every service must maintain at least 80% line coverage. If a service drops below that threshold, `pytest --cov-fail-under=80` fails the build."

### Key Numbers to Emphasise
- **778** total tests (biggest number — stress this)
- **612** unit + **166** integration
- **134** — frontend alone (most tested service)
- **9** parallel test jobs
- **80%** minimum per service
- **0** external dependencies needed for unit tests (in-memory SQLite, mocked Redis)

### If Asked
- "What's the hardest thing to test?" → "Integration tests for multi-tenant isolation — proving that Tenant A truly cannot access Tenant B's data across every endpoint."
- "Average test run time?" → "Unit tests: ~30 seconds per service. Integration tests: ~5-8 minutes because they need the full Docker stack."

### Transition
> "Let me wrap up with the key achievements of this project."

---

## Slide 13 — Key Achievements & Closing

### What's on the slide
- 8 achievement bullet points
- "Thank You — Questions?"

### Talking Points
- "To summarise the key technical achievements of this project:"

- "**11-service microservice architecture** with a strict 5-layer separation — each layer has exactly one responsibility."
- "**Multi-tenant data isolation** enforced at 3 levels simultaneously — JWT, business logic, and database. No single point of failure."
- "**778 automated tests** — 612 unit and 166 integration — with 80% minimum coverage enforced on every single commit."
- "**7-stage CI/CD pipeline** with a FOSS-first philosophy — open-source tools as hard gates, commercial tools as informational dashboards."
- "**6 RBAC roles** with a numeric hierarchy — from read-only viewer to platform-wide superadmin."
- "**Zero-build-step frontend** — HTMX, Alpine.js, and Tailwind from CDN. No webpack, no npm, no node_modules. The frontend is just HTML templates."
- "**Production-ready infrastructure** — Docker containerisation, NGINX gateway with 7 security headers, Kubernetes deployment manifests ready to go."
- "**5 security scanning tools** integrated into the pipeline — Ruff, Bandit SAST, Gitleaks secret scanning, Trivy CVE detection, and SonarCloud quality analysis."

- **Closing**: "Thank you for your time. I'm happy to answer any questions about the architecture, the security model, the testing strategy, or the CI/CD pipeline."

### If Asked Common Questions

**"What would you do differently?"**
- "I'd consider using an API gateway like Kong instead of NGINX for more advanced routing. I'd also add WebSocket support for real-time calendar updates."

**"What's next / future work?"**
- "Google Maps integration for job location mapping, a notification system (email/SMS reminders), and a mobile-responsive progressive web app."

**"Why microservices instead of a monolith?"**
- "For a portfolio project, it demonstrates real-world architecture patterns. But practically, the strict separation forced clean API contracts, made testing simpler (mock the HTTP boundary), and allows independent scaling."

**"How do you handle service failures?"**
- "Redis is fully optional — all cache operations silently catch exceptions. BL services return 503 if a DB-access service is unreachable. Health endpoints on every service enable Docker/K8s automatic restarts."

**"What's authentication like for the user?"**
- "Standard email/password login. The JWT is stored in localStorage. A helper function called authFetch() automatically injects the Bearer token on every API call. Token refresh is silent — the user doesn't notice."

---

## General Presentation Tips

### Pacing
- **Slides 1-4** (Problem/Solution): ~5 minutes — keep it moving, establish context
- **Slide 5** (MVP Features): ~5 minutes — this is where screenshots/demo fit
- **Slide 6-7** (Tech Stack/Architecture): ~5 minutes — draw attention to the layer diagram
- **Slides 8-10** (Security): ~7 minutes — this is the technical deep-dive, take your time
- **Slides 11-12** (CI/CD): ~5 minutes — emphasize the FOSS philosophy and test numbers
- **Slide 13** (Closing): ~2 minutes — brief and confident
- **Total: ~30 minutes** + Q&A

### Demo Order (if live demo)
1. Login as **owner@demo.com** (show the calendar immediately)
2. Navigate the calendar — month/week/day views
3. Create a new job — show the form, customer dropdown
4. Try to double-book — show conflict detection
5. Open a customer — show notes panel
6. Show employee list — point out role badges
7. Switch to **superadmin@system.local** — show admin portal
8. Show audit logs — point out the immutable trail

### What to Avoid
- Don't read from slides — use them as prompts
- Don't apologise for what you didn't build — focus on what you did
- Don't rush through security — it's the most impressive section
- Don't skip the FOSS vs commercial CI/CD philosophy — it shows mature engineering thinking

### Phrases That Land Well
- "Complete data isolation between businesses — not just access control, actual isolation"
- "The BL service never decodes the JWT — it trusts no one, not even itself"
- "778 automated tests — that's not a target, that's what we actually run on every commit"
- "Open-source tools are hard gates. Commercial tools are dashboards. A free-tier quota should never block a verified build."
- "Zero build step — no webpack, no npm, no node_modules. Just HTML."
