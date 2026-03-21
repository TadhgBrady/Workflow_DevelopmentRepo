# Record of Processing Activities (ROPA)

> **GDPR Article 30** — Controllers shall maintain a record of processing activities under their responsibility.

## Controller Information

| Field | Value |
|-------|-------|
| Controller | Organisation operating the Workflow Platform instance |
| Contact | Organisation administrator |
| Data Protection Officer | Contact via organisation administrator (if applicable) |

---

## Processing Activity: User Account Management

| Field | Detail |
|-------|--------|
| **Purpose** | Authenticate & authorise platform users |
| **Categories of Data Subjects** | Employees & administrators of the business using the platform |
| **Categories of Personal Data** | Email, first/last name, phone (optional), role, hashed password |
| **Legal Basis** | Art. 6(1)(b) — Contractual necessity; Art. 6(1)(f) — Legitimate interest |
| **Recipients** | Internal (user-db-access-service, auth-service) |
| **Transfers to Third Countries** | None (AWS Ireland/EU region); Twilio/Google as sub-processors — see DPAs |
| **Retention Period** | Active while account is active; anonymised on request (72 h grace period) |
| **Technical Measures** | Bcrypt hashed passwords, JWT HttpOnly cookies, RBAC, TLS, audit trail |

## Processing Activity: Customer Relationship Management

| Field | Detail |
|-------|--------|
| **Purpose** | Manage customer contacts, schedule jobs, deliver notifications |
| **Categories of Data Subjects** | Customers of the business operating the platform |
| **Categories of Personal Data** | Name, email, phone, address, Eircode, geolocation (derived), company name |
| **Legal Basis** | Art. 6(1)(b) — Contractual necessity; Art. 6(1)(a) — Consent (notifications) |
| **Recipients** | Internal (customer-db-access-service, job-bl-service, notification-service) |
| **Sub-Processors** | Twilio (WhatsApp), Google Maps (geocoding), SMTP provider (email) |
| **Retention Period** | Active while customer is active; anonymised on owner/admin request (immediate) |
| **Technical Measures** | Multi-tenant isolation (owner_id), TLS, role-based access, audit trail |

## Processing Activity: Job Scheduling

| Field | Detail |
|-------|--------|
| **Purpose** | Schedule, assign, and track field-service jobs |
| **Categories of Data Subjects** | Customers (indirectly — via job addresses), employees (assigned workers) |
| **Categories of Personal Data** | Job address, assigned employee, schedule times, completion notes |
| **Legal Basis** | Art. 6(1)(b) — Contractual necessity |
| **Recipients** | Internal (job-db-access-service, notification-service) |
| **Retention Period** | Retained while active; removed when associated customer is anonymised |
| **Technical Measures** | Multi-tenant isolation, RBAC permissions |

## Processing Activity: Notifications (WhatsApp / Email)

| Field | Detail |
|-------|--------|
| **Purpose** | Send appointment reminders and job updates to customers |
| **Categories of Data Subjects** | Customers with notifications enabled |
| **Categories of Personal Data** | Phone number (WhatsApp), email address, message content |
| **Legal Basis** | Art. 6(1)(a) — Explicit opt-in per customer (notify_whatsapp, notify_email flags) |
| **Recipients** | Twilio (WhatsApp delivery), SMTP provider (email delivery) |
| **Retention Period** | Notification logs: 90 days (auto-deleted); recipient data hashed in logs |
| **Technical Measures** | Notification credentials encrypted (Fernet), TLS, deduplication checks |

## Processing Activity: Audit Logging

| Field | Detail |
|-------|--------|
| **Purpose** | Security monitoring, compliance, incident investigation |
| **Categories of Data Subjects** | All platform users (admins, employees, owners) |
| **Categories of Personal Data** | User ID, email (denormalised), action performed, IP address, timestamp |
| **Legal Basis** | Art. 6(1)(f) — Legitimate interest (security & compliance) |
| **Recipients** | Internal (user-db-access-service) |
| **Retention Period** | 730 days (2 years), then auto-deleted; scrubbed on user anonymisation |
| **Technical Measures** | Immutable entries (no update/delete API), multi-tenant scoping |

## Processing Activity: Geolocation (Google Maps)

| Field | Detail |
|-------|--------|
| **Purpose** | Convert customer addresses to coordinates for map display & routing |
| **Categories of Data Subjects** | Customers with recorded addresses |
| **Categories of Personal Data** | Address, Eircode → latitude/longitude |
| **Legal Basis** | Art. 6(1)(f) — Legitimate interest (service delivery optimisation) |
| **Recipients** | Google Maps Platform (sub-processor) |
| **Retention Period** | Stored with customer record; removed on anonymisation |
| **Technical Measures** | Server-side API key, TLS |

---

## Technical & Organisational Measures (Art. 32)

| Measure | Implementation |
|---------|---------------|
| **Encryption in transit** | TLS/HTTPS for all endpoints (enforced via NGINX / cert-manager) |
| **Encryption at rest** | AWS RDS encryption, ElastiCache encryption |
| **Access controls** | RBAC with 6 roles (superadmin → viewer), permission-gated UI & API |
| **Multi-tenant isolation** | `owner_id` column on all tenant tables, enforced at BL layer |
| **Password security** | Bcrypt hashing, minimum 8 characters |
| **Token security** | JWT with 30-min access / 7-day refresh, HttpOnly+Secure+SameSite cookies |
| **Credential encryption** | Notification credentials encrypted with Fernet (AES-128-CBC) |
| **Audit trail** | Comprehensive logging of admin/owner actions, immutable entries |
| **Data minimisation** | Automatic retention cleanup (90d notifications, 730d audit logs) |
| **CORS** | Configurable via `CORS_ORIGINS` environment variable |

---

*Last updated: 21 March 2026*
