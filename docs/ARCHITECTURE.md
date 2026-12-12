# Architecture

## Pattern
Start with a modular monolith. Extract services only when scaling or team boundaries justify it.

## Components
- React/Vite PWA frontend
- Tenant-scoped chatboard with active/removed membership lifecycle, creator-only member additions, creator/admin removals, immediate access revocation for removed members and audited membership changes
- Optional realtime chat transport: an in-process WebSocket hub with per-write/per-delivery membership re-checks, REST broadcast and a 5-second REST polling fallback when `VITE_WS_URL` is not configured (Vercel serverless cannot host long-lived sockets)
- FastAPI REST backend
- PostgreSQL primary datastore
- Redis for future caching, queues and fanout
- Object storage adapter planned for attachments
- Provider-independent AI adapter (`disabled`/`mock`/OpenAI-compatible) with a human review workflow
- Tenant-scoped academic operations (subjects, homework/submissions, exams/results) with publication-gated parent visibility
- Tenant-scoped finance and fee ledger (fee structures, invoices, payments, finance summary) with role-restricted staff access and parent/student invoice scoping
- Tenant-scoped academic structure (campuses, academic sessions, campus/session-bound classes, per-session enrollments) with single-active-session and withdrawal rules
- Tenant-scoped guardian link verification (pending/verified/rejected/revoked) that gates the parent portal across attendance, finance, homework, exams and enrollments
- Tenant-scoped teacher assignments (teacher/class/optional subject) with admin-only management, archived-row reactivation and per-teacher workspace rosters/workload
- Tenant-scoped complaint lifecycle (assigned officers, internal notes versus parent replies, submitter reopening) and moderated suggestions with roadmap statuses, anonymous display and database-enforced one-vote-per-user
- Private complaint attachments with content/extension/size validation, database storage, SHA-256 metadata, optional malware scanning (`disabled`/`mock`/`clamav`), access checks on every download and short-lived HMAC-signed URLs
- Email verification and password reset hooks with single-use hashed codes, provider-backed email delivery, generic anti-enumeration responses, development-only code exposure and token-version session revocation after a reset
- Admin-managed school user lifecycle (role/membership status, suspension and archiving, audited changes) with bulk CSV account import
- Admin-only tenant-scoped audit log search with action/resource/actor/date/text filters, metadata redaction, paginated results and redacted CSV export
- Admin delegation center with permission catalogue, school-scoped grants, mandatory reasons, expiry/revocation enforcement and grantee visibility of their own delegated permissions
- Tenant school settings (timezone, default language, future-attendance policy, complaint SLA and rejection policy) with delegated `school.settings.update`, audited changes and rule enforcement in attendance and complaints
- Admin role management with a tenant permission matrix, custom roles, user-role assignments, system-role protection and audited changes; effective permissions union the legacy role, assigned roles and active delegations
- Parent feedback surveys with draft/open/closed lifecycle, configurable anonymity, one response per parent, keyed anonymous deduplication, manager-only aggregate results and audited survey changes
- Provider-independent notification delivery (`disabled`/`mock`/SMTP/webhook) with an in-app notification center and queued retries

## Tenancy
Shared database/schema with tenant_id on tenant-owned rows. All queries must scope to tenant. Production should add PostgreSQL Row-Level Security, composite tenant-aware foreign keys and automated isolation tests.

## Identity
A global user can have memberships in multiple tenants. This MVP selects the first active membership after login; production must support explicit tenant selection and tenant switching.

## Realtime
MVP messages use REST polling/manual refresh. Production chat should add authenticated WebSockets, membership revalidation, message delivery acknowledgements and Redis pub/sub.

## Deployment
Docker Compose for development and small installations. Production needs HTTPS reverse proxy, secrets manager, managed/replicated database, backups, monitoring and tested recovery.
