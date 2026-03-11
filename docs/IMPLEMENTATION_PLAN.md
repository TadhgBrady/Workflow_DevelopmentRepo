# Implementation Plan — Codebase Audit Fixes + Features

> Generated from the comprehensive 25-issue audit + 3 feature requests.
> This document tracks the remaining work starting from Phase 2 verification.

---

## Progress Summary

| Phase | Description                    | Status      |
|-------|--------------------------------|-------------|
| 1     | Frontend Security Hardening    | ✅ Complete  |
| 2     | Auth Service Security          | ✅ Code done — needs test verification |
| 3     | Frontend JS Bug Fixes          | ⬜ Not started |
| 4     | Backend Employee Search        | ⬜ Not started |
| 5     | Frontend Employee Search       | ⬜ Not started (depends on Phase 4) |
| 6     | Calendar Day Modal + Job Modal | ⬜ Not started |
| 7     | BL Service Correctness         | ⬜ Not started |
| 8     | DB Schema Migration            | ⬜ Not started (do last) |
| 9     | Rate Limiting + README         | ⬜ Not started |

---

## Phase 1: Frontend Security Hardening ✅

All 5 sub-items are complete and committed.

- **1a. XSS fix** — `main.js` `showNotification()`: Replaced `innerHTML` with `textContent` + DOM API.
- **1b. Logout CSRF** — `auth.py` GET → POST; `base.html` logout link → form POST.
- **1c. Cookie deletion attrs** — `auth.py` uses `_delete_cookie()` with full security attributes.
- **1d. Proxy error leakage** — `api_proxy.py`: Two `except` blocks changed to return `"Internal server error"`.
- **1e. Token refresh race** — `base.html`: Added `_refreshPromise` mutex to coalesce concurrent refreshes.

---

## Phase 2: Auth Service Security — VERIFY

Code changes are applied. **Run tests to confirm.**

### 2a. Token blacklist bypass (Audit #1 — CRITICAL)
- **File:** `services/auth-service/app/crud/auth.py` — `is_token_blacklisted()`
- **Change:** Final `return False` → `return True` (fail-closed). When neither Redis nor
  Postgres is reachable, assume the token could be blacklisted. A revoked token passing
  through is far worse than temporarily rejecting a valid one.
- **Comment added:** Explains fail-closed rationale with a warning log.

### 2b. Falsy owner_id=0 (Audit #20 — MEDIUM)
- **File:** `services/auth-service/app/api/routes.py` — 3 locations:
  - `revoke_all_sessions()` — tenant boundary check
  - `reset_password()` — authorization check
  - `impersonate_user()` — shadow token build
- **Change:** `target_user.get("owner_id") or target_user.get("id")` →
  `raw_oid if raw_oid is not None else target_user.get("id")`
- **Why:** `or` treats `0` as falsy, so `owner_id=0` would incorrectly fall through
  to using the user's `id`. Using `is not None` handles all valid integer values.

### Verification
```bash
cd services/auth-service
pytest app/tests/ -v
```

---

## Phase 3: Frontend JS Bug Fixes

**Scope:** Fix 7 issues across 4 JS files.

### 3a. getUserRole() await (Audit #8 — HIGH)
- **Files:** `employees.js` ~L25, `customers.js` ~L105, `calendar.js` ~L37
- **Change:** `if (getUserRole() === 'superadmin')` → `if (await getUserRole() === 'superadmin')`
- **Note:** The enclosing `init()` is already async in all 3 files.

### 3b. Event listener stacking (Audit #9 — HIGH)
- **File:** `services/frontend/app/static/js/calendar.js` ~L46-53
- **Change:** Add guard `if (this._listenersAttached) return;` at top of `init()`,
  set flag after adding listeners.
- **Why:** HTMX navigation re-runs `init()`, stacking duplicate `document.body` listeners.

### 3c. Customer detail race condition (Audit #10 — HIGH)
- **File:** `services/frontend/app/static/js/customers.js` ~L200-217
- **Change:** Track `_currentDetailId` in `viewCustomer()`. In `loadCustomerDetail()`,
  check if the `customerId` still matches before applying the response.
- **Why:** Rapid clicks fire concurrent loads; last-to-complete wins regardless of click order.

### 3d. Drag-drop cleanup (Audit #21 — MEDIUM)
- **File:** `services/frontend/app/static/js/calendar.js` ~L119-168
- **Change:** Add `handleDragEnd(event) { this.draggedJob = null; }` method.
- **Update template:** Add `@dragend="handleDragEnd($event)"` on draggable elements.

