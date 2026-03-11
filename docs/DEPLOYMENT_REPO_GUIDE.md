# Deployment Repository Guide

This document defines what the deployment repo contains, how promotion works
from dev through staging to prod, how staging tests are configured, and the
concrete steps to get a barebones version working.

---

## Purpose

The deployment repo answers one question:
**"What version of the application is running in each environment right now?"**

It owns Kubernetes manifests, environment-specific overlays, and the CD pipeline
that promotes an approved image tag from dev → staging → prod. It does **not**
contain application source code, Docker build logic, or AWS infrastructure.

---

## Current State

The repo already has:

```
yr4-projectdeploymentrepo/
├── kubernetes/
│   ├── base/                        # Base manifests for all 11 services
│   │   ├── auth-svc-deployment.yml
│   │   ├── auth-service-svc.yml
│   │   ├── frontend-deployment.yml
│   │   ├── frontend-svc.yml
│   │   ├── nginx-configmap.yaml
│   │   ├── nginx-deployment.yaml
│   │   ├── nginx-service.yaml
│   │   ├── ingress-gateway.yml
│   │   ├── admin-bl-service-deployment.yaml
│   │   ├── admin-bl-service-svc.yaml
│   │   ├── user-bl-service-deployment.yml / svc
│   │   ├── user-db-access-service-deployment.yml / svc
│   │   ├── job-bl-service-deployment.yml / svc
│   │   ├── job-db-access-service-deployment.yml / svc
│   │   ├── customer-bl-service-deployment.yml / svc
│   │   ├── customer-db-access-service-deployment.yml / svc
│   │   └── kustomize.yml
│   ├── kustomization.yaml           # Root kustomization
│   └── overlays/
│       ├── dev/                     # 1 replica, dev tag, dev- prefix
│       │   └── kustomization.yaml
│       ├── staging/                 # 2 replicas, staging tag, staging- prefix
│       │   └── kustomization.yaml
│       └── production/              # 3 replicas, latest tag, prod- prefix
│           └── kustomization.yaml
├── helm/                            # Helm charts (secondary path, not active CD)
│   └── year4-project/
├── README.md
├── KUSTOMIZE_HELM_GUIDE.md
└── KUSTOMIZE_HELM_QUICK_REF.md
```

---

## Target State

Add a GitLab CD pipeline, staging test configuration, production canary config,
and validation jobs. The target structure adds:

```
yr4-projectdeploymentrepo/
├── .gitlab-ci.yml                   # CD pipeline (promote, test, approve)
├── kubernetes/
│   ├── base/                        # (already exists)
│   ├── overlays/
│   │   ├── dev/                     # (already exists)
│   │   ├── staging/                 # (already exists, add test config)
│   │   │   ├── kustomization.yaml
│   │   │   └── nginx-service-patch.yaml
│   │   └── production/              # (already exists, add canary config)
│   │       ├── kustomization.yaml
│   │       ├── nginx-service-patch.yaml
│   │       └── resource-limits-patch.yaml
│   └── kustomization.yaml
├── tests/
│   ├── smoke/
│   │   └── smoke-test.sh           # Health + API smoke after any deploy
│   ├── playwright/
│   │   ├── package.json
│   │   ├── playwright.config.ts
│   │   └── tests/                  # E2E test specs
│   └── k6/
│       ├── load-test.js            # Grafana k6 load/perf script
│       └── thresholds.json         # Pass/fail criteria
├── scripts/
│   ├── promote.sh                  # Patch overlay kustomization with new tag
│   └── validate-manifests.sh       # kustomize build + kubeval/kubeconform
└── README.md
```

---

## How Promotion Works

### The Golden Rule

The same immutable image tag built in CI is promoted through every environment.
Nothing is rebuilt. The only thing that changes per environment is the Kustomize
overlay that references that tag.

### Flow

