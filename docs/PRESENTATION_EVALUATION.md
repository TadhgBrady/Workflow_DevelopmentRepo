# Project Evaluation — Presentation Preparation Guide

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Architecture Deep Dive](#2-architecture-deep-dive)
3. [Security Analysis](#3-security-analysis)
4. [Database Protection & Data Integrity](#4-database-protection--data-integrity)
5. [Kubernetes & Deployment Manifests](#5-kubernetes--deployment-manifests)
6. [Infrastructure as Code (Terraform)](#6-infrastructure-as-code-terraform)
7. [CI/CD Pipeline](#7-cicd-pipeline)
8. [Testing Strategy](#8-testing-strategy)
9. [Frontend Architecture](#9-frontend-architecture)
10. [Cost Optimisation](#10-cost-optimisation)
11. [Likely Lecturer Questions & Answers](#11-likely-lecturer-questions--answers)
12. [Identified Gaps & Honest Weaknesses](#12-identified-gaps--honest-weaknesses)
13. [Talking Points & Highlights](#13-talking-points--highlights)

---

## 1. Executive Summary

This project is a **multi-tenant workflow/CRM platform** built for service businesses (plumbers, electricians, etc.). It spans **three repositories** with clear separation of concerns:

| Repository | Purpose | Key Tech |
|-----------|---------|----------|
| **Development Repo** | Application source code (12 microservices) | Python 3.11, FastAPI, PostgreSQL 15, Redis, HTMX |
| **Deployment Repo** | Kubernetes manifests, Helm charts, Kustomize overlays, CD pipeline | Kubernetes, Helm, Kustomize, ArgoCD |
| **Infrastructure Repo** | Cloud infrastructure provisioning | Terraform, AWS EKS, RDS, ElastiCache, OPA policies |

**Scale:** 12 Docker services, 778 tests (612 unit + 166 integration), 25 Kubernetes manifests, 5 Terraform modules, 4 OPA policies, 3 environment overlays.

---

## 2. Architecture Deep Dive

### 2.1 Microservices Topology

```
Browser
  │
  └──► NGINX Gateway (rate limiting, security headers, routing)
         │
         ├──► Frontend Service (Jinja2 + HTMX + Alpine.js)
         │
         ├──► Auth Service (JWT issue/verify, token blacklist)
         │
         ├──► Business Logic Layer
         │      ├── User BL Service
         │      ├── Job BL Service
         │      ├── Customer BL Service
         │      └── Admin BL Service
         │
         └──► (BLOCKED by NGINX)
                Data Access Layer
                   ├── User DB Access Service
                   ├── Customer DB Access Service
                   └── Job DB Access Service
                          │
                          ├──► PostgreSQL 15
                          └──► Redis (6 logical databases)
```

### 2.2 Layered Responsibility Model

| Layer | Responsibility | Auth? | Direct DB? |
|-------|---------------|-------|-----------|
| **NGINX Gateway** | Rate limiting, security headers, route blocking, compression | No | No |
| **Frontend** | Server-rendered HTML, API proxy, cookie management | Forwards tokens | No |
| **Auth Service** | JWT creation, verification, refresh, blacklist | Issues tokens | Via DB-access |
| **Business Logic** | Input validation, tenant isolation, data enrichment, caching | Verifies every request via auth-service | No — calls DB-access |
| **Data Access** | Pure CRUD, parameterised queries | None (internal-only) | Yes (SQLAlchemy ORM) |

**Why this matters:** The BL-to-DB separation means even if a BL service is compromised, the attacker still cannot run arbitrary SQL — they can only call pre-defined CRUD endpoints. The DB-access layer is blocked from external access by NGINX returning 403 on `/api/v1/internal/*`.

### 2.3 Key Architectural Decisions

| Decision | Rationale | Trade-off |
|----------|-----------|-----------|
| **Separate BL and DB-access layers** | Defence in depth — BL compromise doesn't give raw DB access | Extra HTTP hop per request (~2-5ms) |
| **JWT + Redis blacklist (not sessions)** | Stateless auth scales horizontally; blacklist enables instant revocation | Requires Redis availability for revocation |
| **HTMX + Jinja2 (not React SPA)** | No build step, SSR out of the box, progressive enhancement | Less client-side interactivity than full SPA |
| **One gateway (NGINX) not service mesh** | Simpler to operate, sufficient for this scale | No mTLS between services |
| **Shared library (services/shared/)** | DRY — auth, DB, caching, audit code shared across all services | Tight coupling if shared code changes |
| **Three repos (dev/deploy/infra)** | Separation of concerns, independent lifecycles, different access controls | Coordination overhead for cross-cutting changes |
| **Async everything (FastAPI + asyncpg + httpx)** | Non-blocking I/O for high concurrency on few resources | Async debugging is harder |

---

## 3. Security Analysis

### 3.1 Authentication

| Aspect | Implementation | Strength |
|--------|---------------|----------|
| **Password hashing** | bcrypt (via passlib) | Industry standard, adaptive cost factor |
| **Token type** | JWT (HS256) with `jti` claim | Supports blacklist-based revocation |
| **Access token TTL** | 30 minutes | Short-lived — limits exposure window |
| **Refresh token TTL** | 7 days, stored hashed in DB | Can be revoked server-side |
| **Token storage (browser)** | HTTP-only cookies (`wp_access_token`, `wp_refresh_token`) | Mitigates XSS token theft |
| **Token blacklist** | Redis set of revoked `jti` values | Instant logout, checked on every verify call |
| **Impersonation** | Superadmin only, 15-min expiry, full audit trail, separate `acting_as` claim | Time-bound with traceability |

**Potential question:** *"Why HS256 and not RS256?"*
**Answer:** HS256 uses a shared secret known only to the auth-service. Since only the auth-service issues and verifies tokens (BL services call `POST /auth/verify` rather than verifying locally), asymmetric signing isn't needed. This simplifies key management. If services verified tokens locally, RS256 would be preferable for public-key distribution.

### 3.2 Authorisation

**5-tier RBAC hierarchy:**

| Role | Level | Capabilities |
|------|-------|-------------|
| `superadmin` | 100 | Platform-wide: impersonate, manage orgs, view all tenants |
| `owner` | 80 | Full control over own business data, invite employees |
| `admin` | 60 | Manage users, jobs within tenant |
| `manager` | 40 | Schedule and assign jobs |
| `employee` | 20 | View/update own assignments |
| `viewer` | 10 | Read-only access |

**Enforcement mechanism:** `require_role()` decorator checks numeric level — a user with level 40 automatically gets access to endpoints requiring level 20. The superadmin (100) bypasses all tenant checks.

### 3.3 Multi-Tenancy & Data Isolation

- **Tenant key**: `owner_id` is embedded in every JWT and stamped on every database record
- **Enforcement**: `verify_tenant_access()` called before every data return — compares resource `owner_id` to JWT `owner_id`
- **Superadmin exception**: `owner_id=NULL`, can access any tenant
- **Dedicated integration test**: `test_cross_tenant_isolation.py` — 166 E2E tests verify tenant boundaries
- **Negative RBAC tests**: `test_rbac_negative.py` — confirms employees cannot access owner-level endpoints

### 3.4 Input Validation & Injection Prevention

| Attack Vector | Mitigation |
|--------------|------------|
| **SQL Injection** | SQLAlchemy ORM with parameterised queries — no raw SQL concatenation |
| **XSS** | Jinja2 auto-escaping, CSP header via NGINX, HTMX `hx-swap` (DOM, not innerHTML) |
| **CSRF** | JWT Bearer auth (not cookie-based auth for API calls) — CSRF token not needed for API |
| **Clickjacking** | `X-Frame-Options: DENY` via NGINX |
| **MIME sniffing** | `X-Content-Type-Options: nosniff` via NGINX |
| **Password brute force** | Rate limiting: 5 req/s NGINX + 5/min SlowAPI on login endpoint |
| **Session fixation** | Stateless JWT — no server sessions to fixate |
| **Open redirect** | Server-side routing (Jinja2 templates), no user-controlled redirect URLs in auth flow |

### 3.5 Secrets Management

| Secret | Where Stored | How Accessed | Rotation |
|--------|-------------|-------------|----------|
| `SECRET_KEY` (JWT signing) | Environment variable / `.env` | `os.environ` via Pydantic Settings | Manual rotation |
| `DATABASE_URL` | Environment variable | Injected at container startup | Via K8s Secret or env |
| `REDIS_URL` | Environment variable | Injected at container startup | Via K8s Secret or env |
| Twilio auth token | Encrypted in `platform_settings` table (Fernet) | Decrypted at runtime via `NOTIFICATION_ENCRYPTION_KEY` | Manual |
| SMTP password | Encrypted in `platform_settings` table (Fernet) | Decrypted at runtime | Manual |
| RDS credentials (infra) | `TF_VAR_rds_username/password` | Never in code, CI/CD variable | Manual |

### 3.6 Security Headers (NGINX)

```
Strict-Transport-Security: max-age=31536000; includeSubDomains
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' cdn.jsdelivr.net unpkg.com; style-src 'self' 'unsafe-inline' cdn.jsdelivr.net
Referrer-Policy: strict-origin
```

### 3.7 Rate Limiting (Two Layers)

| Layer | Scope | Limits |
|-------|-------|--------|
| **NGINX** | Per-IP | Auth: 5 req/s, General API: 30 req/s, Connections: 100 concurrent |
| **Auth Service (SlowAPI)** | Per-endpoint | Login: 5/min, Refresh: 30/min, Verify: 100/min |

Custom JSON error response on 429, not just connection drops.

### 3.8 Network Security

| Boundary | Protection |
|----------|-----------|
| **Internet → Cluster** | ALB + Ingress with TLS (Let's Encrypt), NGINX rate limits |
| **NGINX → Services** | Internal ClusterIP only, DB-access routes blocked (403) |
| **EKS Nodes** | Private subnets, NAT gateway for outbound only |
| **RDS / Redis** | Private subnets, security groups restricted to EKS cluster SG only |
| **Terraform State** | S3 bucket with AES-256, versioning, all public access blocked, DynamoDB lock |

### 3.9 Kubernetes RBAC

10 service accounts with **least-privilege, read-only** roles:
- No service account has CREATE/UPDATE/DELETE/PATCH verbs
- Auth service can only read `auth-secrets` and `auth-config`
- DB-access services can only read `db-credentials` and `db-config`
- Frontend can only read `frontend-config`
- NGINX can only GET/LIST/WATCH services and configmaps (service discovery)

### 3.10 Encryption at Rest

| Resource | Encryption | Key Management |
|----------|-----------|----------------|
| EKS etcd (K8s Secrets) | KMS-encrypted with automatic key rotation | AWS KMS |
| RDS PostgreSQL storage | AES-256 | AWS-managed key |
| ElastiCache Redis | AES-256 at-rest | AWS-managed key |
| S3 Terraform state | AES-256 server-side | AWS S3-managed key |
| Notification API tokens | Fernet symmetric encryption | `NOTIFICATION_ENCRYPTION_KEY` env var |

---

## 4. Database Protection & Data Integrity

### 4.1 Infrastructure-Level Protection

- **Private subnet placement**: RDS has zero internet exposure — only reachable from EKS cluster security group on port 5432
- **Encrypted storage**: AES-256 at rest
- **Automated backups**: RDS provides automatic daily backups with point-in-time recovery
- **Separate databases**: `crm_calendar_staging` and `crm_calendar_prod` on same instance — logical isolation

### 4.2 Application-Level Protection

| Protection | How |
|-----------|-----|
| **SQL injection prevention** | SQLAlchemy ORM (parameterised queries exclusively) — no raw SQL |
| **Connection pooling** | SQLAlchemy async session factory with connection recycling |
| **Timeouts** | 10-second timeout on all inter-service HTTP calls |
| **Tenant isolation** | Every query filtered by `owner_id` from JWT — enforced in BL layer |
| **Audit logging** | Immutable `audit_log` table — fire-and-forget writes on every state change |
| **Schema migrations** | Alembic version-controlled migrations — run via init-container before app starts |
| **Idempotent migrations** | Safe to re-run; include rollback logic |

### 4.3 Schema Design

- **12 tables** with automatic `created_at`/`updated_at` timestamps
- **Audit triggers** for change tracking
- **Foreign key constraints** for referential integrity
- **`owner_id`** stamped on every tenant-scoped table
- **Hashed refresh tokens** — not stored in plaintext

### 4.4 Redis Protection

- **6 logical databases** with separation: DB0 (auth blacklist), DB1-4 (BL caches), DB5 (maps), DB6 (notifications)
- **128 MB max memory** with LRU eviction (allkeys-lru)
- **ElastiCache**: Private subnet, AES-256 at-rest, restricted to EKS security group on port 6379
- **Cache invalidation**: Pattern-based deletion on writes — prevents stale data

---

## 5. Kubernetes & Deployment Manifests

### 5.1 Manifest Structure

**25 base resources** managed via Kustomize:
- 10 Deployments (one per service)
- 10 Services (ClusterIP, NGINX upgraded to LoadBalancer in staging/prod)
- 1 NGINX ConfigMap (gateway routing rules)
- 1 Ingress (TLS via cert-manager)
- 1 RBAC manifest (10 service accounts, 10 roles, 10 role bindings)
- 1 Cert Issuers manifest (Let's Encrypt staging + prod)

### 5.2 Environment Promotion (Kustomize Overlays)

| Aspect | Dev | Staging | Production |
|--------|-----|---------|-----------|
| **Namespace** | `year4-project-dev` | `year4-project-staging` | `year4-project` |
| **Replicas** | 1 | 2 | 3 |
| **Name prefix** | `dev-` | `staging-` | `prod-` |
| **NGINX type** | ClusterIP | LoadBalancer | LoadBalancer |
| **Resource limits** | Reduced (100m/128Mi) | Standard (250m/256Mi) | Increased (1Gi/1CPU for auth + NGINX) |
| **Image pull** | Always | Latest tagged | SHA-pinned |

### 5.3 Helm Chart Values

| Parameter | Dev | Staging | Prod |
|-----------|-----|---------|------|
| **Replicas** | 1 | 2 | 3 |
| **LOG_LEVEL** | DEBUG | INFO | WARN |
| **Autoscaling** | Disabled | 2-5 pods | 3-10 pods |
| **CPU request/limit** | 100m/200m | 250m/500m | 500m/1000m |
| **Memory request/limit** | 128Mi/256Mi | 256Mi/512Mi | 512Mi/1Gi |
| **PodDisruptionBudget** | N/A | N/A | minAvailable: 2 |

### 5.4 Health Checks on Every Service

- **Liveness probe**: `GET /health` every 10s, 30s initial delay, 3 failures to restart
- **Readiness probe**: `GET /health` or `GET /ready`, 5s initial delay
- **Graceful shutdown**: 30s termination grace period

### 5.5 TLS & Certificate Management

- **cert-manager** with Let's Encrypt HTTP-01 challenge
- **Two ClusterIssuers**: `letsencrypt-staging` (testing) and `letsencrypt-prod` (real certs)
- **Ingress annotation**: `cert-manager.io/cluster-issuer: letsencrypt-prod` for auto-issuance
- **Forced HTTPS**: `nginx.ingress.kubernetes.io/ssl-redirect: "true"`

---

## 6. Infrastructure as Code (Terraform)

### 6.1 Module Architecture

```
terraform/main.tf (root orchestrator)
    │
    ├── modules/vpc     → VPC (10.0.0.0/16), 2 public + 2 private subnets, NAT, IGW
    ├── modules/eks     → EKS cluster, managed node group, KMS, OIDC, addons
    ├── modules/rds     → PostgreSQL instance, subnet group, SG (EKS-only)
    ├── modules/elasticache → Redis single-node, at-rest encryption, SG (EKS-only)
    └── modules/iam     → Cluster role, node role, IRSA for ALB controller
```

### 6.2 State Management

- **Remote backend**: S3 bucket (`yr4-project-tf-state`) with versioning + AES-256 encryption
- **State locking**: DynamoDB table (`yr4-project-terraform-locks`) — prevents concurrent applies
- **Separate state files**: Root, staging, and production have isolated state — prevents cross-environment damage
- **Bootstrap module**: One-time setup for S3 + DynamoDB (chicken-and-egg solved)

### 6.3 Policy as Code (OPA/Conftest)

Four `.rego` policies enforced at `terraform plan` time:

| Policy | What It Prevents |
|--------|-----------------|
| `cost.rego` | Expensive instance types (only t3.micro–t3.large allowed), max 50GB storage, no Multi-AZ |
| `encryption.rego` | Unencrypted RDS storage, unencrypted Redis at-rest |
| `network.rego` | Public RDS, SSH 0.0.0.0/0, database ports from internet |
| `tagging.rego` | Missing Project, ManagedBy, or Environment tags |

**Key point:** These are validated before infrastructure is created — shift-left security.

### 6.4 Infrastructure Testing (4 Layers)

1. **Terraform native tests** (`terraform test`) — validate default values, scaling configs, instance types
2. **TFLint** — catch invalid AWS resources, deprecated attributes
3. **Trivy** — CIS AWS Foundations Benchmark compliance
4. **OPA/Conftest** — custom cost, encryption, network, tagging policies

Run all: `make test-all`

---

## 7. CI/CD Pipeline

### 7.1 CI Pipeline (Dev Repo — GitLab CI)

```
lint ──► unit-test (7 parallel) ──► build-scan ──► integration-test ──► deploy
  │            │                         │               │
  │            │                         │               └── 166 E2E tests
  │            │                         └── Trivy image scan
  │            └── 612 unit tests per service
  └── Ruff + Bandit + mypy
```

| Stage | Tool | Purpose |
|-------|------|---------|
| **lint** | Ruff (replaces black+isort+flake8) | Style, imports, formatting |
| **lint** | Bandit | Security static analysis (SQL injection, hardcoded secrets, unsafe crypto) |
| **lint** | mypy | Type checking |
| **unit-test** | pytest (7 parallel jobs) | Per-service isolation |
| **build-scan** | docker buildx + Trivy | Build images, scan for CVEs |
| **integration-test** | docker-compose + pytest | Full-stack 166 E2E tests through NGINX |
| **deploy** | Manual trigger → CD repo | Triggers deployment pipeline |

### 7.2 CD Pipeline (Deployment Repo — 8 Stages)

```
Validate → Update Tags → Deploy Staging → Staging Tests → Manual Gate → Deploy Prod → Prod Tests → Notify
```

| Stage | Gate Type | Details |
|-------|----------|---------|
| **Validate** | Hard | kubeconform + terraform validate + helm template (3 parallel) |
| **Update Tags** | Auto | Patches `kustomization.yaml` with new image SHA |
| **Deploy Staging** | Auto | ArgoCD force-sync to staging namespace |
| **Smoke Tests** | Hard gate | HTTP 200 on all 10 `/health` endpoints |
| **E2E Tests** | Soft (TODO) | Playwright browser tests (planned, not yet implemented) |
| **Load Tests** | Soft (TODO) | k6 performance tests (planned, not yet implemented) |
| **Manual Promote** | Manual gate | Human approval required |
| **Deploy Prod** | Auto | ArgoCD canary rollout: 10% → 30% → 60% → 100% |
| **Prod Smoke** | Hard gate | Final validation |

### 7.3 ArgoCD Canary Rollout Strategy

| Environment | Progression | Pause Between | Auto-Rollback |
|------------|-------------|---------------|---------------|
| **Staging** | 10% → 50% → 100% | None (fast) | On 5xx > 5% or pod restarts > 2 |
| **Production** | 10% → 30% → 60% → 100% | 2 minutes each step | On 5xx > 5% or pod restarts > 2 |

### 7.4 SonarCloud Integration

- Organisation: `workflow-platform`
- Coverage from Cobertura XML (all services)
- Quality gate: >70% coverage, code duplication check
- Exclusions: test files, static assets, templates

---

## 8. Testing Strategy

### 8.1 Test Pyramid

| Level | Count | Scope | Infrastructure |
|-------|-------|-------|---------------|
| **Unit tests** | 612 | Per-service, mocked dependencies | pytest, in-process |
| **Integration tests** | 166 | Full stack through NGINX gateway | docker-compose, real DB + Redis |
| **Infrastructure tests** | 4 layers | Terraform modules, policies | terraform test, TFLint, Trivy, OPA |
| **Smoke tests (CD)** | 10 endpoints | Health checks in K8s | kubectl + curl in pipeline |
| **E2E (planned)** | TODO | Browser-based via Playwright | Headless Chrome |
| **Load (planned)** | TODO | k6 performance | k6 with VU scenarios |

### 8.2 Notable Integration Test Coverage

| Test File | What It Verifies |
|-----------|-----------------|
| `test_cross_tenant_isolation.py` | Tenant A cannot see Tenant B's data |
| `test_rbac_negative.py` | Employees get 403 on owner-level endpoints |
| `test_impersonation_e2e.py` | Superadmin impersonation works + audit trail |
| `test_scheduling_conflicts_e2e.py` | Double-booking detection |
| `test_auth_flow.py` | Login, refresh, logout, blacklist |
| `test_notification_flow.py` | Email/WhatsApp send + delivery tracking |

### 8.3 Test Infrastructure

- **RetryTransport**: Custom HTTPX transport with exponential backoff — handles transient failures and rate-limit retries
- **Session-scoped fixtures**: HTTP clients reused across tests, different role-based logins
- **Idempotent provisioning**: Test data created via API, safe to re-run
- **Coverage**: Cobertura XML per service, pushed to SonarCloud

---

## 9. Frontend Architecture

### 9.1 Technology Choice

| Tech | Role | Why Chosen |
|------|------|-----------|
| **Jinja2** | Server-side templates | No build step, SSR by default, fast initial page load |
| **HTMX** | Partial page updates | Progressive enhancement, no JS framework needed |
| **Alpine.js** | Client-side state | Modals, sidebars, form state without React/Vue overhead |
| **Tailwind CSS** | Styling | Utility-first, loaded from CDN (no build step) |

### 9.2 Key Features

- **Calendar** with month/week/day views — HTMX swaps calendar content on view change
- **Job queue** — unscheduled jobs in sidebar, drag-drop to calendar via Alpine state
- **Real-time** — HTMX polls `/api/jobs/status` every 5 seconds for conflict detection
- **Modals** — Alpine.js `x-show` for create/edit forms, `authFetch()` for API calls
- **API proxy** — Frontend proxies all `/api/*` to BL services, maintaining token forwarding

### 9.3 Auth Flow (Browser Side)

```
1. User submits login form → POST /api/v1/auth/login
2. Server sets HTTP-only cookies (wp_access_token, wp_refresh_token)
3. JS stores token in localStorage for authFetch() interceptor
4. Every API call: authFetch() attaches Bearer header
5. On 401: auto-refresh via /api/auth/refresh, retry original request
6. On refresh failure: redirect to /login
```

---

## 10. Cost Optimisation

### 10.1 Infrastructure Cost Breakdown (Monthly, 24/7)

| Resource | Cost | Notes |
|----------|------|-------|
| EKS control plane | $73 | Fixed cost, always running |
| 2× t3.medium nodes | $60 | Can scale to 0 when idle |
| RDS db.t3.micro | $30 | Shared staging+prod |
| ElastiCache cache.t3.micro | $20 | Shared staging+prod |
| NAT gateway + data | $37 | Fixed overhead |
| **Total** | **~$225/month** | |

### 10.2 Optimisation Strategies

| Strategy | Savings | How |
|----------|---------|-----|
| **Scale nodes to 0** | $60/month | Makefile: `make scale-down`, CD pipeline scales up only for deployment |
| **Shared RDS/Redis** | ~$50/month | Single instance, logical databases per environment |
| **Single-AZ RDS** | ~$30/month | No Multi-AZ replication (acceptable for college demo) |
| **t3 burstable instances** | ~50% vs m5 | Microservices have bursty workloads |
| **Ephemeral staging** | Variable | Created during CD, destroyed after tests pass |
| **OPA cost policies** | Prevention | Block expensive resources before they're created |

---

## 11. Likely Lecturer Questions & Answers

### Architecture & Design

**Q1: "Why microservices instead of a monolith for a college project?"**
> The microservices architecture was chosen deliberately for three reasons: (1) to demonstrate enterprise patterns like service isolation and independent deployment, (2) the layered BL/DB-access split provides genuine defence-in-depth security, and (3) each service can be developed and tested independently with isolated failure domains. The shared library (`services/shared/`) mitigates the main overhead — we get deployment independence without code duplication.

**Q2: "Why separate the Business Logic and DB-Access layers? Isn't that over-engineering?"**
> It's a deliberate security decision, not just an architectural one. The DB-access layer only exposes pre-defined CRUD operations — no complex queries, no joins, no business logic. NGINX blocks all `/api/v1/internal/*` routes from external access. If an attacker compromises a BL service, they can only call existing CRUD endpoints — they cannot run arbitrary SQL. This is the Principle of Least Privilege applied at the service level.

**Q3: "How do services communicate? What happens if a service goes down?"**
> All inter-service communication is async HTTP via `httpx.AsyncClient` with 10-second timeouts. If a service is unavailable, callers get a 503 with a clear error message. Health checks (`/health`) are configured on every service with liveness and readiness probes — Kubernetes automatically restarts failed pods and stops routing to unready ones. Redis caching means many reads are served from cache even if a DB-access service is temporarily down.

**Q4: "Why HTMX + Jinja2 instead of React or Vue?"**
> Three reasons: (1) no build step — the frontend deploys instantly without webpack/vite, (2) server-side rendering by default — better for SEO and initial load, and (3) HTMX provides the partial-page-update UX that users expect without the complexity of a full SPA framework. Alpine.js handles the small amount of client state needed (modals, sidebars). This stack was a deliberate trade-off of client-side interactivity for simplicity.

**Q5: "Why three separate repositories?"**
> Separation of concerns with different access controls: (1) the dev repo contains application code — developers push here frequently, (2) the deployment repo contains Kubernetes manifests — changes here trigger cluster deployments, (3) the infra repo contains Terraform — changes here modify AWS resources. A developer shouldn't be able to accidentally modify production Terraform, and infrastructure changes follow a different lifecycle than application code.

### Security

**Q6: "How do you prevent SQL injection?"**
> We use SQLAlchemy ORM exclusively — all database interactions go through parameterised queries. There is no raw SQL concatenation anywhere in the codebase. Additionally, Bandit (security linter) scans the codebase for SQL injection patterns in CI. The DB-access layer adds another boundary: even if a BL service constructs a malicious request, the DB-access service only accepts pre-defined request schemas (Pydantic validation).

**Q7: "How does multi-tenancy work? Can one business see another's data?"**
> Every database record is stamped with an `owner_id` from the JWT. Every BL service call runs `verify_tenant_access()` which compares the resource's `owner_id` to the authenticated user's `owner_id`. If they don't match → 403 Forbidden. We have a dedicated integration test file (`test_cross_tenant_isolation.py`) that creates two separate tenants and verifies they cannot access each other's customers, jobs, or employees.

**Q8: "What happens if someone steals a JWT?"**
> The access token expires in 30 minutes, limiting the exposure window. If we detect compromise, we can instantly blacklist the token's `jti` in Redis — every auth verification call checks the blacklist. Superadmins can revoke all sessions for a user at once. The tokens are stored in HTTP-only cookies (mitigating XSS theft). Refresh tokens are stored hashed in the database and can be individually revoked.

**Q9: "How do you handle the superadmin impersonation — isn't that a security risk?"**
> Impersonation tokens expire in 15 minutes (not 30) and carry both `acting_as` (target) and `impersonator_id` (who initiated it). Every impersonation creates an audit trail entry. Only users with `superadmin` role (level 100) can impersonate. The impersonation is designed for customer support/debugging — the short TTL and full audit logging make it traceable and time-limited.

**Q10: "What about XSS protection?"**
> Multiple layers: (1) Jinja2 auto-escapes all template variables by default, (2) NGINX sets a Content-Security-Policy header restricting script sources, (3) HTMX swaps use DOM manipulation, not `innerHTML`, (4) API responses are JSON (not rendered HTML). The CSP does allow `unsafe-inline` for Alpine.js directives — this is a known trade-off documented in the NGINX config.

**Q11: "How are secrets managed? Are there any hardcoded credentials?"**
> All production secrets are injected via environment variables — never committed to code. Notification API tokens (Twilio, SMTP) are additionally Fernet-encrypted in the database. The demo seed data has hardcoded passwords (`password123`), but these are for development only — they're excluded from production seeds. Bandit scans the codebase for hardcoded secrets in CI, with explicit suppression rules for test files and seed scripts.

### Database

**Q12: "Why one PostgreSQL instance for both environments?"**
> Cost optimisation for a college project — a second RDS instance would add ~$30/month. The environments use separate logical databases (`crm_calendar_staging` and `crm_calendar_prod`) on the same instance, so data is isolated. The trade-off is documented: both environments go down if the instance fails. For a real production system, we'd use separate instances.

**Q13: "How do you handle database migrations?"**
> Alembic (SQLAlchemy's migration tool) manages schema evolution. Migrations run via an init-container (`migration-runner`) that starts before any application service. Each migration is idempotent (safe to re-run) and includes rollback logic. The `depends_on: condition: service_healthy` chain in Docker Compose ensures migrations complete before BL services start.

**Q14: "How do you ensure data integrity across microservices?"**
> Each DB-access service owns its tables and enforces foreign key constraints. The BL layer enriches data by calling multiple DB-access services (e.g., a job response includes customer name and employee name). This is eventually consistent — if a customer is renamed, cached job responses may show the old name until cache expiry (120 seconds). We accept this trade-off for the benefit of service independence.

### Infrastructure

**Q15: "Why EKS over a simpler deployment option like EC2 or ECS?"**
> EKS provides: (1) declarative deployment via YAML manifests (GitOps), (2) built-in health checks with automatic restart, (3) rolling updates and canary deployments via Argo Rollouts, (4) RBAC for service-to-service access control, (5) namespace isolation per environment. For 10+ microservices, the orchestration capabilities justify the complexity. The managed control plane means we don't manage Kubernetes masters.

**Q16: "How do you prevent accidentally destroying production?"**
> Four layers: (1) separate Terraform state files per environment — `terraform destroy` on staging can't touch production, (2) OPA policies prevent dangerous configurations at plan time, (3) DynamoDB state locking prevents concurrent applies, (4) the CD pipeline has a manual approval gate before production deployment.

**Q17: "What's your approach to Infrastructure as Code testing?"**
> Four-layer validation pyramid: (1) `terraform test` validates default values and configurations, (2) TFLint catches invalid AWS resources and deprecated attributes, (3) Trivy scans against CIS AWS Foundations Benchmark, (4) custom OPA/Conftest policies enforce project-specific cost, encryption, network, and tagging requirements. All run via `make test-all`.

### CI/CD

**Q18: "Walk me through what happens when a developer pushes code."**
> Push to dev repo triggers GitLab CI: (1) Ruff lints code style + Bandit checks security + mypy checks types, (2) 612 unit tests run across 7 parallel jobs, (3) Docker images are built and scanned with Trivy for CVEs, (4) full docker-compose stack spins up and 166 integration tests run through NGINX, (5) if main branch and tests pass, SonarCloud quality gate evaluates coverage. Then the CI triggers the CD pipeline in the deployment repo, which validates manifests, deploys to staging, runs smoke tests, waits for manual approval, then canary-deploys to production.

**Q19: "What's your rollback strategy?"**
> ArgoCD Argo Rollouts with automatic rollback: if 5xx error rate exceeds 5% or pod restart count exceeds 2, the rollout automatically reverts to the previous version. For manual rollback, the deployment repo is the source of truth — reverting a Git commit and syncing ArgoCD returns to the previous state (GitOps model).

### Testing

**Q20: "How do you test tenant isolation specifically?"**
> `test_cross_tenant_isolation.py` creates two complete tenants (Owner A and Owner B) via the API, each with their own customers, employees, and jobs. It then verifies: (1) Owner A cannot list Owner B's customers, (2) Owner A cannot access Owner B's job by ID, (3) Owner A cannot update Owner B's employee, (4) the API returns 403 Forbidden for every cross-tenant attempt. This runs as part of the 166 integration tests on every CI build.

**Q21: "778 tests — how confident are you in coverage?"**
> Strong coverage of the happy path and security boundaries. Unit tests cover individual service logic (auth flows, role checks, validation). Integration tests cover cross-service flows (login → create job → verify tenant isolation). The gap is browser-level E2E testing (Playwright) and load testing (k6) — these are planned in the CD pipeline but not yet implemented. SonarCloud enforces >70% coverage as a quality gate.

---

## 12. Identified Gaps & Honest Weaknesses

> **Talk about these proactively in the presentation to show maturity — lecturers respect honesty about trade-offs.**

### Security Gaps

| Gap | Impact | Why It Exists | Mitigation |
|-----|--------|--------------|------------|
| **No NetworkPolicies in K8s** | Any pod can talk to any pod | Not yet implemented | NGINX blocks external access to internal routes; RBAC limits secret access |
| **No mTLS between services** | Inter-service traffic is unencrypted inside cluster | Would need Istio/Linkerd | All traffic stays within private VPC, no public exposure |
| **`unsafe-inline` in CSP** | Allows inline scripts (XSS risk slightly elevated) | Required for Alpine.js directives | Jinja2 auto-escaping mitigates; tokens in HTTP-only cookies |
| **HS256 JWT (shared secret)** | If secret leaks, any party can forge tokens | Simpler key management | Only auth-service needs the secret; BL services verify via HTTP call |
| **Manual secret rotation** | Stale credentials if compromised | AWS Secrets Manager not yet integrated | Documented as "Approach 2" in staging setup guide |
| **Demo passwords in seed data** | `password123` in scripts | For development convenience | Seed script is `.sql` file not deployed to production |

### Architectural Gaps

| Gap | Impact | Why It Exists | Mitigation |
|-----|--------|--------------|------------|
| **No monitoring/logging stack** | Blind to cluster health | Not yet deployed | Health checks + health endpoints exist; CloudWatch available |
| **No pod autoscaling deployed** | Manual scaling required | HPA values defined in Helm but not applied | Helm values ready for `kubectl apply` |
| **Single RDS instance** | Both environments share availability | Cost optimisation | Logical database separation; acceptable for college demo |
| **Single-AZ RDS** | No failover on AZ failure | Cost saving (~$30/month) | Automated backups provide recovery point |
| **Helm charts not fully templated** | Kustomize is the actual deployment tool | Helm used for values organisation | Both approaches documented and available |

### Testing Gaps

| Gap | Impact | Why It Exists | Mitigation |
|-----|--------|--------------|------------|
| **No Playwright E2E tests** | No browser-level testing | Planned, not yet implemented | CD pipeline has stage placeholder with `allow_failure: true` |
| **No k6 load tests** | No performance baselines | Planned, not yet implemented | CD pipeline has stage placeholder |
| **No chaos engineering** | Unknown failure modes | Out of scope for college project | Health checks and restart policies handle basic failures |

### Operational Gaps

| Gap | Impact | Why It Exists | Mitigation |
|-----|--------|--------------|------------|
| **No ArgoCD deployed** | Manual kubectl apply | Not yet set up in cluster | CD plan documents full ArgoCD integration |
| **No external secrets operator** | K8s secrets in etcd (encrypted, but manual) | Not yet integrated | KMS encryption on etcd; manual kubectl create secret |
| **cert-issuers email placeholder** | Let's Encrypt notifications go nowhere | Not configured yet | `your-email@example.com` needs replacement |
| **Ingress hostname: localhost** | Won't work in production | Needs domain | Overlay patch needed for real domain |

---

## 13. Talking Points & Highlights

### What Makes This Project Stand Out

1. **Defence-in-Depth Security**: Not just auth — the entire architecture is layered security: NGINX rate limiting → JWT verification → RBAC role checking → tenant isolation → parameterised SQL. Five layers of protection between an attacker and the data.

2. **778 Tests Including Tenant Isolation**: Dedicated negative tests that verify multi-tenant boundaries, RBAC denials, and cross-tenant data access prevention. This isn't just "does the happy path work?" — it's "does the security actually hold?"

3. **Infrastructure as Code with Policy Enforcement**: Terraform modules aren't just provisioning — OPA policies prevent misconfigurations (public databases, unencrypted storage, expensive instances) before they're created. Shift-left security for infrastructure.

4. **Three-Repo Separation**: Not just "different folders" — genuinely separate repositories with different access controls, lifecycles, and pipelines. A developer pushing application code cannot accidentally modify production infrastructure.

5. **Honest Cost Optimisation**: Scale-to-zero nodes, shared instances, burstable types, ephemeral staging — the project demonstrates awareness of real-world cost constraints. The OPA cost policies prevent runaway spending.

6. **Full CI/CD Pipeline Design**: From linting through unit tests → security scanning → integration tests → manifest validation → canary deployment with automatic rollback. The pipeline is designed end-to-end even where implementation is pending.

7. **Notification System with Encryption**: Not just sending messages — Twilio/SMTP credentials are Fernet-encrypted at rest, notifications have retry logic with exponential backoff, delivery tracking, and GDPR opt-out flags.

8. **Audit Trail**: Immutable `audit_log` table with fire-and-forget logging on every state change. Impersonation creates separate audit entries. This is enterprise-grade traceability.

### Recommended Slide Flow

1. **Problem & Solution** — What the platform does (job/calendar management for service businesses)
2. **Architecture Overview** — The layered microservices diagram (show the security boundaries)
3. **Security Deep Dive** — Authentication flow, multi-tenancy, rate limiting, encryption at rest
4. **Infrastructure** — Terraform modules, OPA policies, cost optimisation, state management
5. **Kubernetes Deployment** — Kustomize overlays, RBAC, cert management, health checks
6. **CI/CD Pipeline** — Full flow from push to canary production deployment
7. **Testing** — 778 tests, tenant isolation testing, infrastructure testing pyramid
8. **Demo** — Login as different roles, show tenant isolation, demonstrate rate limiting
9. **Honest Gaps** — What's planned but not done, and why (show maturity)
10. **Lessons Learned** — Architecture decisions and their trade-offs

### Key Numbers to Mention

- **12** Docker microservices
- **778** tests (612 unit + 166 integration)
- **25** Kubernetes manifests
- **10** RBAC service accounts (all read-only)
- **5** Terraform modules
- **4** OPA policy files
- **3** environments (dev/staging/prod)
- **3** repositories (dev/deploy/infra)
- **5** security layers (NGINX → JWT → RBAC → tenant → SQL)
- **6** Redis logical databases
- **8** CD pipeline stages
