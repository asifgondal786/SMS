# Roadmap

Status: `[x]` done, `[~]` partially done, `[ ]` pending. Completion details and
validation records live in `docs/IMPLEMENTATION_STATUS.md`; operating
instructions and the full pending list live in `docs/HANDOVER.md`.

## P0 — foundation

- [x] Multi-tenant foundation, identity, roles
- [x] Student and class management
- [x] Chatboard and messaging
- [x] Core responsive PWA

## P1 — school operations

- [x] Campuses, academic sessions, sections and enrollments
- [x] Guardian links and parent portal
- [x] Teacher workspace
- [x] Attendance, homework and exams
- [x] Announcements and notification delivery (email; SMS/WhatsApp/push providers pending)
- [x] Finance and fee ledger

## P2 — SaaS, operations and enterprise

- [x] AI assistant and approved chat-to-action workflows (mock provider; real
  credentials and exam-result enrichment pending)
- [x] SaaS plans and billing (manual invoices and platform control plane;
  payment gateway pending)
- [x] Self-hosted installer and update channel (manifest signing, staged
  rollout and rollback automation pending)
- [~] Advanced analytics, observability and enterprise controls
  - [x] Analytics aggregates and per-process metrics
  - [x] Installable PWA shell (offline app shell; Web Push/background sync
    pending)
  - [x] Tenant IP allow-list (migration `023`; production at `026`; operator
    `disable-ip-allowlist` recovery CLI implemented)
  - [x] OIDC single sign-on (migration `024`; production at `026`; SAML not
    implemented)
  - [x] SCIM 2.0 provisioning (migration `025`; production at `026`)
  - [x] Multi-factor authentication (TOTP, recovery codes, policy, admin reset,
    SSO MFA trust; migration `026`)
  - [x] Scheduled encrypted production backups and restore drills (GitHub
    Actions + `age`; restore into throwaway `postgres:17` verified 2026-12-19;
    workflow artifacts retained 30 days)
  - [ ] Automated retention/deletion policies and SIEM export

## Before public launch

- [ ] Full Urdu translation of remaining module bodies
- [ ] Real AI, payment, notification and malware-scanning provider configuration
- [ ] External security review
- [ ] Browser E2E/accessibility automation and dependency/container scanning
