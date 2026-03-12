# Notification System Implementation Plan

> **WhatsApp + Email Notifications for the CRM Calendar Platform**
>
> Last Updated: March 12, 2026

---

## Overview

Add notification preferences (WhatsApp / Email checkboxes) to every customer, then build a two-tier WhatsApp integration plus SMTP email for automated reminders. Uses an adapter pattern for messaging providers, making it easy to swap or add providers later.

### Tier Summary

| Tier | Channel | Requires API Key? | How It Works |
|------|---------|:------------------:|--------------|
| **Tier 1** | WhatsApp | No | Click-to-chat links (`wa.me`) — always available, manual send |
| **Tier 2** | WhatsApp | Yes (platform-level) | Meta Cloud API — automated sends, enabled by superadmin |
| **SMTP** | Email | Yes (platform-level) | Async SMTP — automated sends, configured by superadmin |

### Architecture

```
                                    ┌────────────────────────┐
                                    │   notification-service │
                                    │        (8011)          │
                                    │                        │
                                    │  ┌──────────────────┐  │
                                    │  │    Scheduler      │  │
                                    │  │  (background task) │  │
                                    │  └────────┬─────────┘  │
                                    │           │            │
                                    │  ┌────────▼─────────┐  │
                                    │  │  Adapter Factory  │  │
                                    │  └──┬─────┬────┬────┘  │
                                    │     │     │    │       │
                                    │  ┌──▼──┐┌─▼─┐┌─▼──┐   │
                                    │  │wa.me││API ││SMTP│   │
                                    │  │link ││send││send│   │
                                    │  └─────┘└───┘└────┘   │
                                    └────────────────────────┘
                                              │
                          ┌───────────────────┼───────────────────┐
                          ▼                   ▼                   ▼
                   job-bl-service    customer-bl-service    auth-service
                      (8006)             (8007)               (8005)
```

---

## Phase 1: Customer Notification Preferences (DB + API + Frontend)

### Step 1 — Database Migration

- **File:** `services/shared/migrations/versions/20260312_0006_add_notification_prefs.py`
- **Revises:** `0005`
- Add to `customers` table:
  - `notify_whatsapp` BOOLEAN NOT NULL DEFAULT FALSE
  - `notify_email` BOOLEAN NOT NULL DEFAULT FALSE

### Step 2 — Customer DB-Access Model

- **File:** `services/customer-db-access-service/app/models/customer.py`
- Add two columns to `Customer` class:
  ```python
  notify_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
  notify_email: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
  ```

### Step 3 — Customer DB-Access Schemas

- **File:** `services/customer-db-access-service/app/schemas/customer.py`
- Add `notify_whatsapp: bool = False` and `notify_email: bool = False` to:
  - `CustomerBase` (used by Create)
  - `CustomerUpdate` (optional fields)
  - `CustomerResponse` (already inherits from Base — gets them automatically)

### Step 4 — Customer DB-Access CRUD

- **File:** `services/customer-db-access-service/app/crud/customer.py`
- `create_customer()`: add `notify_whatsapp=customer_data.notify_whatsapp, notify_email=customer_data.notify_email` to `Customer()` constructor
- `update_customer()`: no change needed — `model_dump(exclude_unset=True)` + `setattr` loop handles new fields automatically

### Step 5 — Customer BL Schemas

- **File:** `services/customer-bl-service/app/schemas.py`
- Add to `CustomerCreateRequest`: `notify_whatsapp: bool = False`, `notify_email: bool = False`
- Add to `CustomerUpdateRequest`: `notify_whatsapp: bool | None = None`, `notify_email: bool | None = None`
- Add to `CustomerResponse`: `notify_whatsapp: bool = False`, `notify_email: bool = False`

### Step 6 — Customer BL service_client.py

- **File:** `services/customer-bl-service/app/service_client.py`
- **No translation needed** — `notify_whatsapp` and `notify_email` pass through unchanged (same name in BL and DB layers). The `_to_db_payload()` and `_from_db_response()` functions only translate `first_name/last_name ↔ name` and `company ↔ company_name`. New fields flow through `db_data.update(bl_data)` automatically.

