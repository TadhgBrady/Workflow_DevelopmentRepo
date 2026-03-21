# Notification System Implementation Plan

> **WhatsApp + Email Notifications for the CRM Calendar Platform**
>
> Last Updated: March 19, 2026 (Revision 3 — switched to Twilio for WhatsApp)

---

## Revision History

| Date | Version | Notes |
|------|---------|-------|
| 2026-03-12 | v1 | Initial plan — 6 phases, 22 steps |
| 2026-03-19 | v2 | Critical fixes: Meta template messages, scheduler dedup lock, `owner_id` consistency, retry mechanism, webhook for delivery receipts, phone normalization in backend, timezone handling, GDPR opt-out, token encryption, email deliverability guidance. Added WhatsApp configuration detail. |
| 2026-03-19 | v3 | Switched Tier 2 WhatsApp provider from direct Meta Cloud API to **Twilio** — simpler auth (Account SID + Auth Token), official Python SDK, Twilio Sandbox for instant testing, flat webhook format, no System User token refresh needed. Adapter pattern makes this a clean swap. |

---

## Overview

Add notification preferences (WhatsApp / Email checkboxes) to every customer, then build a two-tier WhatsApp integration plus SMTP email for automated reminders. Uses an adapter pattern for messaging providers, making it easy to swap or add providers later.

### Tier Summary

| Tier | Channel | Requires API Key? | How It Works |
|------|---------|:------------------:|--------------|
| **Tier 1** | WhatsApp | No | Click-to-chat links (`wa.me`) — always available, manual send |
| **Tier 2** | WhatsApp | Yes (platform-level) | Twilio WhatsApp API with pre-approved templates — automated sends, enabled by superadmin |
| **SMTP** | Email | Yes (platform-level) | Async SMTP — automated sends, configured by superadmin |

### Architecture

```
                                    ┌─────────────────────────────┐
                                    │     notification-service    │
                                    │          (8011)             │
                                    │                             │
                                    │  ┌────────────────────────┐ │
                                    │  │  Scheduler (bg task)   │ │
                                    │  │  + Redis Distributed   │ │
                                    │  │    Lock (dedup)        │ │
                                    │  └──────────┬─────────────┘ │
                                    │             │               │
                                    │  ┌──────────▼─────────────┐ │
                                    │  │    Adapter Factory      │ │
                                    │  └──┬──────┬──────┬───────┘ │
                                    │     │      │      │         │
                                    │  ┌──▼──┐┌──▼────┐┌──▼────┐ │
                                    │  │wa.me││Twilio ││ SMTP  │ │
                                    │  │link ││WhatsAp││ Email │ │
                                    │  └─────┘└──┬────┘└───────┘ │
                                    │            │               │
                                    │            │               │
                                    │  ┌─────────▼────────────┐  │
                                    │  │  Webhook receiver     │  │
                                    │  │  (delivery receipts)  │  │
                                    │  └──────────────────────┘  │
                                    └─────────────────────────────┘
                                              │
                          ┌───────────────────┼───────────────────┐
                          ▼                   ▼                   ▼
                   job-bl-service    customer-bl-service    auth-service
                      (8006)             (8007)               (8005)
```

### Cross-Cutting Concerns (v2 additions)

