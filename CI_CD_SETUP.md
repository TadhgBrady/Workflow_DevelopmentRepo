# CI/CD Setup Guide — Automated Manifest Updates

This guide explains how to configure the GitLab CI/CD pipeline to automatically update Kustomize manifests when Docker images are built and pushed.

## Overview

The automation works as follows:

1. **Developer pushes to main branch**
2. **Build pipeline runs:** lint → test → integration → build/push
3. **Docker images pushed** to registry (e.g., `bencev04/4th-year-proj-tadgh-bence:abc1234`)
4. **🎯 NEW:** `update-manifests` job automatically:
   - Clones the deployment repo
   - Updates `kubernetes/overlays/dev/kustomization.yaml`
   - Updates `kubernetes/overlays/staging/kustomization.yaml`
   - Commits and pushes changes back
5. **Kubernetes automatically deploys** the new images (via image tag change)
6. **Production remains unchanged** (manual promotion workflow)

## Setup Instructions

### Step 1: Add GitLab CI/CD Variables

Go to your **development repo** (`yr4-projectdevelopmentrepo`):

1. Click **Settings** (left sidebar)
2. Click **CI/CD** → **Variables**
3. Click **Add variable**

Add these two variables:

#### Variable 1: Deployment Repo URL

```
Key:      DEPLOY_REPO_URL
Value:    https://gitlab-ci-token:${CI_JOB_TOKEN}@gitlab.comp.dkit.ie/finalproject/Prototypes/yr4-projectdeploymentrepo.git
Protected: ✓ (checked)
Masked:    ✓ (checked)
Scope:     All environments
```

⚠️ **IMPORTANT:** Replace the GitLab URL with your actual repo URL. The `gitlab-ci-token:${CI_JOB_TOKEN}` part tells GitLab to use the CI job's built-in token for authentication.

#### Variable 2: Deployment Repo Branch (Optional)

```
Key:      DEPLOY_REPO_BRANCH
Value:    main
Protected: ✗ (unchecked)
Masked:    ✗ (unchecked)
Scope:     All environments
```

**OR skip this if your deployment repo's default branch is `main`.**

---

### Step 2: Verify Deployment Repo Access

The CI job needs **write access** to the deployment repo. Verify:

1. **For `CI_JOB_TOKEN` approach (recommended):**
   - Both repos must be in **the same GitLab instance**
   - If repos are in different groups, you may need to use a Personal Access Token instead

2. **If `CI_JOB_TOKEN` doesn't work, use a Personal Access Token:**
   
   Replace `DEPLOY_REPO_URL` with:
   ```
   https://git:${DEPLOY_REPO_TOKEN}@gitlab.comp.dkit.ie/finalproject/Prototypes/yr4-projectdeploymentrepo.git
   ```
   
   Then add another variable:
   ```
   Key:      DEPLOY_REPO_TOKEN
   Value:    <your-personal-access-token>
   Protected: ✓ (checked)
   Masked:    ✓ (checked)
   ```

---

### Step 3: Verify Deployment Repo Git Configuration

The deployment repo needs to have proper git configuration. Check:

```powershell
cd yr4-projectdeploymentrepo
git config user.name          # Should return a name
git config user.email         # Should return an email
```

If not configured, set them:
```powershell
git config user.name "CI Pipeline"
git config user.email "ci@pipeline.local"
git commit --amend --no-edit   # Or make a new commit
git push
```

---

## How to Verify It's Working

After pushing to main:

1. **Go to your dev repo** → **CI/CD** → **Pipelines**
2. **Click the latest pipeline**
3. **Scroll down to the "deploy" stage**
4. **Look for the `update-manifests` job**
5. **Click it** to see the logs

