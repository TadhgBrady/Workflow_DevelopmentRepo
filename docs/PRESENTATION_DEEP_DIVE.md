# Presentation Deep Dive — Talking Points & Lecturer Q&A Prep

> **Purpose:** Comprehensive reference for your final project presentation.  
> Covers architecture, CI/CD pipelines, security, GDPR, testing, infrastructure, and anticipated tough questions.

---

## Table of Contents

1. [Architecture](#1-architecture--microservices-design)
   - [1.8 Notification Dual-Layer Access](#18-notification-service--dual-layer-access-pattern)
2. [CI/CD Pipelines](#2-cicd-pipelines--three-interconnected-repos)
3. [Security — Defence in Depth](#3-security--defence-in-depth)
4. [GDPR Compliance](#4-gdpr-compliance)
5. [Testing Strategy](#5-testing-strategy)
6. [Infrastructure as Code](#6-infrastructure-as-code--terraform--aws-eks)
7. [Deployment Strategy](#7-deployment-strategy--kustomize--helm)
8. [Cost Optimisation](#8-cost-optimisation)
9. [Developer Experience](#9-developer-experience)
10. [Anticipated Lecturer Questions & Answers](#10-anticipated-lecturer-questions--answers)

---

## 1. Architecture — Microservices Design

### 1.1 The Three-Layer Pattern

```
┌─────────────────────────────────────────────────────────┐
│                     BROWSER / CLIENT                    │
└────────────────────────┬────────────────────────────────┘
                         │ HTTPS
┌────────────────────────▼────────────────────────────────┐
│               NGINX GATEWAY (port 80)                   │
│    Rate limiting · Security headers · Routing           │
│    Blocks /api/v1/internal/* (returns 403)              │
└──┬───────┬────────┬────────┬────────┬────────┬──────────┘
   │       │        │        │        │        │
   ▼       ▼        ▼        ▼        ▼        ▼
┌──────┐┌──────┐┌──────┐┌──────┐┌──────┐┌──────────────┐
│Front-││Auth  ││User  ││Job   ││Cust  ││Admin/Notif/  │
│end   ││Svc   ││BL    ││BL    ││BL    ││Maps          │
│:8000 ││:8005 ││:8004 ││:8006 ││:8007 ││:8008/8011/   │
│      ││      ││      ││      ││      ││       8009    │
└──────┘└──┬───┘└──┬───┘└──┬───┘└──┬───┘└──────────────┘
           │       │       │       │
    BUSINESS LOGIC LAYER — Auth verification,
    multi-tenancy enforcement, RBAC, field translation
           │       │       │       │
           ▼       ▼       ▼       ▼
     ┌──────────┐┌──────────┐┌──────────┐
     │ User DB  ││ Job DB   ││Customer  │
     │ Access   ││ Access   ││DB Access │
     │ :8001    ││ :8003    ││ :8002    │
     └────┬─────┘└────┬─────┘└────┬─────┘
          │           │           │
    DATA ACCESS LAYER — Pure CRUD, internal only
          │           │           │
          ▼           ▼           ▼
     ┌──────────────────────────────────┐
     │   PostgreSQL 15  ·  Redis 7     │
     └──────────────────────────────────┘
```

**Layer responsibilities:**

| Layer | Services | Responsibility | What it NEVER does |
|-------|----------|---------------|--------------------|
| **Gateway** | NGINX | Routing, rate limiting, security headers, compression, TLS termination | Business logic, auth decisions |
| **Presentation** | Frontend (Jinja2 + HTMX) | Server-side rendering, proxies API calls to BL layer | Direct database access |
| **Business Logic** | auth, user-bl, job-bl, customer-bl, admin-bl, notification, maps | Auth verification, RBAC, multi-tenancy, field translation, data enrichment | Direct SQL queries |
| **Data Access** | user-db-access, customer-db-access, job-db-access | Pure CRUD operations, SQL via SQLAlchemy | Auth checks, business rules |
| **Infrastructure** | PostgreSQL, Redis | Persistence, caching, token blacklist | — |

### 1.2 Why This Architecture?

- **Separation of concerns:** Each layer has a single responsibility. A junior developer working on the customer BL service doesn't need to understand SQL or JWT verification.
- **Security boundary:** NGINX blocks all direct access to DB-access services (port 8001–8003 never exposed). Even if the BL layer is compromised, the attacker can't bypass it to talk to the database tier directly.
- **Independent deployment:** Each service has its own Dockerfile, its own tests, its own CI job. You can update the customer-bl-service without touching auth or job services.
- **Testability:** Unit tests mock inter-service HTTP calls. Integration tests run through the full stack via NGINX.

### 1.3 Authentication Flow (Per-Request)

```
1. Client sends:  GET /api/v1/jobs  [Authorization: Bearer <JWT>]
2. NGINX routes to job-bl-service:8006
3. job-bl-service extracts Bearer token from header
4. job-bl-service POSTs token to auth-service:8005/api/v1/auth/verify
5. auth-service checks:
   a. Is token in Redis blacklist? (logout revocation)
   b. Is JWT signature valid? (HS256)
   c. Is token expired? (30-min TTL)
6. auth-service returns: {valid: true, user_id, owner_id, role, ...}
7. job-bl-service uses owner_id to filter: WHERE owner_id = <owner_id>
8. job-bl-service calls job-db-access:8003 with filtered query
9. Response flows back: DB-access → BL → NGINX → Client
```

**Why delegate auth instead of decoding JWT locally?**
- **Single source of truth:** Only auth-service knows the secret key. No secret distribution.
- **Instant revocation:** Redis blacklist means logout is immediate. If you decode JWTs locally with a shared secret, you can't revoke tokens until they expire.
- **Centralised audit:** All auth events (login, refresh, verify, logout) are logged in one place.

### 1.4 Multi-Tenancy — The `owner_id` Pattern

Every tenant-scoped table has an `owner_id` column (the business owner's user ID):

```python
# shared/common/auth.py — single enforcement point
def verify_tenant_access(current_user: CurrentUser, resource_owner_id: int):
    if current_user.is_superadmin:
        return  # Superadmins bypass tenant filtering
    if current_user.effective_owner_id != resource_owner_id:
        raise ForbiddenError("Access denied to this tenant's data")
```

**Every BL query filters by tenant:**
```sql
SELECT * FROM customers WHERE owner_id = :current_user_owner_id
```

This means:
- Business A (owner_id=1) can never see Business B (owner_id=2) data
- Superadmins (owner_id=NULL) can see everything via admin endpoints
- Integration test `test_cross_tenant_isolation.py` proves this works end-to-end

### 1.5 Impersonation with Audit Trail

Superadmins can "act as" any tenant owner for support purposes:

```
CurrentUser fields:
  - user_id: 1              (superadmin's own ID)
  - impersonator_id: 1      (preserved for audit)
  - acting_as_owner_id: 42  (target tenant)
  - effective_owner_id: 42  (used for queries — returns acting_as when impersonating)
```

The audit log records:
```json
{
  "actor_id": 1,
  "impersonator_id": 1,
  "acting_as_owner_id": 42,
  "action": "customer.create",
  "resource_type": "customer",
  "resource_id": "789"
}
```

**Why this matters:** Regulators (GDPR Article 5) require accountability. Every action is traceable to the human who performed it, even during impersonation.

### 1.6 Field Name Translation

The BL layer exposes clean public API names while the database uses internal column names:

| Public API (BL) | Database (DB-Access) | Why |
|-----------------|---------------------|-----|
| `assigned_to` | `assigned_employee_id` | Cleaner external API |
| `first_name`, `last_name` | `name` | Split for UX |
| `company` | `company_name` | Shorter key |

Translation happens in `service_client.py` via `_to_db_payload()` / `_from_db_response()`. This decouples the public API contract from the database schema — you can rename a column without breaking mobile clients.

### 1.7 Shared Library (`services/shared/common/`)

Instead of copy-pasting auth logic into 11 services:

| Module | Purpose |
|--------|---------|
| `auth.py` | `CurrentUser`, `verify_tenant_access()`, `require_role()`, ROLE_HIERARCHY |
| `audit.py` | Fire-and-forget audit logging (never blocks primary operations) |
| `config.py` | Pydantic Settings (service URLs, cache TTLs, secrets from env vars) |
| `database.py` | Async SQLAlchemy engine (PostgreSQL + asyncpg) |
| `redis.py` | Async Redis client, cache get/set/delete operations |
| `exceptions.py` | Custom exception hierarchy (NotFound/Validation/Unauthorized/Forbidden/Conflict/Database) |
| `schemas.py` | Pydantic base models (PaginatedResponse, HealthResponse, ErrorResponse) |

### 1.8 Notification Service — Dual-Layer Access Pattern

The notification service is the **only service that legitimately talks to both BL and DA layers**. This is not an oversight — it's a deliberate architectural decision driven by two fundamentally different execution contexts:

**Context 1: User-triggered API routes → BL services (with JWT)**

When a user (e.g., admin) calls a notification endpoint through the browser/API, the request arrives with a JWT. The notification service verifies it through the auth service just like every other BL service, enforces RBAC and multi-tenancy, then delegates to BL services as normal:

```
Browser → NGINX → notification-service → auth-service (verify JWT)
                                       → customer-bl-service (fetch customer, with auth)
                                       → job-bl-service (fetch jobs, with auth)
```

**Context 2: Background scheduler → DA services (no JWT)**

The notification scheduler runs as a background daemon on a 60-second cycle. It has **no user context and no JWT** — it's a system process, not a user request. It cannot call BL services because those services would reject the request (no valid Bearer token). Instead, it talks directly to DA services on the internal network:

```
Scheduler (60s cycle) → customer-db-access (fetch customers with reminders due)
                       → job-db-access (fetch upcoming jobs)
                       → customer-db-access (check data_processing_consent flag — GDPR)
```

**Context 3: Housekeeping tasks → DA / Auth (system maintenance)**

The scheduler also runs periodic housekeeping tasks that require DA-level access:

| Task | Target | Why DA-level? |
|------|--------|---------------|
| Audit log cleanup (>730 days) | job-db-access | GDPR Article 5(1)(e) — storage limitation. No user context needed. |
| GDPR anonymisation | customer-db-access | Automated compliance. System action, not user-triggered. |
| Token blacklist cleanup | auth-service | Remove expired entries from Redis. Internal maintenance. |

**Why this is safe:**

1. **NGINX blocks external access** — DA services (ports 8001–8003) are never exposed through the gateway. The `/api/v1/internal/*` route returns 403.
2. **Kubernetes RBAC** — the notification service has its own read-only ServiceAccount; it cannot escalate privileges.
3. **GDPR consent is checked at DA level** — the scheduler explicitly queries the `data_processing_consent` flag from the customer-db-access service before sending any notification. Customers who have opted out are skipped.
4. **Redis deduplication** — the scheduler uses Redis db6 with lock keys to prevent duplicate sends during overlapping cycles.

**The alternative (and why it was rejected):** You could give the scheduler a long-lived "service account" JWT and route through BL. This was rejected because: (a) long-lived tokens are a security risk (if leaked, attacker has persistent access), (b) BL auth verification adds latency on a 60-second cycle processing potentially hundreds of customers, and (c) the scheduler doesn't need RBAC or multi-tenancy filtering — it processes all tenants in a single sweep.

---

## 2. CI/CD Pipelines — Three Interconnected Repos

### 2.1 The Pipeline Chain

```
┌──────────────────────────────────────────────────────────┐
│        DEVELOPMENT REPO — CI Pipeline (8 stages)         │
│   lint → test → build → integration → quality →          │
│   push → release → deploy                                │
└───────────────────┬──────────────────────────────────────┘
                    │  Cross-project trigger
                    │  (passes IMAGE_TAG, IMAGE_VERSION)
                    ▼
┌──────────────────────────────────────────────────────────┐
│       DEPLOYMENT REPO — CD Pipeline (11 stages)          │
│   validate → update-tags → ensure-staging →              │
│   deploy-staging → staging-tests → MANUAL GATE →         │
│   ensure-prod → deploy-prod → prod-validation →          │
│   teardown → notify                                      │
└────────────┬────────────────────┬────────────────────────┘
             │                    │
             │  Trigger: scale    │  Trigger: scale
             │  up staging        │  up production
             ▼                    ▼
┌──────────────────────────────────────────────────────────┐
│      INFRASTRUCTURE REPO — IaC Pipeline (6 stages)       │
│   validate → plan → safety → apply → ensure → scale      │
└──────────────────────────────────────────────────────────┘
```

### 2.2 Development Repo Pipeline — Stage by Stage

#### Stage 1: LINT (runs on ALL branches, ~10 seconds)

| Job | Tool | What It Checks | Gate |
|-----|------|---------------|------|
| `lint:ruff` | Ruff | Code formatting, import ordering, pycodestyle, pyflakes, bugbear, pyupgrade, bandit security rules | **HARD** |
| `lint:mypy` | mypy | Type checking (gradual adoption) | Soft (allow_failure) |

**Why Ruff?** It replaces black + isort + flake8 in a single tool. Written in Rust, it runs in <1 second on the entire codebase.

#### Stage 2: TEST (runs on ALL branches, ~5–10 minutes)

**9 parallel unit test jobs:**
- test:auth-service, test:user-bl-service, test:user-db-access-service, test:job-bl-service, test:job-db-access-service, test:customer-bl-service, test:customer-db-access-service, test:admin-bl-service, test:frontend
- **Coverage gate: 80% minimum per service** — fails the pipeline if coverage drops
- DB-access services spin up a `postgres:15-alpine` sidecar for real database tests
- Each job produces a **Cobertura XML** coverage report (uploaded to SonarCloud later)

**3 parallel security scans (same stage):**

| Job | Tool | What It Catches | Gate |
|-----|------|----------------|------|
| `security:trivy-code` | Trivy | Dependency CVEs in requirements.txt (CRITICAL only) | **HARD** |
| `security:bandit` | Bandit | Python SAST — SQL injection, hardcoded passwords, exec(), eval() | **HARD** |
| `security:gitleaks` | Gitleaks | Secrets committed to git history (API keys, passwords, tokens) | **HARD** |

#### Stage 3: BUILD (MAIN branch only, ~30–40 minutes)

- Builds **13 Docker images** (11 services + nginx-gateway + migration-runner)
- Each image tagged as `$IMAGE_TAG:service-rc` (release candidate)
- **Trivy scans every built image** for CRITICAL container CVEs
- Images pushed to Docker Hub only after scan passes
- **BuildKit cache from registry** for faster rebuilds (`cache_from: ${IMAGE_TAG}:service-latest`)

#### Stage 4: INTEGRATION (ALL branches, ~15–20 minutes)

**Feature branches:** `docker compose up --build` — rebuilds everything locally
**Main branch:** Uses pre-built RC images from Stage 3 — tests the actual production images

- Full stack runs through NGINX gateway
- **22 integration test files** execute (details in Section 5)
- Custom `RetryTransport` handles NGINX rate-limiting (429) gracefully

#### Stage 5: QUALITY (MAIN only, soft gate)

- **SonarCloud** aggregates 9 Cobertura coverage reports
- Provides dashboard for: code smells, duplication, maintainability index, security hotspots
- `allow_failure: true` — Ruff is the hard quality gate; SonarCloud is for trend monitoring

#### Stage 6: PUSH (MAIN only)

- Re-tags RC images → final `service-latest`
- Pushes to Docker Hub registry

#### Stage 7: RELEASE (MAIN only, soft gate)

- **Aikido SAST/SCA** — commercial security dashboard for deeper analysis
- `allow_failure: true` — supplementary to Trivy/Bandit/Gitleaks

#### Stage 8: DEPLOY

- **Cross-project trigger** to the Deployment Repo
- Passes: `IMAGE_TAG`, `IMAGE_VERSION`, `SOURCE_COMMIT`, `SOURCE_BRANCH`

### 2.3 Deployment Repo Pipeline — Stage by Stage

| Stage | Job | What Happens |
|-------|-----|-------------|
| **Validate** | `validate-manifests` | kubeconform validates Kustomize overlays (strict mode) |
| **Validate** | `validate-helm` | `helm template` renders all environment values files |
| **Update Tags** | `update-image-tags` | Patches `overlays/staging/kustomization.yaml` with new image version, commits to repo |
| **Ensure Staging** | `trigger-ensure-staging` | Cross-project trigger to infra repo: scale up EKS if needed |
| **Deploy Staging** | `deploy-staging` | `kubectl apply -k kubernetes/overlays/staging`, waits 300s for healthy pods |
| **Staging Tests** | `smoke-tests-staging` | Curls `/health` on all 9 services (HARD gate) |
| **Staging Tests** | `playwright-e2e-staging` | Browser-based E2E tests (in progress) |
| **Staging Tests** | `k6-load-tests-staging` | Performance/load tests (in progress) |
| **Promote** | `promote-to-production` | **MANUAL human approval** — updates `overlays/production/kustomization.yaml` |
| **Ensure Prod** | `trigger-ensure-production` | Cross-project trigger to infra repo: scale up production EKS |
| **Deploy Prod** | `deploy-production` | kubectl apply, **canary rollout: 10% → 30% (2m) → 60% (2m) → 100%**, 900s timeout |
| **Prod Validation** | `smoke-tests-production` | Health checks on production |
| **Teardown** | `teardown-staging` | Scale down staging after production verified |
| **Notify** | Slack/Teams | Deployment success/failure webhook |

### 2.4 Infrastructure Repo Pipeline — Stage by Stage

**Validate stage (all run in parallel):**

| Job | Tool | What It Checks | Gate |
|-----|------|---------------|------|
| `validate:fmt` | terraform fmt | Code formatting consistency | **HARD** |
| `validate:syntax` | terraform validate | HCL syntax correctness | **HARD** |
| `validate:lint` | TFLint v0.55 | Invalid resource types, deprecated features | **HARD** |
| `validate:security` | Trivy | CIS benchmarks, Terraform misconfigurations | **HARD** |
| `validate:tests` | terraform test | Unit tests for variable defaults, module wiring | **HARD** |
| `validate:policies` | OPA/Conftest | Cost, encryption, network, tagging policies (Rego) | Soft |

**Plan stage:** Separate `terraform plan` for staging and production
**Safety stage:** **DENIES the pipeline if the plan would destroy RDS or Redis** (protects data)
**Apply stage:** Manual gate → `terraform apply`
**Ensure stage:** Called by CD pipeline — scales up nodes if at 0, or runs full apply if cluster missing

---

## 3. Security — Defence in Depth

### 3.1 The Security Pyramid (12+ Layers)

```
                    ┌──────────────┐
                    │   OPA Rego   │  ← Infrastructure guardrails
                    │   Policies   │
                ┌───┴──────────────┴───┐
                │  Terraform Validate  │  ← IaC syntax + CIS benchmarks
                │  TFLint + Trivy      │
            ┌───┴──────────────────────┴───┐
            │     Kubernetes RBAC          │  ← Least-privilege ServiceAccounts
            │     KMS Secrets Encryption   │
        ┌───┴──────────────────────────────┴───┐
        │        Container Security            │  ← Non-root user, Trivy image scans
        │        Gitleaks secret scanning       │
    ┌───┴──────────────────────────────────────┴───┐
    │           NGINX Gateway                      │  ← Rate limiting, security headers,
    │           TLS (Let's Encrypt)                 │     request size limits, hidden version
┌───┴──────────────────────────────────────────────┴───┐
│              Application Security                    │  ← JWT + Redis blacklist, bcrypt,
│              Bandit SAST, Ruff security rules         │     RBAC, multi-tenancy, audit trail
└──────────────────────────────────────────────────────┘
```

### 3.2 Static Analysis (Shift-Left Security)

| Tool | What It Catches | When It Runs | Gate |
|------|----------------|-------------|------|
| **Ruff** (S rules = Bandit) | Hardcoded passwords, exec/eval, SQL string formatting | Every push | **HARD** |
| **Bandit** (standalone) | Python-specific SAST: SQL injection, subprocess, insecure hash, weak crypto | Every push | **HARD** |
| **Gitleaks** | API keys, passwords, tokens in git history | Every push | **HARD** |
| **Trivy (code)** | Known CVEs in Python dependencies (CRITICAL) | Every push | **HARD** |
| **Trivy (image)** | Container base image CVEs (CRITICAL, ignore-unfixed) | Main branch | **HARD** |
| **Trivy (infra)** | CIS benchmarks, Terraform misconfigs | Infra changes | **HARD** |
| **SonarCloud** | Code smells, duplication, security hotspots | Main branch | Soft |
| **Aikido** | SAST + SCA dashboard | Main branch | Soft |

**Key design decision:** Open-source tools (Ruff, Bandit, Gitleaks, Trivy) are **hard gates** because they have no API rate limits. Commercial tools (SonarCloud, Aikido) are **soft gates** used for dashboards and trend monitoring.

### 3.3 Kubernetes RBAC — Least Privilege

Every service gets its own ServiceAccount with minimal read-only permissions:

| Service | Can Read Secrets | Can Read ConfigMaps | Verbs |
|---------|-----------------|-------------------|-------|
| auth-service | `auth-secrets` only | `auth-config` | get, list |
| user-bl-service | `db-credentials` | `app-config` | get, list |
| user-db-access | `db-credentials` | `db-config` | get only |
| job-bl-service | `db-credentials` | `app-config` | get, list |
| job-db-access | `db-credentials` | `db-config` | get only |
| customer-bl-service | `db-credentials` | `app-config` | get, list |
| customer-db-access | `db-credentials` | `db-config` | get only |
| admin-bl-service | `db-credentials` | `app-config` | get, list |
| maps-access-service | `maps-credentials` | `app-config` | get only |
| notification-service | `db-credentials`, `notification-secrets` | `app-config` | get, list |
| frontend | **NONE** | `frontend-config` | get only |
| nginx-gateway | **NONE** | `nginx-config` | get, **watch** |

**Key points:**
- ALL permissions are **READ-ONLY** — no create, update, delete, patch verbs for any service
- Auth service **cannot** read database credentials — it doesn't need them
- Frontend has **zero** access to any secrets
- Nginx can **watch** its config (needed for hot-reload)
- DB-access services can only `get` (not `list`) — they need specific credentials, not to enumerate

### 3.4 Network Security

**NGINX Gateway:**
- Rate limiting: 30 req/s general, 5 req/s for auth endpoints, 100 concurrent per IP
- Security headers: HSTS, X-Frame-Options: DENY, X-Content-Type-Options: nosniff, X-XSS-Protection
- Request size limits: 10MB body, 128KB buffer, 1KB header buffer, 4×8KB max
- `server_tokens off` — hides NGINX version from responses
- Default behaviour for unknown hosts: `return 444` (close connection)
- **DB-access ports (8001–8003) are NEVER exposed** — only BL services can reach them via Docker internal network

**AWS Infrastructure:**
- RDS: `publicly_accessible = false`, only EKS security group can reach port 5432
- Redis: Only EKS security group can reach port 6379
- No SSH (22), PostgreSQL (5432), or Redis (6379) open from 0.0.0.0/0 (enforced by OPA policies)
- TLS via cert-manager with Let's Encrypt (ClusterIssuers for staging + production)
- IRSA: ALB controller pod assumes AWS IAM role via OIDC (no static AWS credentials stored in cluster)

### 3.5 Application-Level Security

**Token Security:**
- Access token: JWT (HS256), 30-minute TTL, contains user_id, owner_id, role
- Refresh token: 7-day TTL, stored in HttpOnly + Secure + SameSite cookie
- Token blacklist: Redis-backed, instant revocation on logout
- BL services never decode JWTs locally — delegate to auth-service (single source of truth for the secret key)

**Password Security:**
- Bcrypt hashing (never SHA/MD5) — computationally expensive by design
- No password stored in plaintext anywhere

**Credential Encryption:**
- Notification service encrypts Twilio Auth Token and SMTP password at rest using Fernet symmetric encryption
- Key sourced from environment variable `NOTIFICATION_ENCRYPTION_KEY`

**Container Security:**
- All Dockerfiles create a non-root `appuser`
- Health checks use Python `urllib` (no curl dependency — smaller attack surface)
- Base image: `python:3.11-slim` (minimal OS packages)

### 3.6 OPA/Rego Policy Enforcement

Four policy files that run against `terraform plan` output:

| Policy | What It Enforces |
|--------|-----------------|
| `cost.rego` | EKS nodes: t3.micro/small/medium/large ONLY. RDS: db.t3 family only, max 50GB, single-AZ. ElastiCache: cache.t3 only |
| `encryption.rego` | RDS: `storage_encrypted = true`. ElastiCache: `at_rest_encryption_enabled = true` |
| `network.rego` | RDS: `publicly_accessible ≠ true`. No security group rules exposing SSH (22), PostgreSQL (5432), or Redis (6379) to 0.0.0.0/0 |
| `tagging.rego` | All resources must have tags: Project=yr4-project, ManagedBy=terraform, Environment=shared |

**How they run:** `terraform plan -out tfplan.binary` → `terraform show -json` → `conftest test tfplan.json --policy ../policy/ --all-namespaces`

---

## 4. GDPR Compliance

### 4.1 Three Formal Compliance Documents

#### DPIA — Data Protection Impact Assessment

- **Scope:** Multi-tenant CRM for Irish field-service businesses
- **9 risks identified and mitigated:**
  - R1: Unauthorised access → JWT + RBAC + multi-tenancy
  - R2: SQL injection → SQLAlchemy parameterised queries
  - R3: Data breach → Encryption at rest + in transit, Trivy scanning
  - R4: Excessive data collection → Data minimisation principle
  - R5: Cross-tenant leakage → owner_id enforcement at every query
  - R6: Inadequate logging → Immutable audit trail
  - R7: Third-party risk → DPAs with all sub-processors
  - R8: Data retention → Automated deletion schedules
  - R9: Insider threat → RBAC + impersonation audit trail
- **All risks mitigated to LOW or VERY LOW**
- **Sub-processors:** AWS (DPA via EU region), Twilio (DPA + Standard Contractual Clauses), Google Maps (DPA + SCCs)
- **Review cycle:** Every 6 months

#### ROPA — Record of Processing Activities (Article 30)

5 processing activities documented:

| Activity | Lawful Basis | Retention |
|----------|-------------|-----------|
| User account management | Contract (Article 6(1)(b)) | Until account deleted + 72-day grace |
| CRM (customer data) | Legitimate interest | Until deleted by tenant |
| Job scheduling | Contract | Until deleted by tenant |
| Notifications | Consent (Article 6(1)(a)) | 90 days (auto-deleted) |
| Audit logging | Legitimate interest | 730 days |

**Technical measures documented:** Bcrypt hashing, JWT HttpOnly cookies, RBAC, TLS, audit trail, multi-tenant isolation, owner_id enforcement

#### Incident Response Plan

- **4 severity levels:** Critical (immediate), High (1h), Medium (4h), Low (24h)
- **DPC notification deadline:** 72 hours (GDPR Article 33)
- **Incident team roles:** Lead, Technical Lead, Data Protection Contact, Communications
- **6-phase response:** Detection → Containment → Assessment → Notification → Remediation → Documentation
- **Application-specific indicators:** Audit log anomalies, auth event spikes (brute force), impersonation frequency changes, bulk data export signals

### 4.2 Implemented Data Subject Rights

| Right | Article | Implementation | Tested? |
|-------|---------|---------------|---------|
| **Access** | Art. 15 | `GET /api/v1/users/me/export` — returns JSON of all user data | Yes: `test_gdpr_compliance.py::TestUserDataExportSelf` |
| **Rectification** | Art. 16 | `PUT /api/v1/users/me` — profile edit endpoints | Yes: integration tests |
| **Erasure** | Art. 17 | `DELETE /api/v1/users/{id}` — 72-day soft-delete grace period (users), immediate (customers) | Yes: `test_gdpr_compliance.py` |
| **Portability** | Art. 20 | `GET /api/v1/users/me/export` — structured JSON | Yes |
| **Consent** | Art. 7 | `GET /api/v1/users/me/consent-status` — tracks `privacy_consent_at`, `privacy_consent_version`, `anonymize_scheduled_at` | Yes: all roles can access |
| **Opt-out** | Art. 21 | Notification opt-out per customer | Yes: `test_notification_flow.py` |

### 4.3 Immutable Audit Trail

```python
# shared/common/audit.py — fire-and-forget pattern
async def log_action(
    actor: AuditActor,
    action: str,             # "job.create", "org.suspend", "customer.delete"
    resource_type: str,
    resource_id: str,
    organization_id: int,
    details: dict,           # Additional context
    ip_address: str,
)
```

- Audit entries are **append-only** — no update or delete endpoints exist
- `impersonator_id` is always preserved when a superadmin acts on behalf of a tenant
- Audit failures are logged but **never block** the primary operation (fire-and-forget)

---

## 5. Testing Strategy

### 5.1 Test Pyramid

```
                    ┌───────────────┐
                    │  E2E/Smoke    │  ← CD pipeline: health checks on staging/prod
                    │  (Playwright) │
                ┌───┴───────────────┴───┐
                │   Integration Tests   │  ← 22 test files, full stack via NGINX
                │   (pytest + httpx)    │
            ┌───┴───────────────────────┴───┐
            │        Unit Tests             │  ← 9 services, 80% coverage gate,
            │        (pytest)               │     mocked HTTP, SQLite for DB
            └───────────────────────────────┘
```

### 5.2 Unit Tests (Per-Service)

- **9 services** tested in parallel in CI
- **80% coverage minimum** — pipeline fails if any service drops below
- DB-access services use a `postgres:15-alpine` sidecar for real DB operations
- BL services mock inter-service HTTP calls at the module level
- Each produces **Cobertura XML** (uploaded to SonarCloud)

### 5.3 Integration Tests (22 Files)

All tests run through the NGINX gateway — testing the real network path.

| Test File | What It Proves | Why It Matters |
|-----------|---------------|---------------|
| `test_e2e_smoke.py` | Full path: create customer → create job → view calendar → complete job → cleanup | Proves the entire system works end-to-end |
| `test_cross_tenant_isolation.py` | Owner 1 creates data; Owner 2 cannot see it | **Multi-tenancy is the #1 security requirement** |
| `test_rbac_negative.py` | Employee can't do owner-level operations; viewer can't write | Proves permission denials work (not just allows) |
| `test_gdpr_compliance.py` | Data export, consent tracking, anonymisation | **Proves GDPR rights are actually functional** |
| `test_scheduling_conflicts_e2e.py` | Double-booking an employee is rejected | Core business logic correctness |
| `test_concurrent_scheduling.py` | Race condition: two simultaneous bookings don't both succeed | Concurrency safety |
| `test_impersonation_e2e.py` | Superadmin acts as tenant; audit trail preserved | Governance and accountability |
| `test_auth_flow.py` | Login, refresh, logout, token blacklisting | Auth is the foundation of everything |
| `test_field_translation_e2e.py` | `assigned_to` (public) ↔ `assigned_employee_id` (internal) | API contract stability |
| `test_data_validation_e2e.py` | Invalid input → structured error response | User-facing error quality |
| `test_pagination_e2e.py` | Pagination, sorting, filtering | UX quality for large datasets |
| `test_notification_flow.py` | WhatsApp/email notification scheduling | External integration works |
| `test_user_flow.py` | User creation, role assignment, invitations | User management CRUD |
| `test_job_flow.py` | Job creation, scheduling, assignment, completion | Job management CRUD |
| `test_customer_flow.py` | Customer CRUD, notes, phone/email | Customer management CRUD |
| `test_admin_flow.py` | Superadmin operations | Admin portal correctness |
| `test_admin_extended.py` | Extended admin scenarios | Edge cases in admin panel |
| `test_frontend_pages.py` | HTML page rendering, HTMX forms | Frontend works correctly |

### 5.4 Integration Test Infrastructure

**Custom `RetryTransport`** — Handles NGINX rate limiting:
```python
class RetryTransport(httpx.AsyncBaseTransport):
    # Retries with exponential backoff on:
    # - 429 Too Many Requests (rate limited)
    # - ConnectionError (service still starting)
    # - TimeoutError (slow cold start)
```

**Idempotent test data:** Helpers like `_ensure_org()`, `_ensure_user()` are safe to re-run — they create data only if it doesn't exist.

**7 test personas:** SUPERADMIN, OWNER, EMPLOYEE, ADMIN, MANAGER, VIEWER, OWNER2 — covering every role and multi-tenant scenario.

---

## 6. Infrastructure as Code — Terraform + AWS EKS

### 6.1 Five-Module Architecture

```
┌─────────────────────────────────────────────┐
│                     VPC                      │
│  10.0.0.0/16 · 2 public + 2 private subnets │
│  2 Availability Zones · NAT Gateway          │
│  Kubernetes subnet tags for LB discovery     │
├──────────────┬──────────────┬───────────────┤
│     EKS      │     RDS      │  ElastiCache  │
│  Kubernetes  │  PostgreSQL  │    Redis 7    │
│  v1.29       │  15          │               │
│  KMS encrypt │  Encrypted   │  Encrypted    │
│  OIDC/IRSA   │  Private     │  Private      │
│  Managed     │  subnet only │  subnet only  │
│  node group  │              │               │
├──────────────┴──────────────┴───────────────┤
│                    IAM                       │
│  Cluster role · Node role · ALB IRSA role   │
└─────────────────────────────────────────────┘
```

### 6.2 Key Infrastructure Decisions

| Decision | Reason |
|----------|--------|
| Shared RDS/Redis across environments | Cost: logical isolation via separate databases saves duplicating instances |
| EKS nodes scale to 0 | Control plane stays (~$2.40/day) but no idle node costs |
| Single NAT gateway | Saves ~$32/month vs multi-AZ NAT |
| t3 burstable instances only | Cheapest option; sufficient for project workload |
| KMS for Kubernetes secrets | Encrypts etcd secrets at rest |
| IRSA for ALB controller | No static AWS credentials in the cluster — pod assumes role via OIDC |

---

## 7. Deployment Strategy — Kustomize + Helm

### 7.1 Dual Deployment Methods

**Kustomize** (primary — used with ArgoCD/GitOps):
- Base manifests in `kubernetes/base/`
- Three overlays: dev, staging, production
- ArgoCD watches the deployment repo — any commit triggers sync

**Helm** (secondary — for standalone deployments):
- Full chart in `helm/year4-project/`
- Environment-specific values files: `values-dev.yaml`, `values-staging.yaml`, `values-prod.yaml`

### 7.2 Environment Tiers

| | Dev | Staging | Production |
|---|-----|---------|------------|
| **Replicas** | 1 | 2 | 3 |
| **Memory** | 128Mi | 256Mi | 512Mi |
| **CPU** | 100m | 250m | 500m |
| **Service Type** | ClusterIP | LoadBalancer | LoadBalancer |
| **Log Level** | DEBUG | INFO | WARN |
| **Autoscaling** | Off | On (2–5) | On (3–10) |
| **Pod Disruption Budget** | Off | Off | On (minAvailable: 2) |

### 7.3 Canary Deployment Strategy

**Staging:** 10% → 50% → 100% (fast, short pauses)
**Production:** 10% → 30% (2 min pause) → 60% (2 min pause) → 100% (conservative, with observation windows)

If any step fails health checks within the timeout, the rollout is halted.

---

## 8. Cost Optimisation

| Strategy | Savings |
|----------|---------|
| Shared RDS/Redis (not per-environment) | ~$100/month |
| EKS nodes scale to 0 when inactive | ~$72/month (saves node costs) |
| Single NAT gateway (not multi-AZ) | ~$32/month |
| t3 burstable instances only | ~$50/month vs m5 family |
| Manual scale-down jobs in CI/CD | Only pay when actively deploying/testing |
| OPA cost policies prevent expensive mistakes | Blocks t3.xlarge+, multi-AZ RDS, 50GB+ storage |

**Estimated monthly cost:** ~$150–300 (with active usage), dropping to ~$75 when scaled down.

---

## 9. Developer Experience

| Feature | Details |
|---------|---------|
| **Docker-first workflow** | `cp .env.example .env && docker-compose up -d --build` — full stack in one command |
| **AGENTS.md** | Comprehensive AI-assisted development guidelines (build commands, test strategy, code standards, architecture patterns) |
| **CLAUDE.md** | Quick reference for Claude Code (demo credentials, service map, layer responsibilities) |
| **Seed data** | `seed-demo-data.sql` with realistic demo accounts (owner, employee, admin) |
| **Alembic migrations** | Schema evolution tracked and versioned — migration-runner as init-container |
| **Ruff** | Replaces black + isort + flake8 in one tool — runs in <1 second |
| **Per-service testing** | `pytest app/tests/` inside each service — no centralised test monolith |
| **Cross-platform scripts** | `run-all-tests.ps1` (Windows) + `test-all.sh` (Linux/CI) |

---

## 10. Anticipated Lecturer Questions & Answers

### Architecture Questions

**Q: "Why microservices instead of a monolith? Isn't this over-engineered for a college project?"**

A: Three reasons. First, the project requirement is a **multi-tenant SaaS platform** — multiple businesses share one deployment. A monolith would mix tenant logic with everything else. With microservices, multi-tenancy enforcement is a single function (`verify_tenant_access()`) in the shared library that every BL service calls. Second, microservices let us demonstrate **independent deployment** — the customer service can be updated without redeploying the auth service. Third, it's a realistic architecture for the problem domain (field-service SaaS). That said, we mitigated the complexity with a **shared library** (`services/shared/`) so we're not duplicating auth logic across 11 services.

**Q: "Why do BL services delegate token verification to the auth-service instead of decoding JWTs locally?"**

A: Three benefits. (1) **Single source of truth** — only the auth-service knows the JWT secret key. No secret distribution problem across 6 BL services. (2) **Instant revocation** — auth-service checks a Redis blacklist. If you decode locally with a shared secret, you can't revoke tokens until they expire (30 minutes of vulnerability after a logout/compromise). (3) **Centralised audit** — all auth events (login, verify, refresh, logout) are logged in one place, making incident investigation straightforward.

**Q: "What's the trade-off of this auth delegation? Isn't there a performance hit?"**

A: Yes, every request adds one internal HTTP round-trip to auth-service. We mitigate this with: (1) HTTP connection pooling in the shared `httpx.AsyncClient`, (2) a 5-second timeout so failures are fast, (3) Redis-cached verification results in some BL services. For a CRM platform doing ~100 req/s, the ~2ms internal latency is negligible. If we scaled to 10,000 req/s, we'd consider an API gateway (like Kong) with built-in JWT verification and Redis blacklist checking.

**Q: "Why three layers (Gateway → BL → DA) instead of two?"**

A: The Data Access layer provides a **security boundary**. NGINX blocks all external access to DB-access services (ports 8001–8003 are never exposed). This means even if a BL service is compromised via a logic bug, the attacker can't bypass business rules to execute arbitrary database operations. The DA layer also enforces a clean separation: BL services never write SQL, DA services never check permissions. This makes code review easier — a change to a DA service only needs a SQL review, not a full security audit.

**Q: "How does your multi-tenancy actually prevent data leakage?"**

A: Three layers of enforcement. (1) **JWT claims** — every token contains the user's `owner_id` (their business tenant ID). (2) **BL layer** — every database query is filtered: `WHERE owner_id = current_user.effective_owner_id`. This happens in `verify_tenant_access()` which every route must call. (3) **Integration test** — `test_cross_tenant_isolation.py` creates data as Owner 1, then verifies Owner 2's API call does not return it. If a developer forgets to add `owner_id` filtering to a new endpoint, this test catches it.

**Q: "What happens if a service goes down?"**

A: Several layers handle this. (1) **Health checks** — every service has a `/health` endpoint. Docker restarts unhealthy containers automatically (`restart: unless-stopped`). Kubernetes probes (liveness + readiness) do the same in production. (2) **Graceful degradation** — if the maps-access-service goes down, jobs still work; you just don't get address geocoding. The notification service uses retry with exponential backoff. (3) **Production replicas** — 3 replicas per service with Pod Disruption Budgets (minAvailable: 2), so rolling updates never take all instances offline simultaneously.

---

### CI/CD Pipeline Questions

**Q: "Walk me through what happens when you push code to the main branch."**

A: Eight stages in sequence. (1) **Lint** — Ruff checks formatting and security rules in ~10 seconds. (2) **Test** — 9 parallel unit test jobs (80% coverage gate) plus 3 parallel security scans (Trivy for CVEs, Bandit for Python SAST, Gitleaks for leaked secrets). (3) **Build** — 13 Docker images built, each scanned by Trivy for container CVEs, pushed as release candidates. (4) **Integration** — Full stack spun up with pre-built RC images, 22 integration test files run through NGINX. (5) **Quality** — SonarCloud analyses code quality. (6) **Push** — RC images re-tagged as `latest`. (7) **Release** — Aikido SAST/SCA scan. (8) **Deploy** — Cross-project trigger to the CD pipeline, which deploys to staging, runs smoke tests, waits for manual approval, then deploys to production with canary rollout (10% → 30% → 60% → 100%).

**Q: "Why do you have both hard gates and soft gates?"**

A: Hard gates (Ruff, Bandit, Gitleaks, Trivy, 80% coverage) block the pipeline — code cannot ship with a CRITICAL CVE or a leaked secret. Soft gates (SonarCloud, Aikido, mypy) are for **trend monitoring** — they provide dashboards showing code quality over time. The distinction exists because: (1) Open-source tools have no API rate limits, so they're reliable as hard gates. (2) Commercial tools (SonarCloud, Aikido) might have availability issues or rate limits — we don't want a SonarCloud outage to block deployments. (3) mypy is informational because we adopted it mid-project with `ignore_missing_imports=true` for gradual adoption.

**Q: "How do you prevent a bad deployment from taking down production?"**

A: Four safeguards. (1) **Canary rollout** — production deploys go 10% → 30% → 60% → 100% with 2-minute pauses. If health checks fail at any step, the rollout halts. (2) **Manual promotion gate** — a human must click "approve" to promote from staging to production. (3) **Staging-first** — every change is deployed to staging and smoke-tested before production is even attempted. (4) **Terraform safety check** — the infrastructure pipeline blocks any plan that would destroy the RDS database or Redis cache.

**Q: "Why three separate repos instead of a monorepo?"**

A: Separation of concerns and access control. (1) **Dev repo** — application code, tests, CI pipeline. Developers push here frequently. (2) **Deployment repo** — Kubernetes manifests, Helm charts, CD pipeline. Only the CI pipeline and senior developers modify this. (3) **Infra repo** — Terraform code, OPA policies. Changes here affect AWS billing and infrastructure — they need separate review. In a team setting, you'd give developers write access to the dev repo but restrict the infra repo to ops engineers. The cross-project triggers connect them automatically.

**Q: "What's the difference between your Kustomize and Helm setups?"**

A: Both deploy the same 11 services, but they serve different use cases. **Kustomize** is the primary method — it uses overlays (dev/staging/production) that patch a base manifest. It's native to `kubectl` and integrates cleanly with ArgoCD for GitOps (ArgoCD watches the deployment repo for changes). **Helm** is a secondary option for standalone deployments or situations where you need more dynamic templating (Go templates, conditionals, loops). Having both demonstrates flexibility and means we're not locked into one tool.

---

### Security Questions

**Q: "How do you handle secret management?"**

A: Multiple layers depending on the environment. **Local dev:** `.env` file with development-only secrets (not committed to git — Gitleaks enforces this). **CI:** Secret variables injected by GitLab CI/CD (masked in logs, protected branches only). **Kubernetes:** Currently Kubernetes Secrets (encrypted at rest via KMS). The architecture supports External Secrets Operator to pull from AWS Secrets Manager — each service's RBAC only allows reading the specific secrets it needs (auth-service can read `auth-secrets` but not `db-credentials`).

**Q: "What OWASP Top 10 vulnerabilities have you addressed?"**

A: (1) **Broken Access Control** — RBAC with role hierarchy (superadmin → owner → admin → manager → employee → viewer), `verify_tenant_access()` on every request, `test_rbac_negative.py` proves denials work. (2) **Cryptographic Failures** — bcrypt for passwords, Fernet for notification credentials, KMS for Kubernetes secrets, TLS via Let's Encrypt. (3) **Injection** — SQLAlchemy parameterised queries (never string formatting), Bandit scans for SQL injection patterns. (4) **Insecure Design** — DPIA risk assessment, least-privilege RBAC, defence in depth. (5) **Security Misconfiguration** — Trivy CIS benchmarks for Terraform, OPA policies prevent open ports, `server_tokens off`. (6) **Vulnerable Components** — Trivy scans dependencies (code) and container images (CRITICAL only, ignore unfixed). (7) **Authentication Failures** — Rate limiting on auth endpoints (5 req/s), token blacklisting, 30-minute token expiry. (8) **Software Integrity Failures** — Gitleaks prevents secret leakage, images scanned before push. (9) **Logging/Monitoring** — Immutable audit trail, structured JSON logging, Prometheus annotations. (10) **SSRF** — Internal services not exposed externally (NGINX blocks /api/v1/internal/*).

**Q: "What would you do differently for a production system with real users?"**

A: Five changes. (1) **External Secrets Operator** connected to AWS Secrets Manager — no more Kubernetes Secrets for sensitive values. (2) **Network Policies** — default-deny with explicit allow rules (nginx → BL → DA → RDS/Redis). Currently relies on NGINX blocking. (3) **WAF** (Web Application Firewall) in front of the ALB — handles DDoS, SQL injection, XSS at the edge. (4) **mTLS** between services using a service mesh (Istio or Linkerd) — encrypts all internal traffic. (5) **Penetration testing** by a third party before go-live.

**Q: "How does rate limiting work?"**

A: Two levels. (1) **NGINX** — `limit_req_zone` at 30 requests/second per IP for general traffic, 5 requests/second for auth endpoints ( `/api/v1/auth/*`), 100 concurrent connections per IP. Returns HTTP 429 with `Retry-After` header. (2) **Application** — auth-service uses `slowapi` (Python library wrapping NGINX-style rate limiting) as a secondary defence. Our integration tests use a custom `RetryTransport` that handles 429 responses with exponential backoff, so tests don't flake due to rate limits.

---

### GDPR Questions

**Q: "How do you comply with the right to erasure (right to be forgotten)?"**

A: Two patterns depending on the data type. **Users:** 72-day soft-delete grace period. When a user requests deletion, their account is marked for anonymisation. After 72 days, personal data (name, email, phone) is replaced with anonymised values while preserving the record structure (so foreign keys and audit logs remain intact). **Customers:** Immediate deletion by the tenant owner. The grace period for users exists because GDPR allows continued processing for legal obligations (Article 17(3)(b)) and we need time for the business to adjust.

**Q: "How do you handle data subject access requests (DSAR)?"**

A: Self-service. Users call `GET /api/v1/users/me/export` which returns a structured JSON object containing all their personal data (profile, associated customers, jobs, audit logs). This fulfils both Article 15 (right of access) and Article 20 (right to data portability). The response is machine-readable JSON, not a PDF, which satisfies portability requirements. We test this in `test_gdpr_compliance.py::TestUserDataExportSelf`.

**Q: "Who are your sub-processors and how did you handle them?"**

A: Three sub-processors. (1) **AWS** — hosts everything (EKS, RDS, ElastiCache). They have a GDPR Data Processing Addendum and we use the `eu-west-1` (Ireland) region for data residency. (2) **Twilio** — handles WhatsApp/SMS notifications. They have a DPA plus Standard Contractual Clauses for international transfers. (3) **Google Maps** — address geocoding. DPA plus SCCs. All three are documented in the DPIA with their DPA references.

**Q: "How do you ensure audit logs can't be tampered with?"**

A: The audit module (`shared/common/audit.py`) is **append-only by design** — there is no update or delete endpoint for audit records. The audit log records: who (actor_id), what (action), when (timestamp), which resource (type + id), from where (IP address), and whether impersonation was involved (impersonator_id). In a production system, we'd further harden this by streaming audit logs to an immutable store (AWS CloudWatch with resource policies, or a dedicated SIEM).

**Q: "What's your data retention policy?"**

A: Defined per processing activity in the ROPA. Notification logs: 90 days (auto-deleted — they contain message content). Audit logs: 730 days (2 years — needed for compliance investigations). User data: retained until the user requests deletion, then 72-day grace before anonymisation. Customer data: retained until the tenant owner deletes it.

---

### Testing Questions

**Q: "How do you test multi-tenancy isolation?"**

A: Dedicated integration test `test_cross_tenant_isolation.py`. The test creates a customer as Owner 1 (tenant A), then authenticates as Owner 2 (tenant B) and lists all their customers. The assertion verifies the customer ID created by Owner 1 is **not present** in Owner 2's results. This is an end-to-end test through NGINX — it proves the entire stack (NGINX → BL → DA → database) enforces tenant boundaries.

**Q: "Why 80% coverage and not 100%?"**

A: 100% coverage creates perverse incentives — developers write meaningless tests just to hit the number. 80% ensures most critical paths are covered while allowing practical exceptions: error handlers for edge cases that are hard to reproduce, platform-specific code paths, and framework boilerplate. The real quality signal is our 22 integration test files that test actual business scenarios end-to-end, not just individual functions in isolation.

**Q: "How do you test concurrent scenarios?"**

A: `test_concurrent_scheduling.py` simulates race conditions — two requests simultaneously try to book the same employee for the same time slot. Only one should succeed; the other should get a 409 Conflict. This tests database-level locking and conflict detection in the job scheduling logic.

**Q: "What's the difference between your unit and integration tests?"**

A: **Unit tests** run per-service in isolation. They mock all inter-service HTTP calls and use SQLite for database operations. They're fast (~seconds per service) and test individual functions. **Integration tests** spin up the entire stack (11 services + NGINX + PostgreSQL + Redis) via Docker Compose and send real HTTP requests through the NGINX gateway. They test the actual network paths, authentication flow, and cross-service interactions. Both are required to pass in CI.

---

### Infrastructure Questions

**Q: "Why EKS instead of a simpler hosting option like Heroku or App Runner?"**

A: Three reasons. (1) **11 services** — Heroku charges per dyno, so 11 services × 3 environments would cost $500+/month. EKS gives us one cluster for everything. (2) **Kubernetes is the industry standard** — demonstrating real K8s deployment (Kustomize, Helm, RBAC, health probes, canary rollouts) is far more valuable for career readiness than a PaaS abstraction. (3) **Infrastructure as Code** — Terraform managing EKS + RDS + Redis + VPC means the entire infrastructure is version-controlled, auditable, and reproducible. A `terraform apply` recreates everything from scratch.

**Q: "How do you manage costs on a student budget?"**

A: Five strategies. (1) EKS nodes scale to 0 — we only pay for the control plane (~$2.40/day) when not actively testing. (2) Shared RDS/Redis — one instance each, with logical isolation via separate databases. (3) Single NAT gateway — saves $32/month vs multi-AZ. (4) t3 burstable instances only — cheapest family. (5) OPA cost policies — automatically block any Terraform change that would create expensive instances (t3.xlarge+, multi-AZ RDS, >50GB storage). Total: ~$150–300/month active, ~$75 inactive.

**Q: "What happens if your Terraform state is corrupted?"**

A: State is stored in an S3 backend with DynamoDB locking (configured in `backend.tf`). S3 versioning means we can recover any previous state file. DynamoDB locking prevents two people from running `terraform apply` simultaneously, which would corrupt state. The bootstrap directory (`bootstrap/main.tf`) creates the S3 bucket and DynamoDB table — it's the only resource managed with local state.

**Q: "How do OPA policies prevent mistakes?"**

A: They run against the `terraform plan` JSON output before any apply. Example: if someone changes the RDS instance to `db.r5.xlarge` (expensive), `cost.rego` will flag it because only `db.t3.micro/small/medium` are allowed. If someone sets `publicly_accessible = true` on RDS, `network.rego` blocks it. If someone creates a security group allowing SSH from 0.0.0.0/0, `network.rego` blocks that too. The safety check stage goes further — it **denies any plan that would destroy the RDS database or Redis cache**, even if the change is otherwise valid.

---

### General / Process Questions

**Q: "What was the hardest technical challenge?"**

A: Two candidates. (1) **Multi-tenancy enforcement at scale** — ensuring every single endpoint, across 6 BL services, correctly filters by `owner_id`. The solution was centralising it in `verify_tenant_access()` in the shared library and writing `test_cross_tenant_isolation.py` as a safety net. (2) **The CI/CD pipeline** — orchestrating three repos (dev → CD → infra) with cross-project triggers, ensuring staging is running before deploying, and implementing canary rollouts. The pipeline has 25+ stages across three repos, each with its own failure modes.

**Q: "If you had more time, what would you add?"**

A: Five things. (1) **Network Policies** — K8s-native, default-deny with explicit allow rules (nginx → BL → DA). (2) **Service mesh** (Istio/Linkerd) for mTLS between services and traffic observability. (3) **Observability stack** — Prometheus + Grafana for metrics, Loki for log aggregation, Jaeger for distributed tracing. All services already output structured JSON logs and have Prometheus annotations. (4) **External Secrets Operator** pulling from AWS Secrets Manager. (5) **Argo Rollouts** for proper canary with analysis templates (automated rollback based on error rate/latency metrics).

**Q: "How did you ensure code quality across 11 services?"**

A: Four mechanisms. (1) **Shared library** — common patterns for auth, audit, config, exceptions, database access. No copy-paste. (2) **Ruff** — enforces consistent formatting and catches bugs/security issues across all services in <1 second. (3) **80% coverage gate** — every service individually tested. (4) **SonarCloud** — tracks technical debt, duplication, and security hotspots across the entire codebase over time.

**Q: "How does your notification system work?"**

A: Adapter pattern with provider abstraction. Three adapters: `WhatsAppLinkAdapter` (click-to-chat links, no API key), `WhatsAppTwilioAdapter` (Twilio API with Meta-approved content templates), `EmailSmtpAdapter` (async SMTP). The scheduler uses Redis dedup locks (prevent duplicate sends), 3× retry with exponential backoff, phone normalisation (E.164 format), timezone handling (UTC → Dublin), and Fernet encryption for stored credentials. GDPR opt-out is respected per customer. All designed to be swappable — you can add a new adapter (e.g., Slack, Teams) without changing the core scheduling logic. Note: the scheduler talks directly to DA services (not BL) because it runs as a background daemon with no JWT — see [section 1.8](#18-notification-service--dual-layer-access-pattern) for the full justification.

**Q: "How does the frontend work?"**

A: Server-side rendered with Jinja2 templates, enhanced with HTMX for dynamic updates and Alpine.js for lightweight interactivity. The frontend service (port 8000) is a Flask/FastAPI app that renders HTML and proxies API calls to BL services via NGINX. This means: (1) No heavy JavaScript framework (React, Vue) — faster initial load, better SEO. (2) Progressive enhancement — the app works without JavaScript enabled (forms submit normally), HTMX adds the SPA-like feel. (3) The frontend itself is another microservice with its own Dockerfile and tests.

---

## Quick Reference: Numbers to Remember

| Metric | Value |
|--------|-------|
| Total services | 11 backend + NGINX + frontend = 13 deployable units |
| CI pipeline stages | 8 (dev) + 11 (CD) + 6 (infra) = **25 stages** |
| Security scanning tools | **8** (Ruff, Bandit, Gitleaks, Trivy×3, SonarCloud, Aikido) |
| Integration test files | **22** |
| Unit test services | **9** (with 80% coverage gate) |
| K8s RBAC ServiceAccounts | **12** (one per service, all read-only) |
| Environment tiers | **3** (dev, staging, production) |
| OPA policy files | **4** (cost, encryption, network, tagging) |
| GDPR documents | **3** (DPIA, ROPA, Incident Response) |
| Data subject rights implemented | **5** (access, rectification, erasure, portability, consent) |
| Terraform modules | **5** (VPC, IAM, EKS, RDS, ElastiCache) |
| AWS cost (active) | ~**$150–300/month** |