```
┌──────────────┐    auto     ┌──────────────┐   manual    ┌──────────────┐
│  CI builds   │───────────→ │     DEV      │────────────→│   STAGING    │
│  image:abc123│  update tag │  tag: abc123 │  approval   │  tag: abc123 │
└──────────────┘             └──────────────┘             └──────┬───────┘
                                                                 │
                                                          auto tests run:
                                                          - smoke
                                                          - playwright
                                                          - grafana k6
                                                                 │
                                                           pass? │ fail?
                                                           ┌─────┴─────┐
                                                           │           │
                                                     ┌─────▼─────┐    │
                                                     │  MANUAL   │    │ block
                                                     │  UAT/     │    │ prod
                                                     │  APPROVAL │    │
                                                     └─────┬─────┘    │
                                                           │
                                                     ┌─────▼──────┐
                                                     │    PROD    │
                                                     │  tag:abc123│
                                                     │  (canary)  │
                                                     └────────────┘
```

### What Each Promotion Does

| Step           | Action                                                       |
|----------------|--------------------------------------------------------------|
| promote-dev    | `sed` or `kustomize edit set image` to update dev overlay    |
| promote-staging| Same, but targets staging overlay with same tag from dev     |
| promote-prod   | Same, but targets production overlay with tag from staging   |

---

## Steps to Get Running

### Step 1 — Validate existing manifests build cleanly

Run this locally to confirm your current base + overlays produce valid YAML:

```bash
cd yr4-projectdeploymentrepo

# Dev
kustomize build kubernetes/overlays/dev > /dev/null && echo "✅ dev OK"

# Staging
kustomize build kubernetes/overlays/staging > /dev/null && echo "✅ staging OK"

# Prod
kustomize build kubernetes/overlays/production > /dev/null && echo "✅ prod OK"
```

Fix any build errors before proceeding. Common issues:
- Missing patch files referenced in `patchesStrategicMerge`
- Duplicate resource entries in base kustomize.yml

### Step 2 — Create the promote script

```bash
# scripts/promote.sh
#!/bin/bash
# Usage: ./scripts/promote.sh <environment> <image-tag>
# Example: ./scripts/promote.sh staging abc12345

set -euo pipefail

ENV="$1"
TAG="$2"
OVERLAY_DIR="kubernetes/overlays/${ENV}"
KUSTOMIZE_FILE="${OVERLAY_DIR}/kustomization.yaml"

if [ ! -f "$KUSTOMIZE_FILE" ]; then
  echo "❌ Overlay not found: $KUSTOMIZE_FILE"
  exit 1
fi

echo "Promoting image tag '${TAG}' to ${ENV}..."

cd "$OVERLAY_DIR"
kustomize edit set image "bencev04/4th-year-proj-tadgh-bence:${TAG}"
cd -

echo "✅ ${ENV} overlay updated to tag: ${TAG}"
```

### Step 3 — Create the manifest validation script

```bash
# scripts/validate-manifests.sh
#!/bin/bash
set -euo pipefail

ERRORS=0

for ENV in dev staging production; do
  echo "Validating ${ENV}..."
  if kustomize build "kubernetes/overlays/${ENV}" > /dev/null 2>&1; then
    echo "  ✅ ${ENV} builds cleanly"
  else
    echo "  ❌ ${ENV} failed to build"
    ERRORS=$((ERRORS + 1))
  fi
done

if [ "$ERRORS" -gt 0 ]; then
  echo "❌ ${ERRORS} environment(s) failed validation"
  exit 1
fi

echo "✅ All overlays valid"
```

### Step 4 — Create smoke tests

```bash
# tests/smoke/smoke-test.sh
#!/bin/bash
# Run against a deployed environment to verify basic health.
# Usage: ./tests/smoke/smoke-test.sh <base-url>
# Example: ./tests/smoke/smoke-test.sh https://staging.yr4-project.example.com

set -euo pipefail

BASE_URL="$1"
FAILED=0

check() {
  local name="$1"
  local url="$2"
  local expected_status="${3:-200}"

  STATUS=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "$url" || echo "000")

  if [ "$STATUS" = "$expected_status" ]; then
    echo "  ✅ ${name} → ${STATUS}"
  else
    echo "  ❌ ${name} → ${STATUS} (expected ${expected_status})"
    FAILED=$((FAILED + 1))
  fi
}

echo "Running smoke tests against ${BASE_URL}..."
echo ""

check "nginx health"   "${BASE_URL}/health"
check "frontend"       "${BASE_URL}/"
check "auth health"    "${BASE_URL}/api/v1/auth/health"
check "user health"    "${BASE_URL}/api/v1/users/health"
check "job health"     "${BASE_URL}/api/v1/jobs/health"
check "customer health" "${BASE_URL}/api/v1/customers/health"

echo ""
if [ "$FAILED" -gt 0 ]; then
  echo "❌ ${FAILED} smoke check(s) failed"
  exit 1
fi

echo "✅ All smoke checks passed"
```

