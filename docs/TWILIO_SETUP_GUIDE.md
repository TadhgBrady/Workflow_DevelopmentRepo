# Twilio WhatsApp Setup Guide

> Step-by-step instructions for configuring Twilio WhatsApp messaging
> for the CRM Calendar notification system.

---

## Prerequisites

- A Twilio account ([sign up free](https://www.twilio.com/try-twilio))
- A phone number with WhatsApp installed (for testing)
- The CRM Calendar platform running (locally or deployed)

---

## Part 1: Sandbox Setup (Development / Testing)

The Twilio Sandbox lets you send WhatsApp messages **immediately** with no
Meta Business verification. Use this for development and demos.

### Step 1 — Activate the WhatsApp Sandbox

1. Log in to [Twilio Console](https://console.twilio.com)
2. Navigate to **Messaging → Try it out → Send a WhatsApp message**
3. You'll see a sandbox number (e.g. `+1 415 523 8886`) and a join code
   (e.g. `join <two-words>`)
4. On your phone, open WhatsApp and send the join message to the sandbox number
5. You should receive a confirmation reply — the sandbox is now active

### Step 2 — Note Your Credentials

From the [Twilio Console Dashboard](https://console.twilio.com):

| Credential | Where to find it | Example |
|-----------|------------------|---------|
| **Account SID** | Dashboard main page | `AC1234567890abcdef1234567890abcdef` |
| **Auth Token** | Dashboard main page (click "Show") | `abcdef1234567890abcdef1234567890` |
| **Sandbox Number** | Messaging → Try it out → WhatsApp | `+14155238886` |

### Step 3 — Create Content Templates

Content Templates are pre-approved WhatsApp message formats. In Sandbox
mode they aren't strictly required (freeform is allowed), but creating
them now means your code is production-ready from day one.

1. Go to **Twilio Console → Messaging → Content Template Builder**
2. Click **Create new template**
3. Create these four templates:

#### Template 1: 24-Hour Reminder

| Field | Value |
|-------|-------|
| **Name** | `appointment_reminder_24h` |
| **Category** | UTILITY |
| **Language** | English |
| **Body** | `Hi {{1}}, this is a reminder from {{5}} that your {{2}} appointment is scheduled for {{3}} at {{4}}. To opt out of these messages, please let us know.` |

#### Template 2: 1-Hour Reminder

| Field | Value |
|-------|-------|
| **Name** | `appointment_reminder_1h` |
| **Category** | UTILITY |
| **Language** | English |
| **Body** | `Hi {{1}}, just a reminder that your {{2}} with {{5}} starts in about 1 hour at {{3}}. See you soon! To opt out, please let us know.` |

#### Template 3: Technician On The Way

| Field | Value |
|-------|-------|
| **Name** | `technician_on_the_way` |
| **Category** | UTILITY |
| **Language** | English |
| **Body** | `Hi {{1}}, {{2}} from {{3}} is on their way to you. Estimated arrival: {{4}}.` |

#### Template 4: Job Completed

| Field | Value |
|-------|-------|
| **Name** | `job_completed` |
| **Category** | UTILITY |
| **Language** | English |
| **Body** | `Hi {{1}}, your {{2}} with {{3}} has been completed. Thank you for choosing us!` |

4. After creating each template, copy the **Content SID** (starts with `HX...`)

> **Variable mapping:**
> - `{{1}}` = customer first name
> - `{{2}}` = job title
> - `{{3}}` = date or company name (context-dependent)
> - `{{4}}` = time or ETA
> - `{{5}}` = company name

### Step 4 — Enter Credentials in the Admin Panel

1. Log in to the CRM Calendar as a **superadmin**
2. Go to **Admin → Platform Settings**
3. Enable **Tier 2 WhatsApp** toggle
4. Fill in:
   - **Twilio Account SID**: paste from Step 2
   - **Twilio Auth Token**: paste from Step 2 (stored encrypted)
   - **WhatsApp Phone Number**: the sandbox number from Step 2
   - **Content Template SIDs**: paste each `HX...` SID from Step 3
5. Click **Save**

### Step 5 — Send a Test Message

1. Go to **Notifications → Send Test**
2. Enter a phone number that has joined the sandbox
3. Select "WhatsApp" channel
4. Click **Send Test**
5. Check your phone — you should receive the test message

---

## Part 2: Production Setup

When you're ready to go live with real customers.

### Step 1 — Get a WhatsApp-Enabled Number

1. Go to **Twilio Console → Phone Numbers → Buy a Number**
2. Purchase a number in your desired country
3. In the number's settings, enable **WhatsApp**
4. Twilio will start the Meta Business verification process

### Step 2 — Complete Business Verification

Twilio handles this for you, but you may need to provide:

- Business name and address
- Business website URL
- Facebook Business Manager ID (optional but speeds up approval)

This typically takes 1-3 business days.

### Step 3 — Submit Templates for Approval

Your Content Templates created in Part 1 will be submitted to Meta
for approval automatically by Twilio. Production templates **must** be
approved before they can be used.

- **UTILITY** category templates are usually approved within minutes to hours
- Ensure each template includes opt-out language (already included above)

### Step 4 — Update Platform Settings

Update the admin panel with:
- Your new production WhatsApp number (replacing the sandbox number)
- The same Content Template SIDs (they carry over)

### Step 5 — Configure StatusCallback Webhook

Set the webhook URL for delivery receipts:

```
https://your-production-domain.com/api/v1/notifications/webhooks/twilio
```

This can be set:
- **Per-message** (already handled automatically in the adapter code)
- **Per-number** in Twilio Console → Phone Numbers → your number → Messaging Configuration

---

## Sandbox vs Production Comparison

| Feature | Sandbox (free) | Production |
|---------|:--------------:|:----------:|
| Send to any number | Only pre-registered | Yes |
| Content Templates required | No (freeform OK) | Yes (Meta-approved) |
| Custom phone number | No (shared) | Yes |
| Delivery receipts | Yes | Yes |
| Cost | Free (trial credit) | ~€0.03-0.08/conversation |
| Meta Business verification | Not needed | Handled by Twilio |

---

## Pricing Reference (as of 2026)

| Item | Cost |
|------|------|
| Twilio per-message fee | ~$0.005/msg |
| Meta conversation fee (Utility) | ~$0.02-0.05/conversation |
| Free tier | First 1,000 utility conversations/month free |
| **Typical total per reminder** | **~$0.03-0.08** |

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Number not registered in sandbox" | The recipient must send the join code first |
| "Template not approved" | Wait for Meta approval (usually < 1 hour for UTILITY) |
| Messages stuck as "sent" but not "delivered" | Check webhook URL is reachable from the internet |
| Auth Token error | Regenerate token in Twilio Console → Dashboard |
| Rate limited | Check [Twilio rate limits](https://www.twilio.com/docs/messaging/guides/rate-limits) |

---

## Environment Variables Reference

| Variable | Purpose | Required? |
|----------|---------|-----------|
| `NOTIFICATION_ENCRYPTION_KEY` | Fernet key for encrypting Twilio Auth Token at rest | Yes |
| `REDIS_URL` | Redis connection for scheduler lock | Yes |
| `SMTP_HOST` | SMTP server hostname | For email |
| `SMTP_PORT` | SMTP server port (587 for TLS, 1025 for Mailhog) | For email |
| `SMTP_USERNAME` | SMTP login username | For email |
| `SMTP_PASSWORD` | SMTP login password | For email |
| `SMTP_FROM_EMAIL` | Sender email address | For email |
| `SMTP_FROM_NAME` | Sender display name | For email |
| `SMTP_USE_TLS` | Enable STARTTLS | For email |

Generate a Fernet key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