**Success looks like:**
```
========================================
Updating Kustomize manifests with new image tags
========================================

Image tag: bencev04/4th-year-proj-tadgh-bence:abc1234
Dev/Staging branch: main

...

Cloning deployment repository...
Found: kubernetes/overlays/dev/kustomization.yaml
Current tag: latest
New tag: abc1234
✅ Updated dev environment

Found: kubernetes/overlays/staging/kustomization.yaml
Current tag: latest
New tag: abc1234
✅ Updated staging environment

Changes pushed to deployment repository

========================================
UPDATE MANIFESTS SUMMARY
========================================
✅ Manifests updated and deployed automatically

Image tag: bencev04/4th-year-proj-tadgh-bence:*-abc1234
Environments updated:
  ✓ Dev (kubernetes/overlays/dev/kustomization.yaml)
  ✓ Staging (kubernetes/overlays/staging/kustomization.yaml)
  ✗ Production (remains unchanged for manual promotion)
```

**Then verify in the deployment repo:**
```powershell
cd yr4-projectdeploymentrepo
git log --oneline -5
# Should see a new commit like:
# abc1234 chore: update image tags to abc1234
```

---

## Troubleshooting

### Job doesn't run

**Check:**
- ✓ You pushed to the `main` branch (not a feature branch)
- ✓ `build-scan-push` job completed successfully
- ✓ `DEPLOY_REPO_URL` variable is set
- ✓ Pipeline stage order is correct (deploy stage comes after build)

**Fix:**
```powershell
git push origin main
# Wait for build-scan-push to finish
# Then update-manifests should appear in deploy stage
```

---

### Authentication error

```
fatal: could not read Username for 'https://gitlab.comp.dkit.ie': 
No such file or directory
```

**Solution:**
- Verify `DEPLOY_REPO_URL` includes username/token
- Check that the token has **write** access (not just read)
- If using personal token, ensure it's**not expired**

---

### "File not found" errors

```
❌ File not found: kubernetes/overlays/dev/kustomization.yaml
```

**Solution:**
- Verify the path is correct in the deployment repo
- Check that the file exists: `ls kubernetes/overlays/dev/`
- Make sure you're on the correct `DEPLOY_REPO_BRANCH`

---

### Manifests not updating Kubernetes pods

After `update-manifests` succeeds, pods may not update immediately.

**To force update:**
```powershell
# Force pod restart (Kubernetes will pull new image)
kubectl rollout restart deployment/dev-auth-service -n year4-project-dev

# Or delete pods to force recreation
kubectl delete pods -n year4-project-dev --all
```

**To verify the new image tag was set:**
```powershell
cat kubernetes/overlays/dev/kustomization.yaml | grep -A 2 "images:"
# Should show the new image version
```

---

## Advanced Configuration

### Auto-merge to Staging Only

To have dev auto-update but require manual approval for staging:

1. **Modify the `update-manifests` job** in `.gitlab-ci.yml`:
   - Update dev automatically
   - Create separate staging as manual (`when: manual`)

2. **Example:**
   ```yaml
   update-manifests:dev:
     # Auto-updates dev
     
   update-manifests:staging:
     # Requires manual trigger
     when: manual
   ```

---

### Slack Notifications

To notify your team when manifests are updated, add a webhook:

```yaml
script:
  # ... existing code ...
  
  # Send Slack notification
  - |
    curl -X POST $SLACK_WEBHOOK \
      -H 'Content-Type: application/json' \
      -d "{
        \"text\": \"✅ Manifests updated to image tag $IMAGE_VERSION\",
        \"channel\": \"#deployments\",
        \"attachments\": [{
          \"color\": \"good\",
          \"fields\": [
            {\"title\": \"Dev updated\", \"value\": \"✓\"},
            {\"title\": \"Staging updated\", \"value\": \"✓\"},
            {\"title\": \"Production\", \"value\": \"❌ (manual)\"}
          ]
        }]
      }"
```

Add `SLACK_WEBHOOK` as a CI/CD variable pointing to your Slack Incoming Webhook URL.

---

## Next Steps

Once automation is working:

1. **Monitor dev deployments** — Verify new images are running
2. **Test in staging** — Confirm features work before production
3. **Promote to production manually** when ready:
   ```powershell
   # Edit production: vim kubernetes/overlays/production/kustomization.yaml
   # Update newTag to the tested version
   git push origin main
   kubectl apply -k kubernetes/overlays/production
   ```