| Concern | Solution |
|---------|----------|
| **Scheduler dedup** | Redis distributed lock (`SET NX EX`) — only one instance runs the scheduler loop at a time |
| **Retry** | Failed sends retried up to 3× with exponential backoff (5s → 25s → 125s), then marked `failed` |
| **Tenant isolation** | All queries filtered by `owner_id` (consistent with the rest of the codebase) |
| **Phone normalisation** | Shared `normalize_phone_e164()` utility used by both frontend JS and notification-service Python |
| **Timezone** | Reminder timing uses job `start_time` (UTC in DB). Message display times converted to org timezone (`Europe/Dublin` default) |
| **GDPR** | All outbound messages include opt-out instruction. Customer `notify_whatsapp`/`notify_email` = consent record |
| **Secrets** | Twilio Auth Token + SMTP password encrypted at rest using Fernet (key from `NOTIFICATION_ENCRYPTION_KEY` env var) before storage in `platform_settings` |
| **Email deliverability** | Production deployment requires SPF + DKIM DNS records. Plan provides setup guidance in Phase 4 |
| **Twilio templates** | Tier 2 uses Twilio Content Templates (pre-approved WhatsApp message templates). Template SIDs stored in platform settings. Twilio handles Meta approval process. |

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
├── requirements.txt          # twilio, aiosmtplib, httpx, fastapi, cryptography, etc.
├── pytest.ini
└── app/
    ├── __init__.py
    ├── main.py               # FastAPI app, health endpoint, port 8011
    ├── schemas.py             # Request/response schemas
    ├── service_client.py      # HTTP client to job-bl, customer-bl, auth-service
    ├── dependencies.py        # Auth dependency (JWT verify via auth-service)
    ├── encryption.py          # Fernet encrypt/decrypt for API tokens
    ├── phone.py               # E.164 phone normalisation (Irish +353/08x formats)
    ├── adapters/
    │   ├── __init__.py        # Adapter factory + registry
    │   ├── base.py            # Abstract MessageAdapter interface
    │   ├── whatsapp_link.py   # Tier 1 — wa.me link generator
    │   ├── whatsapp_twilio.py  # Tier 2 — Twilio WhatsApp sender (content templates)
    │   └── email_smtp.py      # Async SMTP sender
    ├── crud/
    │   └── notification.py    # Notification log CRUD
    ├── logic/
    │   └── scheduler.py       # Background reminder scheduler + Redis lock
    ├── templates/             # Email HTML templates
    ├── api/
    │   ├── routes.py          # API endpoints
    │   └── webhooks.py        # Twilio StatusCallback webhook receiver
    └── tests/
        ├── conftest.py
        ├── test_routes.py
        ├── test_adapters.py
        └── test_scheduler.py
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
| `WhatsAppTwilioAdapter` | whatsapp | Calls Twilio WhatsApp API using Content Templates. Uses `twilio` Python SDK. |
| `EmailSmtpAdapter` | email | Uses `aiosmtplib` for async SMTP, supports TLS, HTML + plain text |

**Factory:**

```python
# services/notification-service/app/adapters/__init__.py
ADAPTER_REGISTRY = {
    "whatsapp_link": WhatsAppLinkAdapter,
    "whatsapp_twilio": WhatsAppTwilioAdapter,
    "email_smtp": EmailSmtpAdapter,
}

def get_adapter(channel: str, config: dict) -> MessageAdapter:
    return ADAPTER_REGISTRY[channel](config)
```

### Step 13 — Notification Log Table (DB Migration)

- **File:** `services/shared/migrations/versions/20260319_0007_add_notification_log.py`
- New `notification_log` table:

| Column | Type | Notes |
|--------|------|-------|
| `id` | BIGSERIAL | Primary key |
| `owner_id` | INT | Tenant isolation — matches `owner_id` convention used across all other tables |
| `job_id` | INT | FK → jobs(id), nullable (test sends have no job) |
| `customer_id` | INT | FK → customers(id), nullable |
| `channel` | VARCHAR(20) | `"whatsapp"` or `"email"` |
| `notification_type` | VARCHAR(50) | `"reminder_24h"`, `"reminder_1h"`, `"on_the_way"`, `"completed"`, `"test"` |
| `status` | VARCHAR(20) | `"pending"`, `"sent"`, `"delivered"`, `"read"`, `"failed"` |
| `recipient` | VARCHAR(255) | Phone number (E.164) or email address |
| `message_body` | TEXT | Full message content or template name |
| `external_message_id` | VARCHAR(255) | Nullable — provider message ID for delivery tracking (Twilio `SM...` SID, SMTP Message-ID) |
| `error_message` | TEXT | Nullable — populated on failure |
| `retry_count` | SMALLINT | DEFAULT 0 — incremented on each retry |
| `next_retry_at` | TIMESTAMPTZ | Nullable — when the next retry attempt should happen |
| `sent_at` | TIMESTAMPTZ | Nullable — populated on successful send |
| `delivered_at` | TIMESTAMPTZ | Nullable — populated when delivery receipt received |
| `created_at` | TIMESTAMPTZ | DEFAULT NOW() |

**Indexes:**
- `(owner_id, job_id)` — dedup queries
- `(owner_id, created_at)` — dashboard queries
- `(status, next_retry_at)` — retry queue queries
- `(external_message_id)` — webhook receipt lookup

