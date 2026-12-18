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
- Installable PWA shell: a web app manifest with 192/512/maskable icons, production-only service-worker registration and an app-shell cache that precaches the shell HTML plus its hashed assets, never caches API traffic, and serves the shell when the network is unavailable

## Dashboards
`GET /api/v1/dashboard` is a read-only, authenticated endpoint that resolves the caller's role and tenant from the existing context dependency and returns `role`, `generated_at`, `cards` and `panels`. Each role has its own card set; for example administrators receive school-wide totals, accountants receive finance totals, teachers are restricted to assigned classes, parents to verified linked children and students to their own records. Panels reuse the same scoping helpers as the module APIs (attendance, invoices, complaints, meetings, announcements, homework, exams), so a dashboard never discloses rows the caller could not already read. The frontend keeps a single admin navigation catalogue with a per-role allow-list, hides pages the role cannot use, picks a role-specific quick action, and fetches the dashboard only while the Overview view is active, showing loading, error/retry and signed-out preview states. Dashboards are read-only and add no new tables or migrations; freshness follows each request (the UI refetches on view entry and on retry).

## Assistant actions
Permission-controlled chat-to-action is a proposal store, not an automation engine. `POST /api/v1/assistant/proposals` turns either structured fields (`action_type` + `parameters`) or a natural-language instruction into a validated `AssistantActionProposal` row with `status=pending_approval`; the request thread performs no side effects. A separate `approve` call by an eligible reviewer (matching the action's `approve_roles`) runs the action inside one transaction and records its `result`, while `reject` requires a reason and blocks later approval. The first catalogue is deliberately narrow: `announcement_draft` creates a school-wide announcement as `draft` (never auto-published), `complaint_assignment` assigns a complaint with history and an assignee notification, and `meeting_slot` creates an available slot behind the `meetings.manage_slots` permission. The AI adapter is provider-independent and defaults to `disabled`, returning `503` instead of inventing an action; `mock` is deterministic for tests/local QA and OpenAI-compatible endpoints are opt-in. Instructions are treated as untrusted input and prompt-injection phrases are recorded as `safety_flags` on the proposal. Approvals, rejections, execution and failures are audited, and every proposal is tenant-scoped.

## SaaS plans and billing
Billing is split into a tenant view and a platform control plane. The global `subscription_plans` catalogue is not tenant-scoped; migration `022` seeds `free`, `starter` and `growth`, and the API seeds missing plans lazily. `tenant_subscriptions` keeps at most one current row per tenant (`trial`/`active`/`past_due`/`cancelled`); a tenant with no row, or a cancelled one, resolves to the `free` plan, so existing installations keep working without backfill. Tenant routes (`/api/v1/billing/*`) are limited to `school_admin`, `principal` and `accountant` and expose the effective plan, usage, remaining limits, provider status and the tenant's own invoices. `POST /api/v1/billing/checkout` requires `school_admin`, returns `503` when no provider is configured (the default) and never fakes a payment; the deterministic `mock` provider only records a checkout event and reports that the subscription was not changed.

Platform routes (`/api/v1/platform/*`) use the authenticated user without requiring a tenant membership and authorize against the comma-separated `PLATFORM_ADMIN_EMAILS` environment list, so no tenant-scoped role can grant itself control-plane access. They manage the plan catalogue, list tenants with plan/usage/limits, set or cancel a tenant subscription, and create, mark paid or void manual invoices. Every subscription and invoice change appends a `billing_events` row. Student/staff limits are compared against active students and active staff memberships and enforced on student creation, staff user creation, bulk user import and CSV import only while `BILLING_ENFORCEMENT` is enabled; a `402` explains the limit and remaining counts are computed from live rows. Automated renewals, proration, tax, dunning and real provider webhooks are explicitly out of scope for this slice.

## Self-hosted operations
`backend/app/core/version.py` resolves the installed version from the root `VERSION` file (copied into the production image) with `APP_VERSION` as an override, and `APP_COMMIT` records the deployed commit. `backend/app/modules/selfhost.py` holds semver comparison, manifest validation/fetching, system metadata, the doctor checks and the update evaluation shared by the API, the CLI and the operator scripts. `GET /api/v1/system/version` is available to any authenticated user; `/system/doctor` and `/system/updates` require a platform administrator or an active `school_admin`. The update channel is deliberately read-only: the server fetches a JSON manifest from `UPDATE_MANIFEST_URL` (optional bearer token), compares versions and reports notes, migrations and checksum, but never downloads or executes code. Applying an update remains `scripts/selfhost/update.py --yes`, which backs up PostgreSQL, rebuilds the stack and runs `python -m app.cli.selfhost upgrade` (Alembic head). This slice adds no tables or migrations; production `VERSION` is the single source of truth and `docker-compose.selfhost.yml` provides the production stack (nginx frontend proxy, API, PostgreSQL, Redis) behind an operator-managed TLS proxy.

## Analytics

`GET /api/v1/analytics/overview?days=N` is a read-only tenant endpoint for `school_admin`, `principal` and `accountant`; teacher, parent and student receive `403`. `backend/app/modules/analytics.py` computes every figure from stored rows in the selected inclusive window (interpreted in the school timezone from `tenant_settings`). Snapshots are knowingly mixed with flows and labelled as such: active students, active enrollments, open complaints and outstanding fee balances are current values; new students, invoices created, payments received, complaints created/resolved, attendance, homework, submissions, grading and messages count events inside the window. Attendance is grouped by `attendance_date` and returned as totals plus a filled daily series and `(present + late) / recorded` rate. Fees are grouped by currency and never summed across currencies; `outstanding` is `max(invoice amount - recorded payments, 0)` for non-void invoices. Complaints use the tenant's `complaint_sla_hours` for overdue and treat `status='resolved'` with an in-window `updated_at` as resolved, because the schema has no dedicated `resolved_at`. The frontend Analytics screen shows only these API values, with a 7/30/90-day range selector, an attendance bar chart and per-currency finance cards; it adds no hard-coded demo metrics. No new tables or migrations are required.

## Observability

`backend/app/core/observability.py` keeps a bounded, lock-protected in-process registry and installs `MetricsMiddleware` last in `create_app`, so every request except the scrape endpoint is timed. Route labels come from the matched FastAPI route template (`GET /api/v1/students/{student_id}`), with a `MAX_ROUTES` guard and an `unmatched` bucket for unknown paths, so raw IDs, query strings, headers and bodies never enter the snapshot. `GET /api/v1/system/metrics` requires a platform administrator or active `school_admin` and reports service name, start time, uptime, request totals, in-flight requests, server-error count, p50/p95/p99 latency over the most recent 2,048 requests, and per-route counts/status classes/average latency. The registry is deliberately not a Prometheus replacement: counters reset with the process, the sample is bounded and multi-instance deployments must aggregate per-instance snapshots (for example by scraping each instance behind the load balancer). Enterprise identity/retention controls are delivered incrementally: tenant IP allow-listing, tenant OIDC single sign-on and SCIM 2.0 provisioning are implemented (see the enterprise access control and SCIM provisioning sections), while automated retention/SIEM export is still outstanding; existing RBAC, delegated permissions, audit records, rate limits and security headers remain the enforced controls.

## Installable PWA

The frontend ships an installable app shell. `frontend/public/manifest.webmanifest` declares the product name, `start_url`, standalone display, theme/background colours and 192/512 plus maskable icons generated offline (no runtime icon dependency), and `frontend/index.html` links the manifest, the 192px icon and the apple-touch icon. `frontend/src/main.jsx` registers `frontend/public/sw.js` only when `import.meta.env.PROD`, so Vite development keeps its normal HMR behaviour, and a failed registration is swallowed rather than breaking the page. Registration uses `updateViaCache: 'none'`, triggers `registration.update()` when the tab becomes visible again, and reloads once on `controllerchange` only when a previously controlling worker is replaced; a first install is claimed without a reload.

`sw.js` owns a single versioned cache (`unified-school-shell-v3`). On install it fetches the shell HTML, extracts the hashed `/assets/` script and stylesheet URLs from it and precaches them with the manifest and icons, so even a first visit is offline-capable; entries under `/assets/` from older builds are deleted. Hashed assets are served cache-first (no background revalidation, because their names change on every build), and the manifest/icons are refreshed by the next worker install. Requests to `/api/*`, `/health`, `/sw.js` and cross-origin URLs are never answered from the cache: API responses can contain tenant, student and finance data.

Navigations are network-first with `cache: 'no-store'`, so a deploy is not hidden by an HTTP-cached HTML shell. A successful same-origin response refreshes the cached `/` and is returned unchanged; when the network is unreachable, or when a hosting/edge layer answers with a 5xx, the cached shell is served instead so the UI can render its own offline or error state. A minimal built-in offline page is used only when no shell has ever been cached. Cached responses are rebuilt on read with a reduced header set (`Content-Type`/`Content-Length`) because hosts may answer with `Vary: Origin` and `Content-Encoding`; module scripts are requested in CORS mode with an `Origin` header and would otherwise miss the cache or fail to decode. `/sw.js` is served with `Cache-Control: max-age=0, must-revalidate`, and the manifest as `application/manifest+json` on both Vercel (`vercel.json`) and nginx (`frontend/nginx.conf`). The worker adds no database tables or backend routes.

## Enterprise access control

The first enterprise control is a tenant-scoped IP allow-list. `GET` and `PUT
/api/v1/security/ip-allowlist` require the `school.settings.update` permission
(school administrators and explicit delegates); every other role receives `403`.
Entries are validated with Python's `ipaddress` module, canonicalised (`/32` and
`/128` for single addresses), deduplicated and capped at 100, and stored in
`tenant_settings.ip_allowlist_json` (migration `023`). The rule is disabled by
default, so existing installations and every tenant without a policy keep
working.

