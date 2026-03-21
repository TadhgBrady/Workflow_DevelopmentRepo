# Data Breach Incident Response Plan

> **GDPR Article 33** — The controller shall notify the supervisory authority within **72 hours** of becoming aware of a personal data breach.

## 1. Purpose

This plan establishes the procedures for detecting, responding to, and reporting personal data breaches in accordance with GDPR Articles 33 and 34 for the Workflow Platform.

## 2. Definitions

- **Personal data breach**: A breach of security leading to the accidental or unlawful destruction, loss, alteration, unauthorised disclosure of, or access to, personal data.
- **Controller**: The organisation deploying and operating a Workflow Platform instance.
- **Processor**: Third-party services (AWS, Twilio, Google Maps) processing data on behalf of the controller.

## 3. Incident Severity Levels

| Level | Description | Examples | Time to Respond |
|-------|-------------|----------|----------------|
| **Critical** | Confirmed breach of personal data affecting multiple data subjects | Database exfiltration, leaked credentials | Immediate |
| **High** | Confirmed unauthorised access to personal data | Single-account compromise, admin escalation | Within 1 hour |
| **Medium** | Suspected breach or access anomaly | Unusual login patterns, failed auth spikes | Within 4 hours |
| **Low** | Security event with no confirmed data exposure | Port scan, blocked injection attempt | Within 24 hours |

## 4. Incident Response Team

| Role | Responsibility |
|------|---------------|
| **Incident Lead** | Coordinates response, makes decisions, manages timeline |
| **Technical Lead** | Investigates root cause, implements containment and remediation |
| **Data Protection Contact** | Assesses GDPR obligations, prepares DPC notification |
| **Communications Lead** | Manages notifications to affected data subjects |

## 5. Response Phases

### Phase 1 — Detection & Identification

**Monitoring signals:**

- Audit log anomalies (unusual admin operations, mass data exports)
- Auth service alerts (brute-force attempts, token abuse)
- Infrastructure alerts (AWS CloudWatch, RDS logs)
- User reports (unexpected password changes, unrecognised activity)

**Actions:**

1. Log the incident in a dedicated incident register (date, time, who detected, initial description)
2. Classify severity per the table above
3. Notify the Incident Lead immediately for Critical/High incidents

### Phase 2 — Containment

| Action | When |
|--------|------|
| Revoke compromised tokens (Redis blacklist + DB) | Immediately |
| Disable compromised user accounts | Immediately |
| Rotate affected secrets (JWT secret, DB passwords, API keys) | Within 1 hour |
| Block source IPs if applicable | Within 1 hour |
| Isolate affected services if needed | As assessed |

### Phase 3 — Assessment

Determine:

1. **What data was affected?** (user PII, customer data, credentials, notification content)
2. **How many data subjects are affected?**
3. **What is the likely impact?** (identity theft risk, financial loss, reputational damage)
4. **Is the breach ongoing or contained?**
5. **Were any data protection measures in place?** (encryption, hashing, anonymisation)

### Phase 4 — Notification

#### 4a. Supervisory Authority (DPC) — GDPR Article 33

**Deadline: 72 hours from awareness of the breach.**

The Irish Data Protection Commission must be notified unless the breach is unlikely to result in a risk to the rights and freedoms of natural persons.

**DPC Breach Notification Form — Key Fields:**

| Field | Guidance |
|-------|----------|
| Date/time of breach | When it occurred or was discovered |
| Nature of breach | Confidentiality / Integrity / Availability |
| Categories of data subjects | Users (employees), Customers |
| Approx. number of data subjects | Count from affected owner_id scopes |
| Categories of personal data | Names, emails, phone numbers, addresses, job records |
| Description of consequences | Assessed impact on data subjects |
| Measures taken/proposed | Containment actions + remediation plan |

**DPC Contact:**
- Online: [https://forms.dataprotection.ie/](https://forms.dataprotection.ie/)
- Phone: +353 (0)761 104 800
- Email: info@dataprotection.ie

#### 4b. Data Subjects — GDPR Article 34

Notify affected data subjects **without undue delay** if the breach is likely to result in a **high risk** to their rights and freedoms.

Notification must include:
- Plain-language description of the breach
- Name and contact details of the data protection contact
- Likely consequences
- Measures taken to address and mitigate the breach

**Communication channels:** Email (primary), in-app banner (if access is still available).

### Phase 5 — Remediation

1. Implement permanent fix for the vulnerability
2. Update security controls as needed
3. Review and update this incident response plan
4. Conduct a post-incident review within 5 business days

### Phase 6 — Documentation

GDPR Article 33(5) requires documentation of **all** breaches, whether or not notified to the DPC.

Record:
- Facts of the breach
- Effects
- Remedial actions taken
- Decision rationale for notifying or not notifying the DPC

Store in a secure, access-controlled incident register.

## 6. Application-Specific Indicators

The following platform features support incident detection:

| Feature | Location | Relevance |
|---------|----------|-----------|
| Audit log | `audit_log` table | Tracks all CRUD operations with actor, action, entity, timestamp |
| Auth events | `login_history` table / auth-service logs | Failed logins, token refresh patterns |
| Impersonation tracking | JWT `impersonator_id` claim | Admin actions on behalf of other users |
| Data export tracking | BL-service audit logs | Mass export requests as a potential exfiltration signal |
| Notification logs | `notification_log` table | Delivery status, recipient_hash for correlation without storing PII |

## 7. Annual Review

This plan must be reviewed at least annually and after every incident. Review should include:

- Updating contact details
- Testing the response process (tabletop exercise)
- Verifying monitoring and detection capabilities
- Updating DPC notification procedures if guidance changes

---

*Last reviewed: 21 March 2026 — Next review: March 2027*