> **v2 fix:** Changed `organization_id` → `owner_id` to match the convention used by `customers`, `jobs`, `users`, and all other tables. Added `external_message_id`, `retry_count`, `next_retry_at`, `delivered_at` to support delivery tracking and retry logic.

### Step 14 — Notification CRUD + Scheduling Logic

**CRUD** — `services/notification-service/app/crud/notification.py`:
- `get_pending_reminders(db, reminder_type, hours_before)` — finds jobs due for reminder
- `create_notification_log(db, ...)` — writes to notification_log
- `has_been_notified(db, job_id, notification_type, channel)` — dedup check
- `get_retryable_notifications(db)` — finds failed sends where `retry_count < 3` and `next_retry_at <= NOW()`
- `update_delivery_status(db, external_message_id, status, delivered_at)` — called by webhook handler

**Scheduler** — `services/notification-service/app/logic/scheduler.py`:

```python
import redis.asyncio as aioredis

SCHEDULER_LOCK_KEY = "notification:scheduler:lock"
SCHEDULER_LOCK_TTL = 120  # seconds — must exceed one full loop cycle
POLL_INTERVAL = 60  # seconds between scheduler runs
MAX_RETRIES = 3
BACKOFF_BASE = 5  # seconds: 5, 25, 125

async def scheduler_loop(redis: aioredis.Redis):
    """Main scheduler loop — runs as asyncio background task.
    Uses Redis SET NX EX as a distributed lock to prevent duplicate
    sends when multiple notification-service replicas are running."""
    while True:
        acquired = await redis.set(
            SCHEDULER_LOCK_KEY, "1", nx=True, ex=SCHEDULER_LOCK_TTL
        )
        if acquired:
            try:
                await process_reminders()   # 24h + 1h reminders
                await process_retries()     # retry failed sends
            finally:
                await redis.delete(SCHEDULER_LOCK_KEY)
        await asyncio.sleep(POLL_INTERVAL)

async def process_retries():
    """Pick up failed notifications where retry_count < MAX_RETRIES
    and next_retry_at <= now(). Re-send via adapter, increment count,
    set next_retry_at with exponential backoff if it fails again."""
    ...
```

> **v2 fix:** Scheduler now uses a **Redis distributed lock** (`SET NX EX`) so only one instance processes reminders at a time — safe for Kubernetes with multiple replicas. Added **retry with exponential backoff** (3 attempts: 5s → 25s → 125s) for transient failures.

### Step 15 — Notification API Endpoints

- **File:** `services/notification-service/app/api/routes.py`

| Route | Method | Purpose |
|-------|--------|---------|
| `/api/v1/notifications/pending` | GET | List jobs needing manual WhatsApp send (Tier 1 dashboard) |
| `/api/v1/notifications/{job_id}/mark-sent` | POST | Mark a Tier 1 notification as manually sent |
| `/api/v1/notifications/log` | GET | Paginated notification history for the tenant |
| `/api/v1/notifications/send-test` | POST | Test email/WhatsApp configuration |
| `/api/v1/notifications/webhooks/twilio` | POST | **Public** — Twilio StatusCallback webhook (verified by `RequestValidator`) |

All endpoints except the webhook require JWT auth and are tenant-scoped by `owner_id`.

### Step 15a — Twilio StatusCallback Webhook Receiver