Enforcement runs in `current_context` after the token and active membership are
resolved, so it applies to every authenticated tenant HTTP route; the chat
WebSocket handshake performs the same check before accepting a socket. Sign-in
stays reachable from any address because the policy is tenant data. The client
address is the socket peer by default; `TRUST_PROXY_HEADERS=true` makes the first
valid `X-Forwarded-For` address (or `X-Real-IP`) authoritative behind a trusted
proxy or platform edge, and must stay off when clients can reach the app
directly. Enabling the rule requires the caller's own resolved address to be in
the submitted list, which prevents an immediate self-lockout; every change is
audited as `security.ip_allowlist_updated` with the enabled flag, entry count and
caller address. A blocked administrator is recovered by disabling the row in the
database; changing or disabling the rule through the API requires an allowed
address. The columns are ORM-deferred with server defaults and the settings row
insert only writes base columns, so a deployment that has not applied migration
`023` keeps serving normally: enforcement treats the missing schema as "no
policy", the policy endpoint reports `available: false` and updates return `503`.
SSO is implemented as a second enterprise control (see the enterprise identity
section). SCIM 2.0 provisioning is the third enterprise control (see the SCIM
provisioning section); automated retention/SIEM export remains outstanding.

## Enterprise identity (OIDC single sign-on)