### 3e. admin.js success via error field (Audit #22 — MEDIUM)
- **File:** `services/frontend/app/static/js/admin.js`
- **Change:** Add `successMessage: null` to Alpine data. Replace
  `this.error = 'Password reset successfully...'` with `this.successMessage = ...`.
  Add success display in template.

### 3f. Incomplete addNote() (Audit #23 — MEDIUM)
- **File:** `services/frontend/app/static/js/customers.js` ~L541+
- **Change:** After `loadCustomerDetail()`, add:
  `this.newNoteContent = ''; this.showNoteForm = false; showNotification('Note added', 'success');`
- **Add:** `try/catch` wrapping the entire `addNote` flow.

### 3g. admin.js prompt() → modal (Audit #24 — MEDIUM)
- **File:** `services/frontend/app/static/js/admin.js` + `admin.html` template
- **Change:** Replace `prompt('Reason for impersonation...')` with Alpine modal
  (`reasonModal: true, reasonText: '', reasonCallback: fn`). Same for `suspendOrg` reason.
- **Add:** Modal HTML to `admin.html` template.

### Verification
```bash
cd services/frontend
pytest app/tests/ -v
```
Manual test: all pages (employees, customers, calendar, admin).

---

## Phase 4: Backend Employee Search (4 layers)

**Scope:** Add server-side search + pagination to employee listing. Fix 3 related bugs.

### 4a. CRUD layer — search + ORDER BY (Audit #11 — HIGH)
- **File:** `services/user-db-access-service/app/crud/user.py` — `get_employees_by_owner()` ~L178
- **Add:** `search: str | None = None` param.
- **Add:** `or_(User.first_name.ilike(...), User.last_name.ilike(...), User.email.ilike(...),
  Employee.position.ilike(...), Employee.skills.ilike(...))` filter when search is provided.
- **Add:** `.order_by(User.last_name.asc(), User.first_name.asc(), Employee.id.asc())`
  for deterministic pagination.
- **Also fix:** `get_users()` ~L107 — add `ORDER BY (User.created_at.desc(), User.id.asc())`.

### 4b. DB-Access API layer
- **File:** `services/user-db-access-service/app/api/routes.py` — `list_user_employees()` ~L441
- **Add:** `search: str | None = Query(None)` parameter, pass to CRUD function.

### 4c. BL Service Client layer (Audit #12 — HIGH, cache fix)
- **File:** `services/user-bl-service/app/service_client.py` — `get_employees_by_owner()` ~L177
- **Add:** `search: str | None = None` param.
- **Include** `search` in cache key: `f"{_CK_EMPLOYEES}:{owner_id}:{skip}:{limit}:{search}"`
- **Fix cache gap:** Also `cache_delete(f"{_CK_EMPLOYEES}:single:{employee_id}")`
  in `update_employee()`.

### 4d. BL Route layer
- **File:** `services/user-bl-service/app/api/routes.py` — `list_employees()` ~L301
- **Add:** `search: str | None = Query(None)` param.
- **File:** `services/user-bl-service/app/schemas.py`
- **Add:** `EmployeeListResponse` schema: `{ items: list[EmployeeResponse], total: int, page: int, per_page: int, pages: int }`
- **Change:** Route `response_model` from `list[EmployeeResponse]` to `EmployeeListResponse`.

### Verification
```bash
cd services/user-db-access-service && pytest app/tests/ -v
cd services/user-bl-service && pytest app/tests/ -v
```

---

## Phase 5: Frontend Employee Search

**Scope:** Redesign employees page with search bar + pagination.
**Depends on:** Phase 4 (backend must be done first).

### 5a. employees.js rewrite
- **File:** `services/frontend/app/static/js/employees.js`
- **Add state:** `search: '', currentPage: 1, totalPages: 1, perPage: 10, total: 0`
- **Update** `loadEmployees()` to call `/api/employees/?skip=...&limit=...&search=...`
- **Handle** paginated `{ items, total, page, per_page, pages }` response.
- **Add** `debouncedSearch()` with 300ms timer.
- **Add** `goToPage(n)` navigation.

### 5b. employees.html redesign
- **File:** `services/frontend/app/templates/pages/employees.html`
- **Add:** Search bar (match `customers.html` style).
- **Add:** Pagination controls (match `customers.html` style).
- **Update:** Table data binding to use items from paginated response.

