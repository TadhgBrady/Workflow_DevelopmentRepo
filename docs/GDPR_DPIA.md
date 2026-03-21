# Data Protection Impact Assessment (DPIA)

> **GDPR Article 35** — Where processing is likely to result in a high risk to the rights and freedoms of natural persons, the controller shall carry out a DPIA.

## 1. Assessment Overview

| Field | Value |
|-------|-------|
| **System** | Workflow Platform — CRM Calendar Application |
| **Assessment Date** | 21 March 2026 |
| **Assessor** | Development Team |
| **Review Date** | 21 September 2026 (6-month cycle) |

## 2. Description of Processing

The Workflow Platform is a multi-tenant CRM calendar application for field-service businesses located in Ireland. It processes personal data of:

- **Employee users** — authentication, scheduling, and role management
- **Customers** — contact details, job scheduling, notification delivery

### Data Flow Summary

```
User (browser) → NGINX (TLS) → Frontend Service → BL Services → DB Access Services → PostgreSQL (RDS)
                                                  → Notification Service → Twilio / SMTP
                                                  → Maps Service → Google Maps API
```

## 3. Necessity & Proportionality Assessment

| Principle | Assessment |
|-----------|------------|
| **Purpose limitation** | Data collected strictly for CRM operations, authentication, and customer communication |
| **Data minimisation** | Only fields required for service delivery are collected; optional fields clearly marked |
| **Storage limitation** | Notification logs: 90 days. Audit logs: 2 years. Users/customers: until anonymised |
| **Accuracy** | Users can update their own profile; owners can update customer records |
| **Lawfulness** | Processing bases: consent (notifications), contract (CRM), legitimate interest (security) |

## 4. Risk Assessment

### 4.1 Identified Risks

| # | Risk | Likelihood | Severity | Overall | Mitigation |
|---|------|-----------|----------|---------|------------|
| R1 | Unauthorised access to customer data | Low | High | Medium | RBAC, multi-tenant isolation, JWT auth, audit logging |
| R2 | Data breach via SQL injection | Very Low | Critical | Low | Parameterised queries (SQLAlchemy ORM), input validation (Pydantic) |
| R3 | Password compromise | Low | High | Medium | Bcrypt hashing, 8-char minimum, no plaintext storage |
| R4 | Cross-tenant data leakage | Very Low | Critical | Low | `owner_id` enforcement at BL layer, `verify_tenant_access()` on every request |
| R5 | Notification data leakage (Twilio/SMTP) | Low | Medium | Low | TLS in transit, Fernet-encrypted credentials, opt-in consent |
| R6 | Excessive data retention | Medium | Medium | Medium | Automated retention cleanup (notification logs 90d, audit logs 730d) |
| R7 | Failure to honour erasure requests | Low | High | Medium | Self-service anonymisation (profile page), admin anonymisation (customer page) |
| R8 | Session hijacking | Low | High | Medium | HttpOnly+Secure+SameSite cookies, 30-min access token expiry |
| R9 | Insider threat (admin misuse) | Low | Medium | Low | Audit trail, impersonation tracking, role-gated operations |

### 4.2 Residual Risk After Mitigation

All identified risks are reduced to **Low** or **Very Low** after implementing the mitigations described above and throughout this GDPR compliance update.

## 5. Data Subject Rights Implementation

| Right | Implementation | Status |
|-------|---------------|--------|
| **Right of access (Art. 15)** | "Download My Data" on profile page → JSON export | Implemented |
| **Right to rectification (Art. 16)** | Profile page (users); Edit modal (customers) | Existing |
| **Right to erasure (Art. 17)** | "Delete Account" on profile (72h grace); "Anonymize" on customer page (immediate) | Implemented |
| **Right to portability (Art. 20)** | JSON export via `/api/users/me/export` and `/api/customers/{id}/export` | Implemented |
| **Right to object** | Contact organisation admin | Documented |
| **Right to withdraw consent** | Toggle notification preferences per customer | Existing |

## 6. Sub-Processor Assessment

| Processor | Data Shared | DPA Required | Transfer Mechanism |
|-----------|------------|-------------|-------------------|
| **AWS (RDS, ElastiCache)** | All stored data | Yes — AWS DPA | EU region (Ireland) — no transfer |
| **Twilio** | Customer phone number, message content | Yes — Twilio DPA | EU processing; SCCs for US |
| **Google Maps** | Customer address, Eircode | Yes — Google DPA | EU processing; SCCs for US |
| **SMTP Provider** | Customer email, message content | Yes — Provider DPA | Depends on provider |

## 7. Consultation

As this is a final-year college project deployment, formal consultation with a DPO or supervisory authority was not conducted. In a production deployment, the data controller should:

1. Appoint a DPO if required (Art. 37)
2. Consult the Irish DPC if residual risk remains high after mitigation (Art. 36)
3. Conduct annual DPIA reviews

## 8. Sign-off

| Role | Name | Date |
|------|------|------|
| Development Lead | *(Project Author)* | 21 March 2026 |
| Data Controller | *(Organisation deploying this instance)* | *(To be completed)* |

---

*Next review: September 2026*