`backend/app/core/sso.py` holds the provider-independent OIDC helpers and
`backend/app/api/sso_routes.py` exposes the routes; tables live in
`backend/app/models/sso_models.py` (migration `024`). Administrators manage one
configuration per tenant through `GET`/`PUT /api/v1/security/sso`
(`school.settings.update`): provider label, issuer, client ID, client secret,
scopes, allowed email domains, default role (`student`, `teacher`, `parent`,
`accountant` or `receptionist` — never `school_admin`) and a JIT provisioning
toggle (off by default). The client secret is encrypted with Fernet using a key
derived from `JWT_SECRET` and is only ever returned as `has_client_secret`.

Sign-in is authorization-code + PKCE with a single-use state row and nonce:
`POST /api/v1/auth/sso/{slug}/start` stores a hashed state, nonce and encrypted
code verifier and returns the provider authorization URL;
`GET /api/v1/auth/sso/callback` consumes the state, exchanges the code at the
provider token endpoint, validates the ID token against the provider JWKS
(asymmetric algorithms only, `iss`, `aud`, `exp`, `nonce`, `sub`), requires the
email domain to be in the tenant's allowed list and resolves the user and active
membership. Unknown users or memberships are rejected unless JIT is enabled; an
inactive user or membership is never reactivated. The callback then issues a
short-lived single-use exchange code and redirects to the frontend with
`?sso_code=...` (or `?sso_error=<code>`); the frontend posts the code to
`POST /api/v1/auth/sso/exchange` to receive the normal API JWT. Sign-ins and JIT
provisioning are audited (`auth.sso_login`, `auth.sso_jit_provisioned`). A
`mock://local` issuer is accepted only outside production so the flow can be
exercised locally and in tests without an external provider.

