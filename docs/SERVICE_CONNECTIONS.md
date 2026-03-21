# Service Connection Map

> Complete inter-service dependency map for all 13 deployable units.

---

## Data Access Layer — PostgreSQL only

| Service | Port | Connects To |
|---------|------|-------------|
| user-db-access-service | 8001 | PostgreSQL |
| customer-db-access-service | 8002 | PostgreSQL |
| job-db-access-service | 8003 | PostgreSQL |

All three are pure CRUD services. No HTTP calls to any other service, no Redis.

---

## Business Logic Layer

### auth-service (:8005)

| Target | Why |
|--------|-----|
| user-db-access-service | Authenticate credentials, fetch user profiles, update passwords, write audit logs |
| PostgreSQL | Refresh tokens & token blacklist tables |
| Redis (db0) | Fast token blacklist lookups |

### user-bl-service (:8004)

| Target | Why |
|--------|-----|
| auth-service | JWT verification on every request |
| user-db-access-service | All user/employee/company/org CRUD, permissions, audit logs, GDPR export & anonymisation |
| Redis (db1) | Cache users, employees, companies, permissions |

### job-bl-service (:8006)

| Target | Why |
|--------|-----|
| auth-service | JWT verification |
| job-db-access-service | All job CRUD, calendar, queue, assignments |
| customer-db-access-service | Validate customer belongs to tenant on job creation; enrich jobs with customer name |
| user-db-access-service | Enrich jobs with assigned employee name; permission checks |
| maps-access-service | Geocode job address/eircode → lat/lng on create & update |
| notification-service | Fire-and-forget welcome message on job creation |
| Redis (db2) | Cache jobs, calendar, queue responses |

### customer-bl-service (:8007)

| Target | Why |
|--------|-----|
| auth-service | JWT verification |
| customer-db-access-service | All customer & notes CRUD, GDPR export & anonymisation |
| job-db-access-service | Fetch recent jobs for customer detail enrichment |
| user-db-access-service | Permission checks via auth dependency |
| maps-access-service | Geocode customer address/eircode on create & update |
| Redis (db3) | Cache customers, notes |

### admin-bl-service (:8008)

| Target | Why |
|--------|-----|
| auth-service | JWT verification |
| user-db-access-service | Org CRUD, audit logs, platform settings, cross-tenant user management |

### notification-service (:8011)

| Target | Why |
|--------|-----|
| auth-service | JWT verification (API routes) + daily expired token cleanup (housekeeping) |
| user-db-access-service | Auth dependency user lookups + audit log cleanup + GDPR anonymisation processing |
| job-bl-service | Fetch calendar/job data for reminders (API routes, with JWT) |
| customer-bl-service | Fetch customer contact info & consent (API routes, with JWT) |
| job-db-access-service | Scheduler fetches upcoming jobs directly (no JWT — background daemon) |
| customer-db-access-service | Scheduler fetches customer consent directly (no JWT — background daemon) |
| admin-bl-service | Resolve SMTP/WhatsApp config & org notification overrides |
| PostgreSQL | `notification_log` table for send history & retry state |
| Redis (db6) | Scheduler distributed lock, rate-limit dedup keys |
| Twilio API (external) | WhatsApp message delivery |
| SMTP server (external) | Email delivery |

> **Note:** The notification service is the only service that talks to both BL and DA layers.
> API routes go through BL (with JWT auth). The background scheduler goes directly to DA
> services because it has no user context / JWT — see `PRESENTATION_DEEP_DIVE.md` §1.8.

---

## Access / Gateway Layer

### maps-access-service (:8009)

| Target | Why |
|--------|-----|
| Google Maps Geocoding API (external) | Forward/reverse geocoding |
| Redis (db5) | Cache geocode results for 7 days |

No internal service connections — pure external API wrapper.

### frontend (:8000)

| Target | Why |
|--------|-----|
| auth-service | Login, logout, refresh, impersonation, get current user |
| user-bl-service | Employees, company, permissions, audit logs |
| job-bl-service | Calendar, jobs, queue |
| customer-bl-service | Customers, notes |
| admin-bl-service | Superadmin operations |
| notification-service | Notification management |
| maps-access-service | Geocoding, eircode lookup |

Proxies all API calls to BL services. No direct DB or Redis.

### NGINX (gateway, port 80)

| Target | Why |
|--------|-----|
| All BL services + frontend | Reverse proxy routing, rate limiting, security headers |

Blocks direct access to DA services (`/api/v1/internal/*` → 403).

---

## Redis DB Allocation

| DB | Service | Purpose |
|----|---------|---------|
| 0 | auth-service | Token blacklist |
| 1 | user-bl-service | User/employee/company cache |
| 2 | job-bl-service | Job/calendar/queue cache |
| 3 | customer-bl-service | Customer/notes cache |
| 4 | (platform settings) | Settings cache |
| 5 | maps-access-service | Geocode result cache (7-day TTL) |
| 6 | notification-service | Scheduler lock & dedup keys |