### Step 7 — Frontend: Customer Form (checkboxes)

**JavaScript** — `services/frontend/app/static/js/customers.js`:
- Add to `form` object: `notify_whatsapp: false, notify_email: false`
- In `resetForm()`: include the two new fields
- In `openEditModal()`: populate from API data (`this.form.notify_whatsapp = data.notify_whatsapp || false`)
- In `saveCustomer()`: include in payload

**HTML** — `services/frontend/app/templates/pages/customers.html`:
- After the Phone field, add a "Notification Preferences" section:
  - WhatsApp checkbox: disabled when `form.phone` is empty, auto-unchecks when phone cleared
  - Email checkbox: disabled when `form.email` is empty, auto-unchecks when email cleared
- In the detail slide-over contact info section: show small WhatsApp/email notification icons next to the phone/email values when enabled
- In the customer list row (contact column): show tiny green WhatsApp/envelope icons next to contact info when preferences are active

---

## Phase 2: Tier 1 WhatsApp — Click-to-Chat (No API Keys)

### Step 8 — WhatsApp Link Helper (frontend)

- **File:** `services/frontend/app/static/js/customers.js`
- Add `getWhatsAppLink(customer, message)` method:
  - Builds `https://wa.me/{normalizedPhone}?text={encodedMessage}`
- Add `getWhatsAppReminderMessage(customer, job)` method:
  - Fills in template like *"Hi {first_name}, reminder: your {job_title} is on {date} at {time}"*
- Phone normalization: strip spaces/dashes/parens, handle Irish +353 and 08x formats

### Step 9 — WhatsApp Button on Customer Detail Panel

- **File:** `services/frontend/app/templates/pages/customers.html`
- In the contact info section (after phone row): add a green WhatsApp button
  - `x-show="selectedCustomer?.phone"` — only shown when phone exists
  - Opens `wa.me` link in new tab with pre-filled greeting
- In the recent jobs section: add "WhatsApp" button per job
  - Pre-fills a message about that specific job (date, time, title)
  - Uses `getWhatsAppReminderMessage()` helper

### Step 10 — WhatsApp Button on Calendar Job Cards

- **File:** `services/frontend/app/templates/pages/calendar.html` (or partials)
- On each job card/modal that shows customer info: add WhatsApp icon button
- Only shown when job has a customer with a phone number
- Pre-fills message based on job status (scheduled / in_progress / completed)

---

## Phase 3: Notification Service + Message Adapter Pattern

### Step 11 — Create notification-service Skeleton

New directory: `services/notification-service/`

```
services/notification-service/
├── Dockerfile
├── requirements.txt          # aiosmtplib, httpx, fastapi, etc.
├── pytest.ini
└── app/
    ├── __init__.py
    ├── main.py               # FastAPI app, health endpoint, port 8011
    ├── schemas.py             # Request/response schemas
    ├── service_client.py      # HTTP client to job-bl, customer-bl, auth-service
    ├── dependencies.py        # Auth dependency (JWT verify via auth-service)
    ├── adapters/
    │   ├── __init__.py        # Adapter factory + registry
    │   ├── base.py            # Abstract MessageAdapter interface
    │   ├── whatsapp_link.py   # Tier 1 — wa.me link generator
    │   ├── whatsapp_api.py    # Tier 2 — Meta Cloud API sender
    │   └── email_smtp.py      # Async SMTP sender
    ├── crud/
    │   └── notification.py    # Notification log CRUD
    ├── logic/
    │   └── scheduler.py       # Background reminder scheduler
    ├── templates/             # Email HTML templates
    ├── api/
    │   └── routes.py          # API endpoints
    └── tests/
        ├── conftest.py
        └── test_routes.py
```

### Step 12 — Message Adapter Interface

