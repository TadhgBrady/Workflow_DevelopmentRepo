# Build & Integration Test Optimization Guide

## Implemented Optimizations

### 1. **Parallel Build Limit** ✅
- **Changed**: `COMPOSE_PARALLEL_LIMIT: 4` → `10`
- **Impact**: All 10 services now build simultaneously (instead of 4 at a time)
- **Expected speedup**: ~40% faster builds (2.5x → 1x batches)

### 2. **Registry-Based Build Cache** ✅ 
- **What**: Pull previously built images from Docker Hub before building
- **How**: BuildKit uses pulled images as cache layers
- **Impact**: Only changed layers rebuild, rest uses cache
- **Expected speedup**: 
  - **First build**: ~5-8 minutes (no cache)
  - **Subsequent builds**: ~1-3 minutes (only changed layers)
  - **No code changes**: ~30 seconds (instant cache hit)

### 3. **BuildKit Cache Configuration** ✅
- **Added**: `cache_from` for all 10 services in `ci/docker-compose.ci.yml`
- **Impact**: Docker Compose explicitly uses registry images as cache source
- **Expected speedup**: Ensures cache is used even when Dockerfile changes slightly

### 4. **BuildKit Parallel Layer Builds** (Already Enabled)
- **Variable**: `DOCKER_BUILDKIT=1`
- **Impact**: Multi-stage Dockerfiles build stages in parallel
- **Status**: Already optimized

## How It Works

### Main Branch (First Build)
1. No cache available
2. Builds all images from scratch (~8 min)
3. Pushes to Docker Hub: `bencev04/4th-year-proj-tadgh-bence:SERVICE-latest`

### Feature Branch / Subsequent Builds
1. **Pull phase** (~30s): Downloads latest images from Docker Hub
2. **Build phase** (~1-3 min): BuildKit compares layers
   - Unchanged layers: Reused from cache (instant)
   - Changed layers: Rebuilt (seconds per layer)
3. **Test phase**: Runs integration tests on built images

## Expected Results

| Scenario | Before | After | Improvement |
|----------|--------|-------|-------------|
| First build (no cache) | 8 min | 8 min | Baseline |
| Rebuild (requirements change) | 8 min | 2-3 min | **60-70% faster** |
| Rebuild (code only change) | 8 min | 1-2 min | **75-85% faster** |
| Rebuild (no changes) | 8 min | 30s | **95% faster** |

## Additional Optimization Ideas (Future)

### 5. **Create a Custom Base Image** (Optional)
Create a base image with common dependencies pre-installed:

```dockerfile
# services/base/Dockerfile
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi uvicorn asyncpg httpx redis pydantic
```

Then change all service Dockerfiles:
```dockerfile
FROM bencev04/4th-year-proj-tadgh-bence:python-base
COPY requirements.txt .
RUN pip install -r requirements.txt  # Only installs extras
```

**Expected speedup**: Additional 20-30s per service

### 6. **Skip Tests for Documentation Changes** (Optional)
Add conditional pipeline execution:

```yaml
integration-tests:
  rules:
    - if: $CI_COMMIT_BRANCH
      changes:
        - services/**/*
        - docker-compose.yml
        - ci/**/*
        - tests/integration/**/*
```

**Impact**: Skip integration tests if only docs/README changed

### 7. **Use GitLab Container Registry Mirror** (If Available)
- Faster pulls from GitLab's internal registry vs Docker Hub
- Requires GitLab Premium/Ultimate

## Monitoring Build Times

Check pipeline job duration in GitLab:
- Before: `integration-tests` job duration
- After: Should see significant reduction after first successful main branch build

## Troubleshooting

### Cache not being used?
1. Check `IMAGE_TAG` variable is set correctly
2. Verify images exist in Docker Hub: `bencev04/4th-year-proj-tadgh-bence:SERVICE-latest`
3. Check BuildKit is enabled: `DOCKER_BUILDKIT=1` in job variables

### Slow network pulling images?
- GitLab runner network speed to Docker Hub
- Consider using `docker pull --parallel` (future enhancement)

### Still slow after optimizations?
- Check DinD service startup time (can add ~30s)
- Review healthcheck start_period settings
- Consider splitting integration tests into smaller suites