### Verification
```bash
cd services/frontend && pytest app/tests/ -v
```
Manual test: search + pagination on employees page.

---

## Phase 6: Calendar Day Modal + Job Modal

**Scope:** Add filters to day modal, clean up job form, fix HTTPException format.

### 6a. Day modal filters (client-side)
- **File:** `services/frontend/app/routes/calendar.py` — `day_view()` ~L1172
- **Change:** Also fetch employees via `service_client.fetch_employees(request)`.
  Pass both `events` and `employees` as JSON to template context.
- **File:** `services/frontend/app/templates/partials/day_view.html`
- **Wrap in Alpine.js:** `x-data="{ events: [...], employees: [...], filterEmployee: '', filterStatus: '' }"`
- **Add:** Employee dropdown + status dropdown.
- **Filter:** Events client-side: `x-for="event in filteredEvents"` with computed getter.

### 6b. Job modal cleanup
- **File:** `services/frontend/app/templates/partials/job_modal.html`
- **Remove:** Priority select (~L194-208).
- **Remove:** Estimated duration input (~L300).
- **Clean:** Form preprocessing array (~L93): remove `'estimated_duration'` from coercion list.

### 6c. HTTPException dict → string (Audit #16 — HIGH)
- **File:** `services/job-bl-service/app/api/routes.py` L116, L269, L316
- **Change:** `detail={"message": "...", "conflicts": [...]}` →
  `detail=f"Scheduling conflicts detected: {len(conflicts)} conflict(s)"`
- **Why:** FastAPI's HTTPException `detail` should be a string for consistent error handling
  across all services.

### Verification
```bash
cd services/job-bl-service && pytest app/tests/ -v
cd services/frontend && pytest app/tests/ -v
```
Manual test: calendar day view + job creation/editing.

---

## Phase 7: BL Service Correctness

**Scope:** Fix 3 data correctness bugs across BL services.

### 7a. Impersonation owner_id (Audit #2 — CRITICAL)
- **Files:**
  - `services/job-bl-service/app/api/routes.py` L139
  - `services/user-bl-service/app/api/routes.py` L194
- **Change:** `current_user.owner_id` → `current_user.effective_owner_id` for
  `payload["owner_id"]`.
- **Why:** During impersonation, `owner_id` is `None` (superadmin has no tenant).
  `effective_owner_id` returns the `acting_as` owner_id from the shadow token.
- **Verified:** `CurrentUser.effective_owner_id` property exists in `shared/common/auth.py`.

### 7b. Customer name split fragility (Audit #17 — HIGH)
- **File:** `services/customer-bl-service/app/service_client.py` L79-82
- **Change:** `name.split(" ", 1)` → `name.strip().split(" ", 1)` + guard for
  empty/whitespace-only name.
- **Why:** Leading/trailing spaces cause empty first_name or IndexError.

### 7c. Job creation atomicity (Audit #13 — HIGH)
- **File:** `services/job-db-access-service/app/crud/job.py` L189-224
- **Change:** Replace two separate `db.commit()` calls with:
  `db.add(job)` → `db.flush()` → `db.add(history)` → single `db.commit()`.
- **Also fix:** `update_job_status()` ~L265-293 — same pattern.
- **Why:** If the server crashes between the two commits, the job exists but the
  history record is lost, breaking the audit trail.

### Verification
```bash
cd services/job-db-access-service && pytest tests/ -v
cd services/customer-bl-service && pytest app/tests/ -v
cd services/user-bl-service && pytest app/tests/ -v
cd services/job-bl-service && pytest app/tests/ -v
```

---

## Phase 8: Database Schema Fixes (Alembic Migration)

**Scope:** Fix DateTime types, add job soft-delete, fix nullable constraint.
**⚠️ Do this phase LAST** — after all code changes that depend on the schema.

### 8a. DateTime naive → timezone-aware (Audit #15 — HIGH)
- **Affected models:**
  - `user-db-access-service/app/models/user.py`: `User.created_at`, `User.updated_at`,
    `Company.created_at`, `Company.updated_at`, `Employee.created_at`, `Employee.updated_at`,
    `AuditLog.timestamp`, `PlatformSetting.updated_at`
  - `customer-db-access-service/app/models/customer.py`: `Customer.created_at`,
    `Customer.updated_at`, `CustomerNote.created_at`, `CustomerNote.updated_at`
- **Change:** `DateTime` → `DateTime(timezone=True)`,
  `datetime.utcnow` → `datetime.now(UTC)`.
