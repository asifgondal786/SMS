# Architecture

## Pattern
Start with a modular monolith. Extract services only when scaling or team boundaries justify it.

## Components
- React/Vite PWA frontend
- Tenant-scoped chatboard with active/removed membership lifecycle, creator-only member additions, creator/admin removals, immediate access revocation for removed members and audited membership changes
- Optional realtime chat transport: an in-process WebSocket hub with per-write/per-delivery membership re-checks, REST broadcast and a 5-second REST polling fallback when `VITE_WS_URL` is not configured (Vercel serverless cannot host long-lived sockets)
- Optional multi-instance chat backplane: with `REDIS_URL` every instance subscribes to a per-conversation Redis pub/sub channel, publish success suppresses duplicate local delivery, publish failure falls back to in-process delivery, and member removal broadcasts a control-only `membership_sync` event so each instance closes its own unauthorized sockets
- FastAPI REST backend
- PostgreSQL primary datastore
- Redis for the optional chat pub/sub backplane and future caching, queues and fanout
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
- Role-aware dashboards: one tenant-scoped read endpoint computes role-specific cards and compact panels from live tenant rows (school operations, finance, teacher classes/workload, verified linked children, own student records, front desk) and the frontend filters navigation by role and links each card/panel to its module; no synthetic metrics
- SaaS plans and billing: a global plan catalogue, one current per-tenant subscription, opt-in student/staff limit enforcement with a free-plan fallback, manual invoices with an append-only billing event log, provider-independent checkout, and a platform-administrator control plane for cross-tenant tenant/plan/invoice management

## Dashboards
`GET /api/v1/dashboard` is a read-only, authenticated endpoint that resolves the caller's role and tenant from the existing context dependency and returns `role`, `generated_at`, `cards` and `panels`. Each role has its own card set; for example administrators receive school-wide totals, accountants receive finance totals, teachers are restricted to assigned classes, parents to verified linked children and students to their own records. Panels reuse the same scoping helpers as the module APIs (attendance, invoices, complaints, meetings, announcements, homework, exams), so a dashboard never discloses rows the caller could not already read. The frontend keeps a single admin navigation catalogue with a per-role allow-list, hides pages the role cannot use, picks a role-specific quick action, and fetches the dashboard only while the Overview view is active, showing loading, error/retry and signed-out preview states. Dashboards are read-only and add no new tables or migrations; freshness follows each request (the UI refetches on view entry and on retry).

## Assistant actions
Permission-controlled chat-to-action is a proposal store, not an automation engine. `POST /api/v1/assistant/proposals` turns either structured fields (`action_type` + `parameters`) or a natural-language instruction into a validated `AssistantActionProposal` row with `status=pending_approval`; the request thread performs no side effects. A separate `approve` call by an eligible reviewer (matching the action's `approve_roles`) runs the action inside one transaction and records its `result`, while `reject` requires a reason and blocks later approval. The first catalogue is deliberately narrow: `announcement_draft` creates a school-wide announcement as `draft` (never auto-published), `complaint_assignment` assigns a complaint with history and an assignee notification, and `meeting_slot` creates an available slot behind the `meetings.manage_slots` permission. The AI adapter is provider-independent and defaults to `disabled`, returning `503` instead of inventing an action; `mock` is deterministic for tests/local QA and OpenAI-compatible endpoints are opt-in. Instructions are treated as untrusted input and prompt-injection phrases are recorded as `safety_flags` on the proposal. Approvals, rejections, execution and failures are audited, and every proposal is tenant-scoped.

## SaaS plans and billing
Billing is split into a tenant view and a platform control plane. The global `subscription_plans` catalogue is not tenant-scoped; migration `022` seeds `free`, `starter` and `growth`, and the API seeds missing plans lazily. `tenant_subscriptions` keeps at most one current row per tenant (`trial`/`active`/`past_due`/`cancelled`); a tenant with no row, or a cancelled one, resolves to the `free` plan, so existing installations keep working without backfill. Tenant routes (`/api/v1/billing/*`) are limited to `school_admin`, `principal` and `accountant` and expose the effective plan, usage, remaining limits, provider status and the tenant's own invoices. `POST /api/v1/billing/checkout` requires `school_admin`, returns `503` when no provider is configured (the default) and never fakes a payment; the deterministic `mock` provider only records a checkout event and reports that the subscription was not changed.

Platform routes (`/api/v1/platform/*`) use the authenticated user without requiring a tenant membership and authorize against the comma-separated `PLATFORM_ADMIN_EMAILS` environment list, so no tenant-scoped role can grant itself control-plane access. They manage the plan catalogue, list tenants with plan/usage/limits, set or cancel a tenant subscription, and create, mark paid or void manual invoices. Every subscription and invoice change appends a `billing_events` row. Student/staff limits are compared against active students and active staff memberships and enforced on student creation, staff user creation, bulk user import and CSV import only while `BILLING_ENFORCEMENT` is enabled; a `402` explains the limit and remaining counts are computed from live rows. Automated renewals, proration, tax, dunning and real provider webhooks are explicitly out of scope for this slice.

## Self-hosted operations
`backend/app/core/version.py` resolves the installed version from the root `VERSION` file (copied into the production image) with `APP_VERSION` as an override, and `APP_COMMIT` records the deployed commit. `backend/app/modules/selfhost.py` holds semver comparison, manifest validation/fetching, system metadata, the doctor checks and the update evaluation shared by the API, the CLI and the operator scripts. `GET /api/v1/system/version` is available to any authenticated user; `/system/doctor` and `/system/updates` require a platform administrator or an active `school_admin`. The update channel is deliberately read-only: the server fetches a JSON manifest from `UPDATE_MANIFEST_URL` (optional bearer token), compares versions and reports notes, migrations and checksum, but never downloads or executes code. Applying an update remains `scripts/selfhost/update.py --yes`, which backs up PostgreSQL, rebuilds the stack and runs `python -m app.cli.selfhost upgrade` (Alembic head). This slice adds no tables or migrations; production `VERSION` is the single source of truth and `docker-compose.selfhost.yml` provides the production stack (nginx frontend proxy, API, PostgreSQL, Redis) behind an operator-managed TLS proxy.

## Tenancy
Shared database/schema with tenant_id on tenant-owned rows. All queries must scope to tenant. Production should add PostgreSQL Row-Level Security, composite tenant-aware foreign keys and automated isolation tests.

## Identity
A global user can have memberships in multiple tenants. This MVP selects the first active membership after login; production must support explicit tenant selection and tenant switching.

## Realtime
Chat supports authenticated WebSockets with membership revalidation before every write and delivery, plus a 5-second REST polling fallback when `VITE_WS_URL` is unset. For more than one API instance set `REDIS_URL`: every instance subscribes to `unified-school:chat:<conversation_id>` and publishes message frames there, so a socket on any instance receives the event once. A failed publish falls back to local delivery, and conversation membership changes publish a control-only `membership_sync` frame so each instance re-checks its own sockets and closes removed members. Delivery acknowledgements and replay of missed frames remain outstanding; clients recover through polling and conversation history.

## Deployment
Docker Compose for development and small installations. Production needs HTTPS reverse proxy, secrets manager, managed/replicated database, backups, monitoring and tested recovery.