```python
# services/notification-service/app/adapters/base.py
class MessageAdapter(ABC):
    @abstractmethod
    async def send(
        self, to: str, subject: str | None, body: str, template_vars: dict
    ) -> SendResult:
        ...

    @abstractmethod
    def get_channel_name(self) -> str:
        # Returns "whatsapp" or "email"
        ...
```

**Adapter implementations:**

| Adapter | Channel | Behaviour |
|---------|---------|-----------|
| `WhatsAppLinkAdapter` | whatsapp | Returns a `SendResult` with `action="open_link"` and the `wa.me` URL |
| `WhatsAppApiAdapter` | whatsapp | Calls Meta Cloud API `graph.facebook.com/v21.0/{phone_number_id}/messages` |
| `EmailSmtpAdapter` | email | Uses `aiosmtplib` for async SMTP, supports TLS, HTML + plain text |

**Factory:**

```python
# services/notification-service/app/adapters/__init__.py
ADAPTER_REGISTRY = {
    "whatsapp_link": WhatsAppLinkAdapter,
    "whatsapp_api": WhatsAppApiAdapter,
    "email_smtp": EmailSmtpAdapter,
}

def get_adapter(channel: str, config: dict) -> MessageAdapter:
    return ADAPTER_REGISTRY[channel](config)
```

### Step 13 — Notification Log Table (DB Migration)

- **File:** `services/shared/migrations/versions/20260312_0007_add_notification_log.py`
- New `notification_log` table:

| Column | Type | Notes |
|--------|------|-------|
| `id` | BIGSERIAL | Primary key |
| `organization_id` | INT | FK → organizations(id) |
| `job_id` | INT | FK → jobs(id) |
| `customer_id` | INT | FK → customers(id) |
| `channel` | VARCHAR(20) | `"whatsapp"` or `"email"` |
| `notification_type` | VARCHAR(50) | `"reminder_24h"`, `"reminder_1h"`, `"on_the_way"`, `"completed"` |
| `status` | VARCHAR(20) | `"pending"`, `"sent"`, `"delivered"`, `"failed"` |
| `recipient` | VARCHAR(255) | Phone number or email address |
| `message_body` | TEXT | Full message content |
| `error_message` | TEXT | Nullable — populated on failure |
| `sent_at` | TIMESTAMPTZ | Nullable — populated on successful send |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() |

**Indexes:**
- `(organization_id, job_id)` — dedup queries
- `(organization_id, created_at)` — dashboard queries

### Step 14 — Notification CRUD + Scheduling Logic

**CRUD** — `services/notification-service/app/crud/notification.py`:
- `get_pending_reminders(db, reminder_type, hours_before)` — finds jobs due for reminder
- `create_notification_log(db, ...)` — writes to notification_log
- `has_been_notified(db, job_id, notification_type, channel)` — dedup check

**Scheduler** — `services/notification-service/app/logic/scheduler.py`:
- `process_reminders()` — main scheduler loop:
  1. Query jobs starting within 24h (or 1h) that haven't been notified
  2. For each job: load customer → check preferences → send via adapter → log result
- Called by a background task in `main.py` (using `asyncio.create_task` + `asyncio.sleep` loop)

### Step 15 — Notification API Endpoints

- **File:** `services/notification-service/app/api/routes.py`

| Route | Method | Purpose |
|-------|--------|---------|
| `/api/v1/notifications/pending` | GET | List jobs needing manual WhatsApp send (Tier 1 dashboard) |
| `/api/v1/notifications/{job_id}/mark-sent` | POST | Mark a Tier 1 notification as manually sent |
| `/api/v1/notifications/log` | GET | Paginated notification history for the tenant |
| `/api/v1/notifications/send-test` | POST | Test email/WhatsApp configuration |

All endpoints require JWT auth and are tenant-scoped by `owner_id`.

---

## Phase 4: Email (SMTP) Integration

### Step 16 — SMTP Configuration