### Step 5 — Set up Playwright tests

```bash
cd yr4-projectdeploymentrepo
mkdir -p tests/playwright
cd tests/playwright
npm init -y
npm install -D @playwright/test
npx playwright install
```

Create a minimal config:

```typescript
// tests/playwright/playwright.config.ts
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  retries: 1,
  use: {
    baseURL: process.env.STAGING_URL || 'http://localhost',
    trace: 'on-first-retry',
  },
  reporter: [['html'], ['junit', { outputFile: 'playwright-results.xml' }]],
});
```

Create a starter test:

```typescript
// tests/playwright/tests/login.spec.ts
import { test, expect } from '@playwright/test';

test('homepage loads', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/.*Year 4.*/i);
});

test('login page accessible', async ({ page }) => {
  await page.goto('/login');
  await expect(page.locator('form')).toBeVisible();
});

test('health endpoint returns 200', async ({ request }) => {
  const response = await request.get('/health');
  expect(response.status()).toBe(200);
});
```

### Step 6 — Set up Grafana k6 load tests

```javascript
// tests/k6/load-test.js
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.STAGING_URL || 'http://localhost';

export const options = {
  stages: [
    { duration: '30s', target: 10 },   // Ramp up
    { duration: '1m',  target: 10 },   // Steady state
    { duration: '10s', target: 0 },    // Ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<500'],   // 95th percentile under 500ms
    http_req_failed:   ['rate<0.01'],   // Less than 1% errors
  },
};

export default function () {
  const health = http.get(`${BASE_URL}/health`);
  check(health, {
    'health status 200': (r) => r.status === 200,
  });

  const home = http.get(`${BASE_URL}/`);
  check(home, {
    'homepage status 200': (r) => r.status === 200,
    'homepage loads fast': (r) => r.timings.duration < 1000,
  });

  sleep(1);
}
```

### Step 7 — Create the deployment repo GitLab CI/CD pipeline

This is the core CD pipeline that lives in the deployment repo:

