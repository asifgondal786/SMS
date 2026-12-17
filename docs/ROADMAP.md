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
  - [x] Tenant IP allow-list (migration `023`; production migration pending)
  - [x] OIDC single sign-on (migration `024`; production migration pending; SAML not implemented)
  - [x] SCIM 2.0 provisioning (migration `025`; production migration pending)
  - [ ] Automated retention/deletion policies and SIEM export

## Before public launch

- [ ] Full Urdu translation of remaining module bodies
- [ ] Real AI, payment, notification and malware-scanning provider configuration
- [ ] MFA, backup/restore drills and an external security review
- [ ] Browser E2E/accessibility automation and dependency/container scanning