- **File:** `services/shared/common/config.py`
  - Add settings: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME`, `SMTP_USE_TLS`
  - All env-var driven, defaults to empty (disabled)
- **File:** `docker-compose.yml`
  - Add env vars to notification-service container
  - Optionally add Mailhog container for dev/testing (catches all outgoing email)

### Step 17 — Email Templates

- **Directory:** `services/notification-service/app/templates/`

| Template | Purpose | Variables |
|----------|---------|-----------|
| `reminder.html` | Appointment reminder | `{customer_name}`, `{job_title}`, `{date}`, `{time}`, `{company_name}` |
| `on_the_way.html` | Technician en route | `{customer_name}`, `{technician_name}`, `{eta}` |
| `completed.html` | Job completed summary | `{customer_name}`, `{job_title}`, `{company_name}` |

Templates use simple string formatting — no Jinja2 dependency required.

### Step 18 — Wire Email into Scheduler

- The scheduler from Step 14 already checks `customer.notify_email`
- If true and email is filled: uses `EmailSmtpAdapter` to send
- Both channels fire independently — a customer can receive WhatsApp **AND** email

---

## Phase 5: Tier 2 WhatsApp — Platform-Managed API (Superadmin-Enabled)

### Step 19 — Platform Settings for WhatsApp

Use the existing `admin-bl-service` platform settings key-value store:

| Setting Key | Description | Default |
|------------|-------------|---------|
| `whatsapp.tier2_enabled` | Master toggle for Tier 2 | `false` |
| `whatsapp.phone_number_id` | Meta Cloud API phone number ID | — |
| `whatsapp.business_account_id` | Meta WABA ID | — |
| `whatsapp.api_token` | Encrypted access token | — |
| `whatsapp.monthly_limit` | Max messages per org per month | `1000` |

- **File:** `services/admin-bl-service/app/api/routes.py` — already has platform settings CRUD
- **File:** `services/frontend/app/templates/pages/admin.html` — add WhatsApp config section to admin Settings tab

### Step 20 — Wire Tier 2 into Scheduler

In `scheduler.py`: check platform setting `whatsapp.tier2_enabled`:
- If **true** → use `WhatsAppApiAdapter` (auto-sends via Meta API)
- If **false** → use `WhatsAppLinkAdapter` (generates link for manual send dashboard)

The adapter swap is one line:
```python
adapter = get_adapter("whatsapp_api" if tier2_enabled else "whatsapp_link", config)
```

### Step 21 — Notification Dashboard (Frontend)

- When **Tier 1**: show banner *"X customers need reminders today"* with list + WhatsApp buttons
- When **Tier 2**: show banner *"X reminders sent automatically today"* with delivery status
- **File:** `services/frontend/app/routes/api_proxy.py` — add `/api/notifications/*` → `notification-service:8011`
- **File:** `services/nginx/nginx.conf` — add routing for notification-service

---

## Phase 6: Org-Level Notification Settings

### Step 22 — Settings Page Notification Tab

- **File:** `services/frontend/app/templates/pages/settings.html`
- New section in Organisation tab (or new "Notifications" sub-section):
  - **Notification Timing** — checkboxes: 24 hours before, 1 hour before
  - **WhatsApp Message Template** — editable textarea with variable hints
  - **Email Subject Template** — editable text input
  - **Default for new customers** — WhatsApp enabled by default, Email enabled by default
- These store as company-level settings (extend company table or use a JSON `notification_settings` column)

---

## Files to Modify

| File | Change |
|------|--------|
| `services/shared/migrations/versions/` | 2 new migrations (notification prefs + notification_log) |
| `services/customer-db-access-service/app/models/customer.py` | Add 2 boolean columns |
| `services/customer-db-access-service/app/schemas/customer.py` | Add fields to Base / Update / Response |
| `services/customer-db-access-service/app/crud/customer.py` | Add fields to `create_customer()` |
| `services/customer-bl-service/app/schemas.py` | Add fields to Create / Update / Response |
| `services/customer-bl-service/app/service_client.py` | No change (fields pass through) |
| `services/frontend/app/static/js/customers.js` | Form state, resetForm, openEditModal, saveCustomer, WhatsApp link helpers |
| `services/frontend/app/templates/pages/customers.html` | Checkboxes in form, icons in list/detail, WhatsApp buttons |
| `services/frontend/app/templates/pages/calendar.html` | WhatsApp buttons on job cards |
| `services/frontend/app/routes/api_proxy.py` | Add notification-service proxy route |
| `services/nginx/nginx.conf` | Add notification-service routing |
| `services/shared/common/config.py` | SMTP + notification service URL settings |
| `docker-compose.yml` | Add notification-service container |
| `services/frontend/app/templates/pages/settings.html` | Notification timing preferences |
| `services/frontend/app/static/js/settings.js` | Notification settings state |

## Files to Create

| File | Purpose |
|------|---------|
| `services/notification-service/` | Full new service with adapter pattern |
| `services/shared/migrations/versions/20260312_0006_add_notification_prefs.py` | Customer notification preference columns |
| `services/shared/migrations/versions/20260312_0007_add_notification_log.py` | Notification log table |

---

## Verification & Testing

| # | Type | Description |
|---|------|-------------|
| 1 | Unit | customer-db-access: create/update customer with notification prefs, verify they persist and return |
| 2 | Unit | customer-bl: create/update pass through notification prefs correctly |
| 3 | Unit | frontend: customer form has notification checkboxes, checkboxes disabled when contact field empty |
| 4 | Unit | notification-service: adapter interface tests, scheduler logic, dedup check, SMTP send mock |
| 5 | Integration | Create customer with `notify_whatsapp=true` → schedule job → verify notification_log entry created |
| 6 | Manual | Tier 1: click WhatsApp button on customer → opens `wa.me` with correct pre-filled message |
| 7 | Manual | Email: configure SMTP (Mailhog in dev) → schedule job → verify email received |
| 8 | Manual | Tier 2 (when enabled): schedule job → verify WhatsApp API called → delivery receipt logged |
| 9 | Security | SMTP credentials + WhatsApp tokens never returned in API responses |
| 10 | Security | Tenant A's notification log invisible to tenant B |

---

## Design Decisions

| Decision | Rationale |
|----------|-----------|
| `notify_whatsapp` / `notify_email` live on the customer record (not a separate table) | Simple, no joins needed, customer owns their preferences |
| Notification fields pass through BL translation unchanged | Same name in both layers — no mapping needed |
| Tier 1 is purely frontend | No new backend service needed, ships immediately |
| Tier 2 + Email require the notification-service (port 8011) | Adds automated scheduling, logging, and delivery tracking |
| Single notification-service with adapter pattern (not separate WhatsApp + Email services) | They share scheduling, dedup, customer preference checks, tenant isolation — differ only in the final send call |
| Scheduler uses asyncio background task (not Celery/Redis queue) | Keeps it simple, matches existing patterns in the codebase |
| Email uses `aiosmtplib` for async SMTP | Non-blocking, fits the FastAPI async model |
| Platform settings for Tier 2 WhatsApp use existing admin key-value store | No new admin endpoints needed |

---

## User Stories

### Employee / Technician
- See WhatsApp icon next to customer phone numbers — one tap to open chat
- Before heading to a job, click "Send Reminder" → WhatsApp opens with pre-filled message
- Toggle notification preferences per customer when creating/editing

### Admin / Owner
- View notification log to see what was sent and when
- Configure notification timing (24h before, 1h before)
- Customise message templates with company branding
- Set defaults for new customers (WhatsApp on, email on)

### Platform Superadmin
- Enable/disable Tier 2 WhatsApp for the entire platform
- Configure Meta Cloud API credentials
- Set monthly message limits per organisation
- Monitor delivery rates across all tenants

### Customer (End Recipient)
- Receives a WhatsApp message or email before their appointment
- Message includes job title, date, time, and company name
- Can reply directly via WhatsApp (Tier 2) or call back