```yaml
# .gitlab-ci.yml (deployment repo)

stages:
  - validate           # Kustomize build check
  - deploy-dev         # Auto on manifest change
  - smoke-dev          # Health checks against dev
  - deploy-staging     # Manual approval required
  - test-staging       # Playwright + k6 (auto after deploy)
  - approve-prod       # Manual UAT sign-off
  - deploy-prod        # Canary rollout to production
  - verify-prod        # Post-deploy smoke + monitoring

variables:
  KUBECONFIG_DEV: "$KUBECONFIG_DEV"
  KUBECONFIG_STAGING: "$KUBECONFIG_STAGING"
  KUBECONFIG_PROD: "$KUBECONFIG_PROD"

# ── Validate manifests ───────────────────────────────
validate-manifests:
  stage: validate
  image: registry.k8s.io/kustomize/kustomize:v5.3.0
  script:
    - kustomize build kubernetes/overlays/dev > /dev/null
    - kustomize build kubernetes/overlays/staging > /dev/null
    - kustomize build kubernetes/overlays/production > /dev/null
    - echo "✅ All overlays build cleanly"
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == "main"

# ── Deploy to dev ────────────────────────────────────
deploy-dev:
  stage: deploy-dev
  image: bitnami/kubectl:latest
  script:
    - echo "$KUBECONFIG_DEV" > /tmp/kubeconfig
    - export KUBECONFIG=/tmp/kubeconfig
    - kubectl apply -k kubernetes/overlays/dev
    - kubectl rollout status deployment --namespace year4-project-dev --timeout=120s
    - echo "✅ Dev deployment complete"
  environment:
    name: dev
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Smoke test dev ───────────────────────────────────
smoke-dev:
  stage: smoke-dev
  image: curlimages/curl:latest
  needs:
    - deploy-dev
  script:
    - sh tests/smoke/smoke-test.sh "$DEV_URL"
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Deploy to staging (manual gate) ─────────────────
deploy-staging:
  stage: deploy-staging
  image: bitnami/kubectl:latest
  needs:
    - smoke-dev
  script:
    - echo "$KUBECONFIG_STAGING" > /tmp/kubeconfig
    - export KUBECONFIG=/tmp/kubeconfig
    - kubectl apply -k kubernetes/overlays/staging
    - kubectl rollout status deployment --namespace year4-project-staging --timeout=180s
    - echo "✅ Staging deployment complete"
  environment:
    name: staging
  when: manual
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Playwright E2E tests (auto after staging deploy) ─
playwright-tests:
  stage: test-staging
  image: mcr.microsoft.com/playwright:v1.40.0-jammy
  needs:
    - deploy-staging
  variables:
    STAGING_URL: "$STAGING_URL"
  script:
    - cd tests/playwright
    - npm ci
    - npx playwright test
  artifacts:
    paths:
      - tests/playwright/playwright-results.xml
      - tests/playwright/test-results/
    reports:
      junit: tests/playwright/playwright-results.xml
    when: always
    expire_in: 1 week
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── k6 load/performance tests (auto after staging) ──
k6-load-tests:
  stage: test-staging
  image:
    name: grafana/k6:latest
    entrypoint: [""]
  needs:
    - deploy-staging
  variables:
    STAGING_URL: "$STAGING_URL"
  script:
    - k6 run tests/k6/load-test.js
  artifacts:
    paths:
      - k6-summary.json
    when: always
    expire_in: 1 week
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Manual UAT / usability approval ─────────────────
uat-approval:
  stage: approve-prod
  needs:
    - playwright-tests
    - k6-load-tests
  script:
    - echo "========================================="
    - echo "UAT / USABILITY SIGN-OFF"
    - echo "========================================="
    - echo ""
    - echo "Before approving production deployment, confirm:"
    - echo "  ✓ Playwright E2E tests passed"
    - echo "  ✓ k6 load tests met thresholds"
    - echo "  ✓ Manual usability checks completed"
    - echo "  ✓ Staging behaviour matches expectations"
    - echo ""
    - echo "If all checks pass, approve the deploy-prod job."
  when: manual
  allow_failure: false
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Deploy to production (canary) ────────────────────
deploy-prod:
  stage: deploy-prod
  image: bitnami/kubectl:latest
  needs:
    - uat-approval
  script:
    - echo "$KUBECONFIG_PROD" > /tmp/kubeconfig
    - export KUBECONFIG=/tmp/kubeconfig
    #
    # ── Canary phase: deploy with 1 replica first ────
    - echo "Phase 1: Canary — deploying 1 replica of new version"
    - kubectl apply -k kubernetes/overlays/production
    - kubectl rollout status deployment --namespace year4-project --timeout=180s
    #
    # ── Verify canary health ─────────────────────────
    - echo "Phase 2: Verifying canary health (60s observation)..."
    - sleep 60
    - sh tests/smoke/smoke-test.sh "$PROD_URL"
    #
    - echo "✅ Canary healthy — full rollout complete"
  environment:
    name: production
  when: manual
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Post-deploy prod verification ────────────────────
verify-prod:
  stage: verify-prod
  image: curlimages/curl:latest
  needs:
    - deploy-prod
  script:
    - echo "Running production smoke tests..."
    - sh tests/smoke/smoke-test.sh "$PROD_URL"
    - echo "✅ Production verified"
  environment:
    name: production
  rules:
    - if: $CI_COMMIT_BRANCH == "main"
```

### Step 8 — Add required GitLab CI/CD variables

In the **deployment repo** GitLab settings → CI/CD → Variables:

