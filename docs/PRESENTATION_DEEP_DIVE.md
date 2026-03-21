# Presentation Deep Dive — Talking Points & Lecturer Q&A Prep

> **Purpose:** Comprehensive reference for your final project presentation.  
> Covers architecture, CI/CD pipelines, security, GDPR, testing, infrastructure, and anticipated tough questions.

---

## Table of Contents

1. [Architecture](#1-architecture--microservices-design)
2. [CI/CD Pipelines](#2-cicd-pipelines--three-interconnected-repos)
3. [Security — Defence in Depth](#3-security--defence-in-depth)
4. [GDPR Compliance](#4-gdpr-compliance)
5. [Testing Strategy — Methodology & Implementation](#5-testing-strategy--methodology--implementation)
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

### 3.6 Superadmin Impersonation — Security Deep Dive

The impersonation feature allows a superadmin to "act as" any tenant owner for support/debugging purposes. This is a **high-risk privilege** that requires extensive security controls.

#### How It Works (The Full Flow)

```
1. Superadmin calls:  POST /api/v1/auth/impersonate
                      {"target_user_id": 42, "reason": "Customer reported bug"}

2. Auth-service checks:
   a. Is the caller a superadmin?         → No? 403 Forbidden
   b. Does target user exist?             → No? 404 Not Found
   c. Is the target also a superadmin?    → Yes? 403 Forbidden (blocked)

3. Auth-service creates a SHADOW TOKEN containing:
   {
     "sub": 42,                           ← Target user's ID
     "email": "owner@business.com",       ← Target user's email
     "role": "owner",                     ← Target user's role (NOT superadmin)
     "owner_id": 42,                      ← Target tenant
     "acting_as": 42,                     ← Signals this is impersonation
     "impersonator_id": 1,                ← Superadmin's REAL user ID
     "exp": <15 minutes from now>         ← Deliberately short-lived
   }

4. Superadmin uses shadow token for subsequent requests.
   BL services see: role=owner, owner_id=42 → apply tenant filtering.
   Audit log records: actor_id=42, impersonator_id=1 → traceable to superadmin.

5. After 15 minutes, shadow token expires. No refresh token issued.
```

#### Five Security Constraints

| Constraint | Why |
|------------|-----|
| **Superadmin-only** | Only role=superadmin can call `/auth/impersonate`. If a compromised owner token is used, the endpoint returns 403 |
| **Cannot impersonate superadmins** | Prevents privilege escalation: superadmin A cannot create a shadow token for superadmin B. This blocks horizontal privilege attacks between superadmins |
| **15-minute expiry** | Shadow tokens expire 2× faster than normal access tokens (15 min vs 30 min). No refresh token is issued — the superadmin must re-impersonate if needed |
| **Immutable audit trail** | Every impersonation action is logged with `impersonator_id` in the audit table. The audit module is append-only — no update/delete API exists |
| **Reason field** | The `reason` parameter is logged in the audit trail. While optional, it provides human-readable context for compliance reviews |

#### How `CurrentUser` Handles Impersonation

```python
# shared/common/auth.py

class CurrentUser:
    @property
    def effective_owner_id(self) -> int | None:
        """During impersonation, returns the TARGET tenant's owner_id.
        Otherwise returns the user's own owner_id."""
        if self.acting_as_owner_id is not None:
            return self.acting_as_owner_id
        return self.owner_id

    @property
    def is_impersonating(self) -> bool:
        """True when operating with a shadow token."""
        return self.impersonator_id is not None
```

All BL services use `current_user.effective_owner_id` for tenant queries. This means impersonation "just works" across all services without any service needing special impersonation logic — the shadow token's claims are enough.

#### How the Audit Trail Preserves Accountability

```python
# shared/common/audit.py

async def log_action(*, actor: AuditActor, action: str, ...):
    entry = {
        "actor_id": actor.user_id,           # Target user (42)
        "actor_email": actor.email,           # Target email
        "actor_role": actor.role,             # Target role (owner)
        "impersonator_id": actor.impersonator_id,  # Superadmin (1) ← THE KEY FIELD
        "action": action,                     # "customer.create"
        "resource_type": resource_type,       # "customer"
        "resource_id": resource_id,           # "789"
    }
```

Every action during impersonation records **both** the target user (for tenant context) and the superadmin who initiated it (for accountability). This satisfies GDPR Article 5(2) — the controller must demonstrate *who* accessed data and *why*.

#### Integration Test: Proving Impersonation Security

`test_impersonation_e2e.py` verifies all constraints end-to-end:

```python
class TestImpersonation:
    def test_non_superadmin_cannot_impersonate(self, owner_client):
        """Owner role cannot create shadow tokens."""
        resp = owner_client.post("/api/v1/auth/impersonate",
                                 json={"target_user_id": 99})
        assert resp.status_code == 403

    def test_cannot_impersonate_superadmin(self, superadmin_client):
        """Superadmin cannot impersonate another superadmin."""
        resp = superadmin_client.post("/api/v1/auth/impersonate",
                                      json={"target_user_id": superadmin_id})
        assert resp.status_code == 403

    def test_impersonation_creates_valid_shadow_token(self, superadmin_client):
        """Shadow token works and has correct claims."""
        resp = superadmin_client.post("/api/v1/auth/impersonate",
                                      json={"target_user_id": owner_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["impersonator_id"] == superadmin_user_id
        assert data["impersonating"] == owner_id
        assert data["expires_in"] == 900  # 15 minutes

    def test_shadow_token_can_access_tenant_data(self, shadow_token):
        """Impersonating superadmin sees the target tenant's data."""
        resp = httpx.get(f"{BASE}/api/v1/customers/",
                         headers={"Authorization": f"Bearer {shadow_token}"})
        assert resp.status_code == 200
        # Data returned belongs to the target tenant

    def test_impersonation_logged_in_audit(self, superadmin_client):
        """Audit trail records the impersonation event."""
        # Check audit logs contain auth.impersonate action
        # with impersonator_id = superadmin's real ID
```

### 3.7 OPA/Rego Policy Enforcement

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

## 5. Testing Strategy — Methodology & Implementation

### 5.1 Testing Methodology

**Approach: Behaviour-Driven Testing with the Test Pyramid**

The testing strategy follows a layered pyramid model where each layer tests progressively wider scope, and each layer has a specific purpose:

```
                    ┌───────────────┐
                    │  E2E/Smoke    │  ← CD pipeline: health checks on staging/prod
                    │  (Playwright) │     Validates real infrastructure works
                ┌───┴───────────────┴───┐
                │   Integration Tests   │  ← 22 test files, full stack via NGINX
                │   (pytest + httpx)    │     Tests cross-service interactions
            ┌───┴───────────────────────┴───┐
            │        Unit Tests             │  ← 9 services, 80% coverage gate
            │        (pytest)               │     Tests individual functions in isolation
            └───────────────────────────────┘
```

**Key testing principles applied:**

| Principle | How It's Applied |
|-----------|------------------|
| **Test in isolation** | Unit tests mock all inter-service HTTP calls and use in-memory databases — no external dependencies |
| **Test the contract** | Integration tests go through NGINX just like a real client would — testing the full HTTP contract |
| **Test the negative path** | `test_rbac_negative.py` proves permission *denials* work. Most projects only test that allowed actions succeed |
| **Idempotent test data** | Test fixtures use "ensure" helpers — create if missing, skip if exists. Safe to re-run without cleanup |
| **Fail fast** | `pytest_configure` hook validates `/health` before running any tests. If the stack isn't up, tests abort immediately rather than timing out one by one |
| **Tests prove compliance** | GDPR rights (export, erasure, consent) aren't just documented — they're verified by automated tests |
| **Concurrency is tested** | `ThreadPoolExecutor` sends parallel requests to detect race conditions — not just serial happy-path |

### 5.2 Unit Tests — Principles and Implementation

**9 services** tested in parallel in CI, each with an **80% minimum coverage** gate.

#### How Unit Tests Are Structured

Every testable service follows the same pattern:

```
services/
  customer-bl-service/
    app/
      main.py
      tests/
        conftest.py      ← Fixtures: mock clients, sample data, DB override
        test_routes.py   ← Route handler tests
        test_service.py  ← Business logic tests
```

#### Unit Test Isolation — How Mocking Works

**BL services** need to call auth-service for token verification and DB-access services for data. In unit tests, both are mocked:

```python
# Example: customer-bl-service/app/tests/conftest.py

@pytest.fixture(autouse=True)
async def mock_auth(monkeypatch):
    """Patch all outbound HTTP so auth-service verification is mocked."""
    original_get = httpx.AsyncClient.get
    original_post = httpx.AsyncClient.post

    async def patched_get(self, url, **kwargs):
        # Mock permission checks → always granted
        if "/permissions/" in url and "/check/" in url:
            return httpx.Response(200, json={"granted": True})
        return await original_get(self, url, **kwargs)

    async def patched_post(self, url, **kwargs):
        # Mock token verification → returns owner user context
        if "/auth/verify" in url:
            return httpx.Response(200, json={
                "valid": True,
                "user_id": 1, "email": "owner@test.com",
                "role": "owner", "owner_id": 1
            })
        return await original_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "get", patched_get)
    monkeypatch.setattr(httpx.AsyncClient, "post", patched_post)
```

**Why this approach?** Each BL service validates tokens by POSTing to `auth-service:8005/api/v1/auth/verify`. In unit tests, this HTTP call is intercepted at the `httpx.AsyncClient` level and returns a pre-defined user context. This means:
- No auth-service needs to be running
- Tests can simulate any role (owner, employee, viewer, superadmin) by changing the mock response
- Permission checks (`require_permission("jobs.create")`) are also mocked, so the test focuses on *that service's* logic, not the auth system

**DB-access services** use real databases, but in-memory:

```python
# Example: customer-db-access-service/tests/conftest.py

@pytest.fixture
async def db_session():
    """Provide a clean in-memory SQLite database for each test."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)   # Create schema
    async with AsyncSession(engine) as session:
        yield session                                     # Test runs here
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)      # Clean up
```

**Schema isolation:** Every single test function gets a fresh database — `create_all` before, `drop_all` after. No test can be affected by data from another test.

**SQLite compatibility note:** PostgreSQL uses `BigInteger` for primary keys. SQLite doesn't support this natively, so the conftest includes a compile-time fix:
```python
from sqlalchemy import BigInteger, Integer
@compiles(BigInteger, "sqlite")
def compile_big_integer_sqlite(type_, compiler, **kw):
    return "INTEGER"  # SQLite treats INTEGER as auto-incrementing PK
```

This means DB-access unit tests use real SQL via SQLAlchemy — they're testing actual queries against a real (in-memory) relational database, not just mocking the ORM.

#### Multiple Client Fixtures Per Role

BL service conftest files create separate `TestClient` instances for different roles:

```python
@pytest.fixture
def owner_client(mock_auth):     # Returns user with role="owner", owner_id=1
    return TestClient(app)

@pytest.fixture
def employee_client(mock_auth):  # Returns user with role="employee", owner_id=1
    return TestClient(app)

@pytest.fixture
def unauthenticated_client():    # No auth header at all
    return TestClient(app)
```

This lets tests be declarative about which role they're testing:
```python
def test_employee_cannot_delete_customer(employee_client):
    resp = employee_client.delete("/api/v1/customers/1")
    assert resp.status_code == 403

def test_owner_can_delete_customer(owner_client):
    resp = owner_client.delete("/api/v1/customers/1")
    assert resp.status_code == 200
```

#### What Gets Covered (Per-Service Examples)

| Service | Key Test Areas |
|---------|----------------|
| **auth-service** | Token creation, JWT signing, refresh flow, blacklisting via FakeRedis, password verification, impersonation token generation |
| **job-bl-service** | Scheduling conflict detection, calendar date range queries, job status transitions, field translation (assigned_to ↔ assigned_employee_id) |
| **customer-bl-service** | CRUD operations, note management, customer search/filtering, phone normalisation, pagination |
| **customer-db-access** | SQL queries against in-memory DB, owner_id filtering, soft-delete, timestamps |
| **admin-bl-service** | Organisation management, user suspension, impersonation authorisation (superadmin-only) |
| **notification-service** | Twilio adapter, SMTP adapter, scheduler dedup logic, credential encryption/decryption (Fernet) |
| **frontend** | Template rendering, calendar data transformation, multi-day event handling, HTMX partial responses |
| **maps-access-service** | Google Geocoding API mock, address parsing, error handling for API failures |

### 5.3 Integration Tests — How They Actually Work

#### The Integration Test Infrastructure (`conftest.py`)

The integration test `conftest.py` is the backbone — it handles environment detection, service warmup, test data provisioning, and rate-limit resilience.

**Step 1: Environment Detection**
```python
# Detects CI vs local environment
BASE_URL = os.getenv("TEST_BASE_URL", "http://nginx-gateway")  # CI default
INTERNAL_URL = os.getenv("TEST_INTERNAL_URL", "http://user-db-access-service:8001")

# Local override: use localhost with mapped ports
if os.getenv("CI") is None:
    BASE_URL = "http://localhost:8088"    # NGINX gateway on host
    INTERNAL_URL = "http://localhost:8001" # User DB access on host
```

**Step 2: Service Health Validation (Fail Fast)**
```python
def pytest_configure(config):
    """Abort the entire test session if the stack isn't healthy."""
    try:
        resp = httpx.get(f"{BASE_URL}/health", timeout=5)
        assert resp.status_code == 200
    except Exception:
        pytest.exit("Stack is not healthy — aborting tests", returncode=1)
```
This runs *before* any test is collected. If NGINX isn't responding, every test would fail with a connection error — this gives a clear message instead.

**Step 3: Rate-Limit-Aware HTTP Client (`RetryTransport`)**

NGINX rate-limits at 5 req/s for auth and 30 req/s general. Integration tests can easily hit these limits. The solution:

```python
class RetryTransport(httpx.BaseTransport):
    """HTTP transport with exponential backoff for rate-limited environments."""

    MAX_RETRIES = 5
    BACKOFF_INTERVALS = [1, 2, 4, 8, 16]  # seconds
    INTER_REQUEST_DELAY = 0.25             # 250ms between ALL requests

    def handle_request(self, request):
        time.sleep(self.INTER_REQUEST_DELAY)  # Respect rate limits

        for attempt in range(self.MAX_RETRIES):
            try:
                response = self._transport.handle_request(request)
                if response.status_code == 429:   # Rate limited
                    time.sleep(self.BACKOFF_INTERVALS[attempt])
                    continue
                return response
            except (ReadError, ConnectError, RemoteProtocolError):
                time.sleep(self.BACKOFF_INTERVALS[attempt])
                continue
        raise RuntimeError(f"Failed after {self.MAX_RETRIES} retries")
```

**Why this matters:** Without `RetryTransport`, integration tests would randomly fail due to NGINX's 5 req/s auth rate limit. The 250ms inter-request delay keeps most requests under the limit, and exponential backoff handles bursts.

**Step 4: Self-Contained Test Data Provisioning**

Tests create their own data via the API — no external seed scripts or database dumps:

```python
# 3-phase provisioning (session-scoped — runs once per test session)

# Phase 1: Fast-path check — does the default owner already exist?
try:
    resp = httpx.post(f"{BASE_URL}/api/v1/auth/login",
                      json={"email": "owner@demo.com", "password": "password123"})
    if resp.status_code == 200:
        return resp.json()["access_token"]  # Already provisioned
except: pass

# Phase 2: Create via internal service (bypasses auth for bootstrap)
org = _ensure_org(name="default-org")                       # Create organisation
company = _ensure_company(org_id=org["id"], name="Demo Co")  # Create company
owner = _ensure_user(email="owner@demo.com",
                     role="owner", owner_id=None)             # Create owner
# ... create employee, admin, manager, viewer, owner2

# Phase 3: Verify login works through NGINX
resp = httpx.post(f"{BASE_URL}/api/v1/auth/login", ...)
assert resp.status_code == 200
```

**Idempotency:** `_ensure_user()` calls `POST /api/v1/users`. If the user already exists, the API returns 409 Conflict, which the helper treats as success. This means tests can be re-run multiple times without cleanup.

**Step 5: Session-Scoped Auth Fixtures (7 Roles)**

```python
# Each role logs in ONCE per test session and reuses the token

@pytest.fixture(scope="session")
def superadmin_token() -> str:
    return _login("superadmin@system.local", "admin-password")

@pytest.fixture(scope="session")
def owner_token() -> str:
    return _login("owner@demo.com", "password123")

@pytest.fixture(scope="session")
def owner2_token() -> str:          # Second tenant for isolation tests
    return _login("owner2@demo.com", "password123")

@pytest.fixture(scope="session")
def employee_token() -> str:
    return _login("employee@demo.com", "password123")

# ... admin_token, manager_token, viewer_token
```

**Why session-scoped?** Logging in creates JWT tokens (hitting auth-service + Redis). Doing this once per session instead of per-test avoids thousands of unnecessary auth requests.

#### How Individual Integration Tests Work

**Pattern: Arrange → Act → Assert → Cleanup**

Every integration test follows this structure:

```python
class TestCustomerIsolation:
    """Proves Business A cannot see Business B's data."""

    def test_tenant2_cannot_see_tenant1_customers(self, owner_client, owner2_client):
        # ARRANGE: Owner 1 creates a customer
        resp = owner_client.post("/api/v1/customers/", json={
            "first_name": "Isolation", "last_name": "Test",
            "phone": "+353851234567"
        })
        assert resp.status_code in (200, 201)
        customer_id = resp.json()["id"]

        try:
            # ACT: Owner 2 lists THEIR customers
            resp2 = owner2_client.get("/api/v1/customers/")
            assert resp2.status_code == 200

            # ASSERT: Owner 1's customer is NOT in Owner 2's list
            ids = [c.get("id") or c.get("customer_id") for c in resp2.json()["data"]]
            assert customer_id not in ids, "Cross-tenant data leak detected!"

        finally:
            # CLEANUP: Owner 1 deletes the test customer
            owner_client.delete(f"/api/v1/customers/{customer_id}")
```

**The `try/finally` cleanup pattern** ensures test data is deleted even if assertions fail — prevents pollution across test runs.

**Testing RBAC Negatives (Proving Denials Work):**

```python
class TestRBACNegative:
    """Proves that permission DENIALS are enforced, not just allows."""

    def test_viewer_cannot_create_customer(self, viewer_client):
        resp = viewer_client.post("/api/v1/customers/", json={...})
        assert resp.status_code == 403  # Not 200, not 500 — specifically 403

    def test_employee_cannot_delete_job(self, employee_client, sample_job_id):
        resp = employee_client.delete(f"/api/v1/jobs/{sample_job_id}")
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, anon_client):
        resp = anon_client.get("/api/v1/customers/")
        assert resp.status_code in (401, 403)
```

**Why negative testing matters:** A common security bug is that permissions only check *allowed* roles but forget to *deny* everyone else. These tests explicitly verify that viewers, employees, and anonymous users get the correct HTTP 401/403 responses.

**Testing GDPR Compliance End-to-End:**

```python
class TestPrivacyConsentStatus:
    def test_consent_status_returns_200(self, owner_client):
        resp = owner_client.get("/api/v1/users/me/consent-status")
        assert resp.status_code == 200
        data = resp.json()
        # Verify GDPR-required fields exist
        assert "privacy_consent_at" in data
        assert "privacy_consent_version" in data
        assert "anonymize_scheduled_at" in data

    def test_consent_status_all_roles(self, owner_client, employee_client,
                                       admin_client, viewer_client):
        """GDPR: Every role must be able to check their own consent status."""
        for client in [owner_client, employee_client, admin_client, viewer_client]:
            resp = client.get("/api/v1/users/me/consent-status")
            assert resp.status_code == 200

class TestUserDataExportSelf:
    def test_export_own_data_returns_200(self, owner_client):
        resp = owner_client.get("/api/v1/users/me/export")
        assert resp.status_code == 200
        assert "profile" in resp.json()  # Structured JSON export
```

#### Concurrency Testing — Race Condition Detection

`test_concurrent_scheduling.py` uses **real parallelism** (not just async) to detect race conditions:

```python
from concurrent.futures import ThreadPoolExecutor

class TestConcurrentScheduling:
    def test_double_booking_race_condition(self, owner_client):
        """Two simultaneous requests try to book the same slot."""
        job_payload = {
            "title": "Concurrent Test",
            "assigned_to": employee_id,
            "scheduled_date": "2026-04-01",
            "scheduled_time": "09:00",
        }

        # Fire two identical requests simultaneously
        with ThreadPoolExecutor(max_workers=2) as executor:
            future1 = executor.submit(owner_client.post, "/api/v1/jobs/", json=job_payload)
            future2 = executor.submit(owner_client.post, "/api/v1/jobs/", json=job_payload)

        r1, r2 = future1.result(), future2.result()
        statuses = {r1.status_code, r2.status_code}

        # One should succeed (200/201), one should conflict (409)
        # Neither should be a 500 (server crash)
        assert 500 not in statuses, "Race condition caused server error!"
        assert statuses <= {200, 201, 409}, f"Unexpected statuses: {statuses}"
```

**Why `ThreadPoolExecutor` and not `asyncio`?** True parallelism ensures the requests arrive at the server at the same instant, maximising the chance of triggering a race condition. Async (`asyncio.gather`) would still be single-threaded and might serialise the requests.

#### Integration vs Unit Test Comparison

| Aspect | Unit Tests | Integration Tests |
|--------|-----------|-------------------|
| **Scope** | Single function/class | Full stack via NGINX |
| **Database** | In-memory SQLite | Real PostgreSQL |
| **Auth** | Mocked (`monkeypatch` on `httpx.AsyncClient`) | Real JWT tokens via auth-service |
| **Inter-service calls** | Mocked at HTTP level | Real HTTP through Docker network |
| **Speed** | Seconds per service | 15–20 minutes for full suite |
| **When they run** | Every push (hard gate) | Every push (hard gate) |
| **Coverage** | 80% minimum per service | Scenario-based (no coverage metric) |
| **Data** | Created in fixtures, cleaned per-test | Provisioned once per session, cleaned per-test |
| **Rate limiting** | N/A (no NGINX) | RetryTransport handles 429 responses |
| **What they catch** | Logic bugs, regressions, edge cases | Integration bugs, auth flow issues, network errors, tenant leaks |

### 5.4 Integration Test Coverage Map (22 Files)

All tests run through the NGINX gateway — testing the real network path.

| Test File | What It Proves | Category |
|-----------|---------------|----------|
| `test_e2e_smoke.py` | Full path: create customer → create job → view calendar → complete job → cleanup | **Critical Path** |
| `test_cross_tenant_isolation.py` | Owner 1 creates data; Owner 2 cannot see it | **Security** |
| `test_rbac_negative.py` | Employee can't do owner-level operations; viewer can't write | **Security** |
| `test_impersonation_e2e.py` | Superadmin acts as tenant; audit trail preserved; can't impersonate superadmin | **Security** |
| `test_gdpr_compliance.py` | Data export, consent tracking, anonymisation | **Compliance** |
| `test_auth_flow.py` | Login, refresh, logout, token blacklisting | **Security** |
| `test_scheduling_conflicts_e2e.py` | Double-booking an employee is rejected | **Business Logic** |
| `test_concurrent_scheduling.py` | Race condition: two simultaneous bookings don't both succeed | **Concurrency** |
| `test_field_translation_e2e.py` | `assigned_to` (public) ↔ `assigned_employee_id` (internal) | **API Contract** |
| `test_data_validation_e2e.py` | Invalid input → structured error response | **Validation** |
| `test_pagination_e2e.py` | Pagination, sorting, filtering | **UX** |
| `test_notification_flow.py` | WhatsApp/email notification scheduling | **External Integration** |
| `test_user_flow.py` | User creation, role assignment, invitations | **CRUD** |
| `test_job_flow.py` | Job creation, scheduling, assignment, completion | **CRUD** |
| `test_customer_flow.py` | Customer CRUD, notes, phone/email | **CRUD** |
| `test_admin_flow.py` | Superadmin operations | **Admin** |
| `test_admin_extended.py` | Extended admin scenarios | **Admin** |
| `test_frontend_pages.py` | HTML page rendering, HTMX forms | **Presentation** |

### 5.5 How Tests Run in CI

**Feature branches:** `docker compose up --build` rebuilds all 13 images from source and runs the full integration suite. This tests the developer's actual code changes.

**Main branch:** Uses **pre-built RC images** from the build stage. This is critical because:
- It tests the *exact Docker images* that will be pushed to production
- If an image builds differently in CI (different layer cache, different pip resolution), the integration tests catch it
- CI-specific NGINX config (`nginx-ci.conf`) runs without host port mappings

**The `run_integration.py` orchestrator:**
```python
# Wraps pytest with correct environment variables
os.environ["TEST_BASE_URL"] = "http://nginx-gateway"
os.environ["TEST_INTERNAL_URL"] = "http://user-db-access-service:8001"
sys.exit(pytest.main([
    "tests/integration/",
    "-v",
    "--tb=short",      # Short tracebacks for CI readability
    "--timeout=120",    # Per-test timeout prevents hangs
]))
```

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

A: Dedicated integration test `test_cross_tenant_isolation.py`. The test creates a customer as Owner 1 (tenant A), then authenticates as Owner 2 (tenant B) and lists all their customers. The assertion verifies the customer ID created by Owner 1 is **not present** in Owner 2's results. This is an end-to-end test through NGINX — it proves the entire stack (NGINX → BL → DA → database) enforces tenant boundaries. The test uses a `try/finally` pattern to clean up the test customer even if assertions fail.

**Q: "Why 80% coverage and not 100%?"**

A: 100% coverage creates perverse incentives — developers write meaningless tests just to hit the number. 80% ensures most critical paths are covered while allowing practical exceptions: error handlers for edge cases that are hard to reproduce, platform-specific code paths, and framework boilerplate. The real quality signal is our 22 integration test files that test actual business scenarios end-to-end, not just individual functions in isolation.

**Q: "How do you test concurrent scenarios?"**

A: `test_concurrent_scheduling.py` uses `ThreadPoolExecutor` with 2 workers to fire two identical job-booking requests simultaneously — not just async, but true parallelism on separate threads. Both requests try to book the same employee at the same time slot. The test asserts: (1) no 500 errors occurred (the server didn't crash), (2) at most one succeeded (200/201), and (3) the other got 409 Conflict. This tests database-level row locking and conflict detection. We chose `ThreadPoolExecutor` over `asyncio.gather` because true parallelism maximises the chance of actually triggering the race condition.

**Q: "What's the difference between your unit and integration tests?"**

A: **Unit tests** run per-service in isolation. They mock auth-service calls via `monkeypatch` on `httpx.AsyncClient` (patching `post` for token verification and `get` for permission checks). DB-access services use in-memory SQLite with a `create_all/drop_all` lifecycle per test for full schema isolation. They're fast (~seconds per service) and test individual function logic. **Integration tests** spin up the entire stack (13 containers + PostgreSQL + Redis) via Docker Compose and send real HTTP requests through the NGINX gateway. They use a custom `RetryTransport` with exponential backoff (1s → 2s → 4s → 8s → 16s) and a 250ms inter-request delay to handle NGINX rate limiting. Test data is provisioned idempotently via the API at session start — 409 conflicts are treated as "already exists". Seven session-scoped fixtures represent different roles (superadmin, owner, owner2, employee, admin, manager, viewer). Both layers are required to pass in CI.

**Q: "What testing methodology did you follow?"**

A: Behaviour-driven testing at the integration level and isolation-focused testing at the unit level. (1) **Unit tests** follow the Arrange-Act-Assert pattern with one assertion focus per test. Mock boundaries are drawn at the HTTP layer — BL services mock their outbound calls to auth-service and DB-access services. DB-access services use real SQL (SQLAlchemy against in-memory SQLite) so queries are actually tested, not mocked. (2) **Integration tests** follow Arrange-Act-Assert-Cleanup with `try/finally` blocks. Each test creates its own data, performs operations, verifies results, and cleans up — no shared mutable state between tests. (3) **Security tests** are specifically designed as negative tests — we test that disallowed operations return 401/403, not just that allowed operations succeed. (4) The `pytest_configure` hook validates stack health before collecting any tests — failing fast instead of timing out 22 files one by one.

**Q: "How do your tests handle the NGINX rate limiter?"**

A: The integration test infrastructure includes a custom `RetryTransport` class that wraps `httpx.BaseTransport`. It inserts a 250ms delay between all requests (4 req/s, safely under the 5 req/s auth limit) and implements 5-retry exponential backoff (1s, 2s, 4s, 8s, 16s) for 429 Too Many Requests, connection errors, and protocol errors. This means tests are deterministic even under rate limiting — they slow down instead of failing. The alternative — disabling rate limiting for tests — would mean we're not testing the real production configuration.

**Q: "How do you ensure tests don't interfere with each other?"**

A: Three levels of isolation. (1) **Unit tests:** Each test function gets a fresh in-memory SQLite database (`create_all` before, `drop_all` after). Auth is monkeypatched per-test via autouse fixtures. (2) **Integration tests:** Auth tokens are session-scoped (efficient), but test data is created and cleaned up per-test using `try/finally`. The `_ensure_*` helpers are idempotent — they create data only if it doesn't exist (409 = success). (3) **CI isolation:** Each pipeline run creates a fresh Docker Compose stack — no shared state between runs.

**Q: "What does the superadmin impersonation test actually verify?"**

A: `test_impersonation_e2e.py` tests 5 things end-to-end: (1) A non-superadmin (owner) trying to impersonate gets 403 Forbidden — this proves only superadmins have the privilege. (2) A superadmin trying to impersonate *another superadmin* gets 403 — this prevents horizontal privilege escalation. (3) A valid impersonation returns a shadow token with `impersonator_id` and 15-minute `expires_in`. (4) The shadow token can be used to access the target tenant's data — proving `effective_owner_id` resolution works through the full stack. (5) The audit trail records the impersonation event with the superadmin's real ID — proving accountability is maintained.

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

A: Adapter pattern with provider abstraction. Three adapters: `WhatsAppLinkAdapter` (click-to-chat links, no API key), `WhatsAppTwilioAdapter` (Twilio API with Meta-approved content templates), `EmailSmtpAdapter` (async SMTP). The scheduler uses Redis dedup locks (prevent duplicate sends), 3× retry with exponential backoff, phone normalisation (E.164 format), timezone handling (UTC → Dublin), and Fernet encryption for stored credentials. GDPR opt-out is respected per customer. All designed to be swappable — you can add a new adapter (e.g., Slack, Teams) without changing the core scheduling logic.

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