- **Migration SQL:**
  ```sql
  ALTER COLUMN <col> TYPE TIMESTAMPTZ USING <col> AT TIME ZONE 'UTC';
  ```

### 8b. Job soft-delete (Audit #19 — MEDIUM)
- **File:** `services/job-db-access-service/app/models/job.py`
- **Add:** `is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)`
- **File:** `services/job-db-access-service/app/crud/job.py` L233-244
- **Change:** `delete_job()` from `db.delete(job)` → `job.is_active = False; db.commit()`.
- **Update:** All job queries to filter `is_active == True`.

### 8c. Employee.is_active nullable (Audit #14 — HIGH)
- **File:** `services/user-db-access-service/app/models/user.py` L277
- **Change:** `nullable=True` → `nullable=False`.
- **Migration SQL:**
  ```sql
  UPDATE employees SET is_active = TRUE WHERE is_active IS NULL;
  ALTER COLUMN is_active SET NOT NULL;
  ```

### 8d. Create Alembic migration
- **File:** `services/shared/migrations/versions/XXXX_fix_datetime_softdelete_nullable.py`
- Single migration covering all 3 changes above.
- Must handle existing NULL values before adding NOT NULL constraint.

### Verification
```bash
# Run migration against test DB
docker-compose up -d db
docker-compose run --rm migration-runner

# Run all DB-access service tests
cd services/user-db-access-service && pytest tests/ -v
cd services/job-db-access-service && pytest tests/ -v
cd services/customer-db-access-service && pytest tests/ -v

# Full stack verification
docker-compose up -d --build
```

---

## Phase 9: Rate Limiting + README

**Scope:** Add brute-force protection to auth-service login endpoint.

### 9a. Add rate limiting (Audit #18 — MEDIUM)
- **File:** `services/auth-service/requirements.txt` — add `slowapi`.
- **File:** `services/auth-service/app/main.py` — configure `SlowAPI` limiter with
  Redis-backed storage (falls back to in-memory).
- **File:** `services/auth-service/app/api/routes.py` — add decorators:
  - `/auth/login`: `@limiter.limit("5/minute")` (brute-force protection)
  - `/auth/refresh`: `@limiter.limit("30/minute")`
  - `/auth/verify`: `@limiter.limit("100/minute")`
- **Key function:** Rate limit by client IP (from `X-Forwarded-For` behind NGINX).

### 9b. Update README
- **File:** `README.md`
- **Add** section on rate limiting: endpoints, limits, headers returned (`X-RateLimit-*`).
- **Document** the SlowAPI dependency.

### Verification
```bash
cd services/auth-service && pytest app/tests/ -v
```
Manual test: rapid login attempts → 429 response.

---

## Execution Order & Dependencies

```
Phase 1 ──┐
Phase 2 ──┤  (all independent — can run in parallel)
Phase 3 ──┘
            ↓
Phase 4 ──→ Phase 5  (backend search must exist before frontend)
Phase 6   (independent)
Phase 7   (independent)
            ↓
Phase 8   (Alembic migration — do AFTER all code changes)
Phase 9   (independent)
```

- Phases 1, 2, 3, 6, 7, 9 can all run in parallel.
- Phase 5 depends on Phase 4 being complete.
- Phase 8 should be executed last (migration + model changes together).

---

## Complete File Change List

### Frontend
| File | Changes |
|------|---------|
| `services/frontend/app/static/js/main.js` | XSS fix (Phase 1 ✅) |
| `services/frontend/app/static/js/employees.js` | Full rewrite: search, pagination, await fix (Phases 3, 5) |
| `services/frontend/app/static/js/customers.js` | Race fix, addNote fix, await fix (Phase 3) |
| `services/frontend/app/static/js/calendar.js` | Listener guard, drag cleanup, await fix (Phase 3) |
| `services/frontend/app/static/js/admin.js` | Success message, prompt→modal (Phase 3) |
| `services/frontend/app/templates/base.html` | authFetch mutex, logout form POST (Phase 1 ✅) |
| `services/frontend/app/templates/pages/employees.html` | Search bar, pagination (Phase 5) |
| `services/frontend/app/templates/pages/admin.html` | Reason modal, success display (Phase 3) |
| `services/frontend/app/templates/partials/day_view.html` | Alpine.js filter controls (Phase 6) |
| `services/frontend/app/templates/partials/job_modal.html` | Remove priority + duration (Phase 6) |
| `services/frontend/app/routes/auth.py` | POST logout, cookie attrs (Phase 1 ✅) |
| `services/frontend/app/routes/api_proxy.py` | Generic error messages (Phase 1 ✅) |
| `services/frontend/app/routes/calendar.py` | Fetch employees for day view (Phase 6) |