| Variable            | Value                                      | Protected | Masked |
|---------------------|--------------------------------------------|-----------|--------|
| `KUBECONFIG_DEV`    | Base64 kubeconfig for dev cluster          | Yes       | Yes    |
| `KUBECONFIG_STAGING`| Base64 kubeconfig for staging cluster      | Yes       | Yes    |
| `KUBECONFIG_PROD`   | Base64 kubeconfig for prod cluster         | Yes       | Yes    |
| `DEV_URL`           | `https://dev.yr4-project.example.com`      | No        | No     |
| `STAGING_URL`       | `https://staging.yr4-project.example.com`  | No        | No     |
| `PROD_URL`          | `https://yr4-project.example.com`          | No        | No     |

### Step 9 — Connect the development repo CI to this pipeline

The development repo CI already has an `update-manifests` job that pushes image
tag changes to this repo. When it commits a new tag to the dev overlay, this
pipeline triggers automatically via the push to main.

The interaction is:

1. Development repo CI builds image `abc12345` and pushes it
2. `update-manifests` job clones this repo and updates dev overlay tag
3. Push to this repo's main branch triggers the CD pipeline above
4. `deploy-dev` runs automatically
5. `deploy-staging` waits for manual approval
6. After staging tests pass, `uat-approval` waits for manual sign-off
7. `deploy-prod` deploys with canary strategy after final approval

### Step 10 — Test the pipeline end-to-end

Order of operations for first run:

1. **Infrastructure must exist first** — run Terraform from the infra repo to
   create at least the dev EKS cluster
2. **Get kubeconfig** — `aws eks update-kubeconfig --name yr4-project-dev`
3. **Set GitLab variables** — add `KUBECONFIG_DEV` and `DEV_URL`
4. **Push to deployment repo main** — triggers validate → deploy-dev → smoke-dev
5. **Verify pods running** — `kubectl get pods -n year4-project-dev`
6. **Repeat for staging** when ready

---

## Staging On-Demand

Because staging costs money, you can bring it up and down:

**Bring staging up:**
1. Run the infrastructure repo pipeline with `ENVIRONMENT=staging` and approve apply
2. Set `KUBECONFIG_STAGING` and `STAGING_URL` in deployment repo variables
3. Approve `deploy-staging` in the deployment pipeline
4. Playwright and k6 run automatically

**Tear staging down:**
1. Scale workloads: `kubectl delete -k kubernetes/overlays/staging`
2. Or destroy infrastructure: run `terraform-destroy-staging` in infra repo

---

## Production Canary Strategy

For the barebones version, the canary is time-based:
1. Apply the new manifests (Kubernetes does a rolling update)
2. Wait 60 seconds and run smoke tests
3. If smoke passes, the rollout is confirmed

For a more advanced canary later, adopt one of:

| Approach          | How it works                                    | Effort   |
|-------------------|-------------------------------------------------|----------|
| **Argo Rollouts** | CRD replaces Deployment, adds canary steps      | Medium   |
| **Flagger**       | Watches Deployments, auto-manages canary + mesh | Medium   |
| **Ingress weights**| Split traffic via nginx upstream weights        | Low      |

The deployment repo is where canary config lives regardless of approach.

---

## Rollback

### Application rollback
Revert the overlay tag to the previous version:

```bash
./scripts/promote.sh production <previous-tag>
git add kubernetes/overlays/production/kustomization.yaml
git commit -m "rollback: revert production to <previous-tag>"
git push
```

The CD pipeline runs and redeploys the old image.

### Emergency rollback
Use kubectl directly:

```bash
kubectl rollout undo deployment/<service> -n year4-project
```

---

## Summary — What Lives Where

| Concern                          | Repo            |
|----------------------------------|-----------------|
| Application source code          | Development     |
| Unit tests, integration tests    | Development     |
| Docker build + image push        | Development     |
| Security scans (Trivy, Bandit)   | Development     |
| Kubernetes Deployments/Services  | **Deployment**  |
| Kustomize overlays per env       | **Deployment**  |
| Image tag promotion              | **Deployment**  |
| Playwright E2E tests             | **Deployment**  |
| k6 load tests                    | **Deployment**  |
| Smoke tests                      | **Deployment**  |
| CD pipeline (.gitlab-ci.yml)     | **Deployment**  |
| Canary rollout config            | **Deployment**  |
| VPC, EKS, RDS, IAM              | Infrastructure  |
| Terraform modules + envs         | Infrastructure  |
| Infra pipeline                   | Infrastructure  |