- **File:** `services/notification-service/app/api/webhooks.py`
- **POST** `/api/v1/notifications/webhooks/twilio` — Receives delivery status updates from Twilio
  - Validates request signature using `twilio.request_validator.RequestValidator(auth_token)` — verifies the `X-Twilio-Signature` header
  - Twilio sends flat POST form data with `MessageSid`, `MessageStatus` (`queued`, `sent`, `delivered`, `read`, `failed`, `undelivered`), `ErrorCode` (if failed)
  - Looks up `notification_log` by `external_message_id` (the Twilio `MessageSid`)
  - Updates `status` and `delivered_at` timestamp
  - Ignores unknown message SIDs (idempotent)
  - No GET verification challenge needed (unlike Meta's webhook — Twilio just POSTs directly)

> **Why a webhook?** Without it, Tier 2 notifications are marked "sent" but you never know if they were actually delivered or read. The webhook closes the delivery tracking loop.
> **Why Twilio is simpler here:** Twilio sends a flat form POST with obvious field names (`MessageSid`, `MessageStatus`). Meta sends deeply nested JSON. Twilio's `RequestValidator` is a one-liner; Meta requires manual HMAC-SHA256.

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

### Step 19 — Platform Settings for WhatsApp API

Use the existing `admin-bl-service` platform settings key-value store:

| Setting Key | Description | Default | Encrypted? |
|------------|-------------|---------|:-----------:|
| `whatsapp.tier2_enabled` | Master toggle for Tier 2 | `false` | No |
| `whatsapp.twilio_account_sid` | Twilio Account SID (starts with `AC...`) | — | No |
| `whatsapp.twilio_auth_token` | Twilio Auth Token (Fernet-encrypted at rest) | — | **Yes** |
| `whatsapp.twilio_phone_number` | Twilio WhatsApp-enabled phone number (E.164, e.g. `+14155238886`) | — | No |
| `whatsapp.monthly_limit` | Max messages per org per month | `1000` | No |
| `whatsapp.content_sid_reminder_24h` | Twilio Content Template SID for 24h reminder | — | No |
| `whatsapp.content_sid_reminder_1h` | Twilio Content Template SID for 1h reminder | — | No |
| `whatsapp.content_sid_on_the_way` | Twilio Content Template SID for en-route notification | — | No |
| `whatsapp.content_sid_completed` | Twilio Content Template SID for completion notification | — | No |

**Encrypted fields** are stored via the Fernet utility from Step 12b. The admin PUT endpoint detects keys ending in `.auth_token` and encrypts before storage. The GET endpoint returns `"••••••••"` for encrypted fields (never reveals plaintext).

- **File:** `services/admin-bl-service/app/api/routes.py` — already has platform settings CRUD. Add masking logic for encrypted keys.
- **File:** `services/frontend/app/templates/pages/admin.html` — add WhatsApp config section to admin Settings tab

#### WhatsApp Business Setup Guide (for Admin UI)

The admin page should display a setup checklist when Tier 2 is being configured:

1. **Create a Twilio account** at twilio.com (free trial includes WhatsApp Sandbox)
2. **Activate the Twilio Sandbox for WhatsApp** (for testing) — or request a production WhatsApp-enabled number
3. **Create Content Templates** in the Twilio Console → Messaging → Content Template Builder
   - Twilio submits templates to Meta for approval on your behalf
   - Category: `UTILITY` for all appointment-related messages
   - Use variables like `{{1}}`, `{{2}}` etc. in the template body
   - Example template for 24h reminder: *"Hi {{1}}, this is a reminder from {{5}} that your {{2}} appointment is scheduled for {{3}} at {{4}}."*
4. **Copy the Content Template SIDs** (start with `HX...`) into the platform settings
5. **Copy your Account SID and Auth Token** from the Twilio Console dashboard
6. **Configure the StatusCallback webhook** URL: `https://your-domain.com/api/v1/notifications/webhooks/twilio`
7. **Enter credentials** in the admin panel and enable Tier 2

### Step 20 — Wire Tier 2 into Scheduler

In `scheduler.py`: check platform setting `whatsapp.tier2_enabled`:
- If **true** → use `WhatsAppTwilioAdapter` (auto-sends via Twilio API using content templates)
- If **false** → use `WhatsAppLinkAdapter` (generates link for manual send dashboard)

The adapter swap is one line:
```python
adapter = get_adapter("whatsapp_twilio" if tier2_enabled else "whatsapp_link", config)
```

**Tier 2 send flow (WhatsAppTwilioAdapter):**
```python
from twilio.rest import Client

class WhatsAppTwilioAdapter(MessageAdapter):
    def __init__(self, config: dict):
        self.client = Client(config["account_sid"], config["auth_token"])
        self.from_number = config["phone_number"]  # e.g. "+14155238886"

    async def send(self, to, subject, body, template_name, template_vars, language_code="en"):
        """Send a WhatsApp message via Twilio.
        Uses Content Templates for business-initiated messages."""
        phone_e164 = normalize_phone_e164(to)
        message = self.client.messages.create(
            to=f"whatsapp:{phone_e164}",
            from_=f"whatsapp:{self.from_number}",
            content_sid=template_name,  # Twilio Content Template SID (HX...)
            content_variables=json.dumps(template_vars),
            status_callback="https://your-domain.com/api/v1/notifications/webhooks/twilio"
        )
        return SendResult(
            success=True,
            action="sent",
            message_id=message.sid,  # e.g. "SM..."
            link=None,
            error=None
        )
```

> **Why Twilio is simpler:** 5 lines of code vs 25+ for the Meta Graph API. No manual HTTP calls, no complex nested payloads, no header-based auth. The `twilio` SDK handles retries, serialisation, and error mapping. Auth Token never expires (unlike Meta System User tokens).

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
| `services/frontend/app/static/js/customers.js` | Form state, resetForm, openEditModal, saveCustomer, WhatsApp link helpers, `normalizePhoneE164()` |
| `services/frontend/app/templates/pages/customers.html` | Checkboxes in form, icons in list/detail, WhatsApp buttons |
| `services/frontend/app/templates/pages/calendar.html` | WhatsApp buttons on job cards |
| `services/frontend/app/routes/api_proxy.py` | Add notification-service proxy route + webhook passthrough |
| `services/nginx/nginx.conf` | Add notification-service routing + webhook path |
| `services/shared/common/config.py` | SMTP + notification service URL + `NOTIFICATION_ENCRYPTION_KEY` settings |
| `docker-compose.yml` | Add notification-service + mailhog containers, `NOTIFICATION_ENCRYPTION_KEY` env var |
| `services/frontend/app/templates/pages/settings.html` | Notification timing preferences + timezone selector |
| `services/frontend/app/static/js/settings.js` | Notification settings state |
| `services/admin-bl-service/app/api/routes.py` | Add encrypted-field masking logic for platform settings GET |

## Files to Create

| File | Purpose |
|------|---------|
| `services/notification-service/` | Full new service with adapter pattern, scheduler, webhook receiver |
| `services/notification-service/app/phone.py` | E.164 phone normalisation utility |
| `services/notification-service/app/encryption.py` | Fernet encrypt/decrypt for API tokens |
| `services/notification-service/app/api/webhooks.py` | Twilio StatusCallback webhook receiver |
| `services/shared/migrations/versions/20260319_0006_add_notification_prefs.py` | Customer notification preference columns |
| `services/shared/migrations/versions/20260319_0007_add_notification_log.py` | Notification log table (with retry + delivery tracking columns) |

---

## Verification & Testing

| # | Type | Description |
|---|------|-------------|
| 1 | Unit | customer-db-access: create/update customer with notification prefs, verify they persist and return |
| 2 | Unit | customer-bl: create/update pass through notification prefs correctly |
| 3 | Unit | frontend: customer form has notification checkboxes, checkboxes disabled when contact field empty |
| 4 | Unit | notification-service: adapter interface tests, scheduler logic, dedup check, SMTP send mock |
| 5 | Unit | `normalize_phone_e164()` — handles Irish 08x, +353, international, invalid numbers |
| 6 | Unit | Fernet encryption round-trip for API token storage |
| 7 | Unit | Scheduler Redis lock — second instance cannot acquire lock while first holds it |
| 8 | Unit | Retry logic — failed send increments `retry_count`, sets `next_retry_at` with exponential backoff |
| 9 | Unit | Webhook signature validation — Twilio `RequestValidator` rejects invalid signatures, accepts valid |
| 10 | Integration | Create customer with `notify_whatsapp=true` → schedule job → verify notification_log entry created |
| 11 | Integration | Retry flow — mock adapter failure → verify retry after backoff → mock success → verify status updated |
| 12 | Manual | Tier 1: click WhatsApp button on customer → opens `wa.me` with correct pre-filled message |
| 13 | Manual | Email: configure SMTP (Mailhog in dev) → schedule job → verify email received |
| 14 | Manual | Tier 2 (when enabled): schedule job → verify Twilio API called → delivery receipt logged via webhook |
| 15 | Security | SMTP credentials + Twilio Auth Token never returned in API responses (masked with `••••••••`) |
| 16 | Security | Tenant A's notification log invisible to tenant B |
| 17 | Security | Webhook endpoint validates Twilio `X-Twilio-Signature` — rejects forged requests |
| 18 | GDPR | All outbound messages contain opt-out instruction |

---

## Design Decisions

| Decision | Rationale |
|----------|-----------|
| `notify_whatsapp` / `notify_email` live on the customer record (not a separate table) | Simple, no joins needed, customer owns their preferences |
| Notification fields pass through BL translation unchanged | Same name in both layers — no mapping needed |
| Tier 1 is purely frontend | No new backend service needed, ships immediately |
| Tier 2 + Email require the notification-service (port 8011) | Adds automated scheduling, logging, and delivery tracking |
| Single notification-service with adapter pattern (not separate WhatsApp + Email services) | They share scheduling, dedup, customer preference checks, tenant isolation — differ only in the final send call |
| Scheduler uses asyncio background task + **Redis distributed lock** | Keeps it simple, matches existing patterns, but safe for multi-replica deployments |
| Email uses `aiosmtplib` for async SMTP | Non-blocking, fits the FastAPI async model |
| Platform settings for Tier 2 WhatsApp use existing admin key-value store | No new admin endpoints needed |
| **Twilio for WhatsApp** (not direct Meta Cloud API) | Simpler auth (SID + token, no expiry), official Python SDK, Twilio Sandbox for instant testing, flat webhook format, Twilio handles Meta template approval. Small cost markup (~€0.01/msg) is worth the massive reduction in integration complexity |
| **Twilio Content Templates** for Tier 2 WhatsApp | Meta requires pre-approved templates for business-initiated messages — Twilio manages the approval process via their Content Template Builder |
| **Fernet encryption** for API tokens in platform settings | Tokens stored at rest in PostgreSQL need encryption; Fernet is simple, symmetric, and built into `cryptography` (already a transitive dependency) |
| **Retry with exponential backoff** (3×, 5s base) | Transient failures (network blips, SMTP timeouts) are recoverable — don't lose notifications |
| `owner_id` (not `organization_id`) for notification_log tenant column | Consistent with every other table in the codebase |
| **Webhook for Twilio delivery receipts** | Without it, Tier 2 status is forever "sent" — can never confirm delivery or detect failures. Twilio's `StatusCallback` is simpler than Meta's webhook. |
| **E.164 phone normalisation** in backend + frontend | Meta API requires E.164; wa.me links also work best with it; normalise once, use everywhere |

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
- Configure Twilio credentials (Account SID + Auth Token)
- Set monthly message limits per organisation
- Monitor delivery rates across all tenants

### Customer (End Recipient)
- Receives a WhatsApp message or email before their appointment
- Message includes job title, date, time, and company name (displayed in local timezone)
- Can reply directly via WhatsApp (Tier 2) or call back
- All messages include opt-out instructions (GDPR compliance)

---

## Appendix A: WhatsApp Configuration Reference

### Twilio WhatsApp Setup Checklist

1. **Create a Twilio account** at [twilio.com](https://www.twilio.com) — free trial includes $15 credit and WhatsApp Sandbox
2. **Activate the WhatsApp Sandbox** (for development/testing):
   - Go to Twilio Console → Messaging → Try it out → Send a WhatsApp message
   - Follow the instructions to join the sandbox (send a code from your phone to the Twilio sandbox number)
   - You can now send/receive WhatsApp messages immediately — no Meta verification needed
3. **For production:** Request a Twilio WhatsApp-enabled phone number:
   - Twilio Console → Phone Numbers → Buy a Number → enable WhatsApp
   - Twilio handles the Meta Business verification process for you
4. **Create Content Templates** in Twilio Console → Messaging → Content Template Builder:

| Template Name | Category | Body Text | Content SID |
|--------------|----------|----------|-------------|
| `appointment_reminder_24h` | UTILITY | Hi {{1}}, this is a reminder from {{5}} that your {{2}} appointment is scheduled for {{3}} at {{4}}. To opt out, please let us know. | `HX...` (auto-generated) |
| `appointment_reminder_1h` | UTILITY | Hi {{1}}, just a reminder that your {{2}} with {{5}} starts in about 1 hour at {{3}}. See you soon! To opt out, please let us know. | `HX...` |
| `technician_on_the_way` | UTILITY | Hi {{1}}, {{2}} from {{3}} is on their way to you. Estimated arrival: {{4}}. | `HX...` |
| `job_completed` | UTILITY | Hi {{1}}, your {{2}} with {{3}} has been completed. Thank you for choosing us! | `HX...` |

> **Variable mapping:** {{1}} = customer first name, {{2}} = job title, {{3}} = date or company name (context-dependent), {{4}} = time or ETA, {{5}} = company name
>
> Twilio submits these to Meta for approval on your behalf. Approval typically takes minutes to a few hours.

5. **Copy Account SID + Auth Token** from the Twilio Console dashboard (never expire, unlike Meta System User tokens)
6. **Configure StatusCallback** webhook URL: `https://<your-domain>/api/v1/notifications/webhooks/twilio`
   - Set this per-message in the API call (already handled in the `WhatsAppTwilioAdapter` code)
   - Or set a default in Twilio Console → Phone Numbers → your WhatsApp number → Messaging Configuration

### Twilio Sandbox vs Production

| Feature | Sandbox (free) | Production |
|---------|:-------------:|:----------:|
| Send to any number | Only pre-registered numbers | Yes |
| Content Templates | Not required (freeform OK) | Required (Meta-approved) |
| Custom phone number | No (shared sandbox number) | Yes |
| Delivery receipts | Yes | Yes |
| Cost | Free (trial credit) | ~€0.03-0.08/conversation |
| Meta Business verification | Not needed | Handled by Twilio |

### Twilio Pricing (as of 2026)

| Item | Cost |
|------|------|
| Twilio per-message fee | ~$0.005/msg |
| Meta conversation fee (Utility) | ~$0.02-0.05/conversation |
| Free tier | First 1,000 utility conversations/month free (Meta's policy) |
| **Typical total per reminder** | **~$0.03-0.08** |

### Environment Variables (notification-service)

| Variable | Purpose | Required? |
|----------|---------|-----------|
| `NOTIFICATION_ENCRYPTION_KEY` | Fernet key for encrypting tokens at rest | Yes (generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) |
| `SMTP_HOST` | SMTP server hostname | For email |
| `SMTP_PORT` | SMTP server port (587 for TLS, 1025 for Mailhog) | For email |
| `SMTP_USERNAME` | SMTP login username | For email |
| `SMTP_PASSWORD` | SMTP login password | For email |
| `SMTP_FROM_EMAIL` | Sender email address | For email |
| `SMTP_FROM_NAME` | Sender display name | For email |
| `SMTP_USE_TLS` | Enable STARTTLS (`true`/`false`) | For email |
| `REDIS_URL` | Redis connection for scheduler lock | Yes |

### Docker Compose Service Block

```yaml
notification-service:
  build:
    context: .
    dockerfile: services/notification-service/Dockerfile
  ports:
    - "8011:8011"
  environment:
    DATABASE_URL: postgresql+asyncpg://postgres:postgres@db:5432/workflow_platform
    REDIS_URL: redis://redis:6379/6
    AUTH_SERVICE_URL: http://auth-service:8005
    JOB_BL_SERVICE_URL: http://job-bl-service:8006
    CUSTOMER_BL_SERVICE_URL: http://customer-bl-service:8007
    ADMIN_BL_SERVICE_URL: http://admin-bl-service:8008
    NOTIFICATION_ENCRYPTION_KEY: ${NOTIFICATION_ENCRYPTION_KEY:-generate-a-real-key}
    SMTP_HOST: ${SMTP_HOST:-mailhog}
    SMTP_PORT: ${SMTP_PORT:-1025}
    SMTP_USERNAME: ${SMTP_USERNAME:-}
    SMTP_PASSWORD: ${SMTP_PASSWORD:-}
    SMTP_FROM_EMAIL: ${SMTP_FROM_EMAIL:-noreply@workflow.local}
    SMTP_FROM_NAME: ${SMTP_FROM_NAME:-Workflow Platform}
    SMTP_USE_TLS: ${SMTP_USE_TLS:-false}
  depends_on:
    - db
    - redis
    - auth-service
    - job-bl-service
    - customer-bl-service
    - admin-bl-service
  networks:
    - app-network
  restart: unless-stopped

mailhog:
  image: mailhog/mailhog:latest
  ports:
    - "8025:8025"
    - "1025:1025"
  networks:
    - app-network
  profiles:
    - dev
```

### NGINX Routing Addition

```nginx
# Notification service
location /api/v1/notifications/ {
    limit_req zone=api_general burst=10 nodelay;
    proxy_pass http://notification-service:8011;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```