### Auth Service
| File | Changes |
|------|---------|
| `services/auth-service/app/crud/auth.py` | Blacklist fail-closed (Phase 2) |
| `services/auth-service/app/api/routes.py` | Falsy owner_id fix × 3, rate limiting (Phases 2, 9) |
| `services/auth-service/app/main.py` | SlowAPI setup (Phase 9) |
| `services/auth-service/requirements.txt` | Add slowapi (Phase 9) |

### User Services
| File | Changes |
|------|---------|
| `services/user-db-access-service/app/crud/user.py` | Search + ORDER BY (Phase 4) |
| `services/user-db-access-service/app/api/routes.py` | Search param (Phase 4) |
| `services/user-db-access-service/app/models/user.py` | DateTime + nullable fix (Phase 8) |
| `services/user-bl-service/app/service_client.py` | Search + cache fix (Phase 4) |
| `services/user-bl-service/app/api/routes.py` | Paginated response, effective_owner_id (Phases 4, 7) |
| `services/user-bl-service/app/schemas.py` | EmployeeListResponse (Phase 4) |

### Job Services
| File | Changes |
|------|---------|
| `services/job-db-access-service/app/crud/job.py` | Atomicity fix, soft-delete (Phases 7, 8) |
| `services/job-db-access-service/app/models/job.py` | is_active column (Phase 8) |
| `services/job-bl-service/app/api/routes.py` | HTTPException format, effective_owner_id (Phases 6, 7) |

### Customer Services
| File | Changes |
|------|---------|
| `services/customer-db-access-service/app/models/customer.py` | DateTime fix (Phase 8) |
| `services/customer-bl-service/app/service_client.py` | Name split fix (Phase 7) |

### Infrastructure
| File | Changes |
|------|---------|
| `services/shared/migrations/versions/XXXX_*.py` | New Alembic migration (Phase 8) |
| `README.md` | Rate limiting docs (Phase 9) |

---

## Audit Issue Cross-Reference

| # | Severity | Description | Phase | Status |
|---|----------|-------------|-------|--------|
| 1 | CRITICAL | Token blacklist bypass (fail-open) | 2 | ✅ Code done |
| 2 | CRITICAL | Impersonation owner_id=None in BL services | 7 | ⬜ |
| 3 | CRITICAL | XSS in showNotification() | 1 | ✅ |
| 4 | CRITICAL | Logout CSRF (GET endpoint) | 1 | ✅ |
| 5 | CRITICAL | Proxy leaks internal errors | 1 | ✅ |
| 6 | CRITICAL | Token refresh race condition | 1 | ✅ |
| 7 | CRITICAL | Cookie deletion missing security attrs | 1 | ✅ |
| 8 | HIGH | getUserRole() async not awaited | 3 | ⬜ |
| 9 | HIGH | Event listener stacking on HTMX nav | 3 | ⬜ |
| 10 | HIGH | Customer detail race condition | 3 | ⬜ |
| 11 | HIGH | Missing ORDER BY in employee/user queries | 4 | ⬜ |
| 12 | HIGH | Employee cache not invalidated on update | 4 | ⬜ |
| 13 | HIGH | Job creation + history not atomic | 7 | ⬜ |
| 14 | HIGH | Employee.is_active nullable | 8 | ⬜ |
| 15 | HIGH | DateTime naive vs timezone-aware | 8 | ⬜ |
| 16 | HIGH | HTTPException detail as dict | 6 | ⬜ |
| 17 | HIGH | Customer name split fragility | 7 | ⬜ |
| 18 | MEDIUM | No login rate limiting | 9 | ⬜ |
| 19 | MEDIUM | Hard delete on jobs | 8 | ⬜ |
| 20 | MEDIUM | Falsy owner_id=0 bug | 2 | ✅ Code done |
| 21 | MEDIUM | Drag-and-drop cleanup | 3 | ⬜ |
| 22 | MEDIUM | admin.js success via error field | 3 | ⬜ |
| 23 | MEDIUM | Incomplete addNote() | 3 | ⬜ |
| 24 | MEDIUM | admin.js prompt() UX | 3 | ⬜ |
| 25 | MEDIUM | Hardcoded cookie names | 1 | ✅ |