The frontend adds a school-slug SSO entry to the sign-in modal, consumes
`?sso_code`/`?sso_error` on load (single-use, StrictMode-safe) and shows an
admin SSO panel in Settings with Urdu/RTL labels. Before migration `024` is
applied the SSO endpoints report `available: false` and refuse updates/start
with `503`, while all existing routes keep working.

## Enterprise provisioning (SCIM 2.0)

`backend/app/core/scim.py` holds token hashing/generation, schema constants,
filter/pagination parsing and the SCIM error helpers; `backend/app/api/scim_routes.py`
exposes the admin and SCIM routes; `backend/app/models/scim_models.py` holds
`tenant_scim_configs` (migration `025`). Administrators manage one bearer token
per tenant through `GET /api/v1/security/scim`, `POST /api/v1/security/scim/token`
(generate or rotate) and `DELETE /api/v1/security/scim/token` behind
`school.settings.update`. Only the SHA-256 digest and a short non-secret prefix
are stored; the plaintext token is returned once. Rotating replaces the digest
and revoking clears it; both actions are audited
(`security.scim_token_rotated`, `security.scim_token_revoked`).

`/scim/v2` routes authenticate the per-tenant bearer token, enforce the tenant
IP allow-list, return `application/scim+json` (including the standard Error
schema via the `ScimError` handler) and expose `ServiceProviderConfig`, `Users`
and `Groups`. Users map to `users` + `memberships` + `user_roles`: the primary
role comes from `urn:unified-school:scim:schemas:extension:role:1.0` or
`roles[0]`, defaults to `student`, allows only `student`/`teacher`/`parent`/
`accountant`/`receptionist` and never assigns `school_admin`; the optional
guardian extension `urn:unified-school:scim:schemas:extension:guardian:1.0`
creates verified `ParentStudentLink` rows for parent accounts and revokes
removed links without deleting them. Groups map to `roles` and `user_roles`
(system roles cannot be renamed or deleted, `school_admin` is read-only, custom
groups can be renamed and deleted only when empty). Lists support a single
simple filter expression and `startIndex`/`count` pagination. `PATCH`/`PUT`
update names, emails, roles, active state and guardian links; `DELETE` users
deactivates the membership and never hard-deletes the user or history. All
provisioning writes are audited with the token prefix. Before migration `025`
the config endpoint reports `available: false`, admin writes and SCIM calls
return `503` naming migration `025`, and existing routes keep working. The
frontend Settings screen adds the SCIM panel (base URL, status, prefix,
generate/rotate/revoke, one-time token display) with Urdu/RTL labels.

## Tenancy
Shared database/schema with tenant_id on tenant-owned rows. All queries must scope to tenant. Production should add PostgreSQL Row-Level Security, composite tenant-aware foreign keys and automated isolation tests.

## Identity
A global user can have memberships in multiple tenants. This MVP selects the first active membership after login; production must support explicit tenant selection and tenant switching. The SPA keeps the bearer token in `sessionStorage` and mirrors it in `tokenRef`/state through one `applyToken` helper. On refresh, only an explicit `401` or `403` from `GET /api/v1/auth/me` for the still-current token ends the session: `401` means an expired/revoked token, while `403` means a suspended/inactive membership or a blocked network, so the client clears the unusable token and shows a clear access suspended/blocked message in the sign-in dialog and as a page banner instead of a broken signed-in shell. Network/5xx failures, auxiliary `/students` or `/chat/conversations` failures, and responses from a superseded token leave the signed-in session intact, so a stale request cannot sign out a newer login.

## Realtime
Chat supports authenticated WebSockets with membership revalidation before every write and delivery, plus a 5-second REST polling fallback when `VITE_WS_URL` is unset. For more than one API instance set `REDIS_URL`: every instance subscribes to `unified-school:chat:<conversation_id>` and publishes message frames there, so a socket on any instance receives the event once. A failed publish falls back to local delivery, and conversation membership changes publish a control-only `membership_sync` frame so each instance re-checks its own sockets and closes removed members. Delivery acknowledgements and replay of missed frames remain outstanding; clients recover through polling and conversation history.

## Deployment
Docker Compose for development and small installations. Production needs HTTPS reverse proxy, secrets manager, managed/replicated database, backups, monitoring and tested recovery.
