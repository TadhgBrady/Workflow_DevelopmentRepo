# CI/CD Pipeline Goal

## Overview

The CI/CD system spans **three repositories**, each owning a distinct concern:

| Repository | Responsibility |
|---|---|
| **Development Repo** | Code, testing, image builds, quality gates |
| **Deployment Repo** | Kubernetes manifests (Kustomize + Helm), staging/production deploys |
| **Infrastructure Repo** | AWS infrastructure via Terraform (EKS, RDS, ElastiCache) |

---

## DEV PIPELINE

### Feature Branch + Main (runs on every push)

```
LINT/FORMAT ──► UNIT TEST ──► BUILD ──► INTEGRATION
                  │
                  ├── TRIVY CODE SCAN
                  └── GIT LEAKS / BANDIT SCAN
```

| Stage | Purpose |
|---|---|
| **Lint/Format** | Ruff formatting and linting checks |
| **Unit Test** | Runs unit tests for all services |
| **Trivy Code Scan** | Filesystem dependency CVE scanning (CRITICAL = hard gate) |
| **Git Leaks / Bandit Scan** | Secret detection (full git history) + Python SAST |
| **Build** | Builds Docker images, pushes to DockerHub with RC (release candidate) tags |
| **Integration** | Pulls RC images from DockerHub, runs integration tests via docker-compose |

### Main Branch Only (continues after integration succeeds)

```
QUALITY ──► PUSH ──► RELEASE ──► DEPLOY ──► DOWNSTREAM
```

| Stage | Purpose |
|---|---|
| **Quality** | SonarCloud code quality and coverage analysis |
| **Push** | Re-tags RC images as final versioned + latest, pushes to DockerHub |
| **Release** | Creates a GitLab release / version tag |
| **Deploy** | Auto-updates Kustomize dev overlay with new image tags |
| **Downstream** | Triggers the Deployment + Infra Pipeline via cross-repo trigger |

---

## DEPLOYMENT + INFRASTRUCTURE PIPELINE

### Staging Flow

```
VALIDATE ──► [MANUAL GATE] ──► UPDATE TAGS ──► TRIGGER INFRA STAGING
                                                        │
                                                        ▼
                                                VALIDATE (Terraform)
                                                        │
                                                    PLAN
                                                        │
                                                    APPLY
                                                        │
                                                ENSURE STAGING
                                                        │
                                                        ▼
                                              DEPLOY STAGING
                                                        │
                                    ┌───────────┬───────┴────────┐
                                    ▼           ▼                ▼
                              PLAYWRIGHT   USABILITY    GRAFANA K6 LOAD
                               TESTING     TESTING         TESTING
                                    └───────────┴────────────────┘
                                                        │
                                                        ▼
                                            DESTROY STAGING CLUSTER
```

| Stage | Owner | Purpose |
|---|---|---|
| **Validate** | Deployment | Helm/Kustomize manifest validation |
| **Manual Gate** | Human | Approval before staging deployment |
| **Update Tags** | Deployment | Updates staging Kustomize overlay with new image tags |
| **Trigger Infra Staging** | Deployment → Infra | Fires infra pipeline with `TARGET_ENV=staging` |
| **Validate / Plan / Apply** | Infra | Terraform validate, plan, and apply for staging infrastructure |
| **Ensure Staging** | Infra | Confirms EKS cluster is up and nodes are scaled |
| **Deploy Staging** | Deployment | Installs Helm addons (cert-manager, ESO, NGINX Ingress), applies Kustomize |
| **Playwright Testing** | Deployment | E2E browser tests against staging |
| **Usability Testing** | Deployment | UI/UX validation |
| **Grafana K6 Load Testing** | Deployment | Performance and load tests |
| **Destroy Staging Cluster** | Infra | Tears down staging infrastructure to save costs |

### Production Flow

```
[MANUAL GATE] ──► TRIGGER INFRA PRODUCTION ──► VALIDATE ──► PLAN ──► APPLY
                                                                        │
                                                                        ▼
                                                              ENSURE PRODUCTION
```

| Stage | Owner | Purpose |
|---|---|---|
| **Manual Gate** | Human | Approval to promote to production (after staging tests pass) |
| **Trigger Infra Production** | Deployment → Infra | Fires infra pipeline with `TARGET_ENV=production` |
| **Validate / Plan / Apply** | Infra | Terraform validate, plan, and apply for production infrastructure |
| **Ensure Production** | Infra | Confirms production EKS cluster is ready, deploys application |

---

## Cross-Repo Interaction

```
DEV REPO                     DEPLOYMENT REPO               INFRA REPO
────────                     ───────────────               ──────────
lint → test → build →       
integration → quality →     
push → release → deploy →  
DOWNSTREAM ───────────────►  VALIDATE (manifests)
                             UPDATE TAGS
                             TRIGGER STAGING ───────────►  VALIDATE → PLAN → APPLY
                                                           ENSURE STAGING
                             ◄─────────────────────────── (cluster ready)
                             DEPLOY STAGING
                             PLAYWRIGHT / K6 / USABILITY
                             DESTROY STAGING ───────────►  teardown staging
                            
                             [MANUAL GATE]
                             TRIGGER PRODUCTION ─────────► VALIDATE → PLAN → APPLY
                                                           ENSURE PRODUCTION
                             ◄─────────────────────────── (cluster ready)
                             DEPLOY PRODUCTION
```

### Trigger Data Passed

| From → To | Data |
|---|---|
| Dev → Deployment | `IMAGE_TAG`, `IMAGE_VERSION`, `SOURCE_COMMIT`, `SOURCE_BRANCH` |
| Deployment → Infra (staging) | `ENSURE_UP=true`, `TARGET_ENV=staging` |
| Deployment → Infra (production) | `ENSURE_UP=true`, `TARGET_ENV=production` |

---

## Security Gates

### Hard Gates (block the pipeline)

| Tool | What It Checks |
|---|---|
| **Ruff** | Code quality + formatting |
| **Bandit** | Python SAST (security anti-patterns) |
| **Gitleaks** | Secret detection across full git history |
| **Trivy (filesystem)** | Dependency CVEs (CRITICAL severity) |
| **Trivy (image)** | Container image CVEs (CRITICAL severity) |

### Soft Gates (dashboard only, `allow_failure: true`)

| Tool | What It Checks |
|---|---|
| **SonarCloud** | Code trends, coverage, maintainability |
| **Aikido** | Security dashboard (free tier) |

---

## Cost Control Strategy

| Strategy | Detail |
|---|---|
| **Scale to zero** | Scale staging nodes to 0 after tests — keeps $0.10/hr EKS control plane |
| **Full destroy** | Completely destroy staging infrastructure (manual gate) |
| **Separate clusters** | Staging (2 nodes, max 3) and Production (3 nodes, max 5) are fully isolated |
| **Per-environment resources** | Separate RDS + ElastiCache instances per environment |

---

## Legend

| Colour | Meaning |
|---|---|
| **Blue** | Feature branch + main |
| **Pink / Magenta** | Main branch only |
| **Orange** | Infrastructure repo (Terraform) |
| **Green** | Deployment repo |
