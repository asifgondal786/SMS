# Implementation Status — Upgrade Pack

This archive is an **upgrade-ready source package and agent handoff**, not a claim that every production feature is already finished.

**Maintenance rule:** every completed change updates the Markdown documentation
in the same commit. At minimum add a feature bullet and a dated
`### Validation record` here, and update `docs/ARCHITECTURE.md`,
`docs/DATABASE_SCHEMA.md`, `docs/DEPLOYMENT.md`, `docs/TESTING.md` and
`docs/ROADMAP.md` when the change touches them. After a production deploy, add a
`### Production smoke - <date>` entry. `docs/HANDOVER.md` holds the short
summary, pending list and per-change checklist.

## Included now
- Original runnable MVP source (React/Vite, FastAPI, SQLAlchemy, PostgreSQL, Docker Compose).
- Locked architecture and migration blueprint.
- Additive SQLAlchemy model foundation for roles, permissions, delegated permissions, parent-child links, communication requests, group policies, complaints/history, suggestions/votes, attendance, meetings, student timeline and audit logs.
- Detailed master prompt instructing a coding agent to audit and implement the full architecture in the existing repository, with security and test acceptance criteria.
- Explicit tenant switching via `X-Tenant-Id` and active membership verification.
- Reusable role/permission/delegation evaluation service and initial system permission seeds.
- Tenant-scoped parent/student link, verified link, approved contact request, complaint, suggestion, attendance and meeting APIs.
- Private parent-teacher conversation creation only after target review approval.
- Duplicate-vote and duplicate-daily-attendance constraints.
- Alembic configuration and baseline metadata migration.
- Cross-tenant, duplicate-vote and membership boundary test foundation.
- Frontend bearer token moved from `localStorage` to session storage pending secure-cookie migration.
- Stage F: attendance correction request/review workflow, idempotent in-app notifications, parent-teacher meeting slot/booking lifecycle, student timeline create/upsert, and matching Meetings/Timeline/notification UI.
- Stage G (AI student progress assistant): provider-independent adapter (`disabled` by default, deterministic `mock`, and OpenAI-compatible), structured advisory reports with cited attendance evidence, human review/approval before parent visibility, immutable approved snapshots, safety-language and prompt-injection flags, parent notifications on publication, and an AI Reports screen with generate/review/publish/reject controls.
- Stage H (security/accessibility foundation): API security headers and HSTS, request-id propagation, CORS method/header allow-lists, `/health/ready` database readiness check, JWT issuer/audience/type/jti claims with legacy-token compatibility, login timing equalisation, password strength validation, static security headers and CSP for the Vercel frontend, skip link/focus-visible styles, dialog semantics and keyboard/Escape handling, labelled icon controls, live-region alerts, and backend end-to-end smoke coverage.
- P1 Homework & Exams vertical slice: tenant-scoped subjects, homework assignment with verified-parent/student notifications, homework submission/resubmission and staff grading, exams with scheduled/published states, per-student result entry with total-marks validation, result publication notifications, parent/student visibility limited to published results, and matching Homework/Exams screens for staff, parents and students.
- P1 Announcements & notification delivery: school-wide and class-scoped announcements with draft/publish/archive lifecycle, priority, expiry and per-user read state; idempotent in-app fan-out to active members, verified parents and students; provider-independent external delivery adapters (`disabled` by default, plus `mock`, SMTP and webhook), queued per-channel deliveries with retry counts and masked recipient listing, and an Announcements screen showing delivery availability and pending-dispatch controls.
- P1 Finance & fee ledger: tenant-scoped fee structures (class or school-wide), idempotent bulk invoice generation per period, student invoices with stored unpaid/partial/paid/void status and derived overdue state, payment receipts with unique numbers, void rules, finance summary totals, finance-only staff roles (`school_admin`, `principal`, `accountant`), parent/student access limited to their own verified invoices, idempotent finance notifications, and a Finance screen for staff, parents and students.
- P1 Academic structure: tenant-scoped campuses and academic sessions with a single active session, campus/session-bound classes, per-session student enrollments with idempotent bulk enrolment, withdrawal that clears the current class, reactivation of withdrawn rows on re-enrolment, archived-session enrollment blocking, teacher read-only structure visibility, parent/student enrollment history, and an Academics screen for staff, parents and students.
- P1 Guardian links & parent portal: pending/verified/rejected/revoked parent-student links with admin approval, rejection, revocation and reactivation, admin parent-account listing for the picker, parent portal access that follows verification (revoking a link removes access immediately), read-only guardian visibility for teachers and parents, and a Guardians screen for administrators, teachers and parents.
- P1 Teacher workspace: admin-managed teacher assignments to classes with an optional subject (class/subject validation, duplicate protection, archive and reactivation), teacher-scoped assignment lists, a per-teacher workspace with assigned classes, subject names, student rosters and homework/exam/correction workload counts, principal read-only staff views, parent/student denial, and a Teachers screen for administrators, principals and teachers.
- P1 Complaints and suggestions: complaint submission with tracking codes, manager assignment, server-enforced status transitions, internal notes versus parent-visible replies, submitter reopening with a reason, staff visibility scoped by assignment/confidentiality, and a Complaints screen; moderated suggestions with roadmap statuses, publish/unpublish, anonymous display, official responses, database-enforced one-vote-per-user and a Suggestions screen.
- Admin user lifecycle: admin-only user listing with role/status filters, account creation, full-name/role/membership-status updates, suspend/restore/archive with immediate access loss, self role/status protection, audited changes, bulk CSV import with per-row results, and a Users screen.
- Admin audit log: admin-only tenant-scoped audit search with action/resource-type/actor/date filters and free-text search, newest-first pagination, credential/secret field redaction, CSV export capped at 5,000 rows, an `audit.exported` trail event, and an Audit Log screen.
- Admin delegation center: admin-only permission catalogue, school-scoped grants with mandatory reasons and optional expiry, grantor-limit/self/duplicate/cross-tenant validation, immediate revoke and expiry enforcement, grantee visibility of their own delegated permissions, audit events, and a Delegations screen.
- School settings: tenant-scoped timezone, default language, future-attendance policy, complaint SLA and complaint-rejection policy, readable by any member and editable through `school.settings.update` (admin or delegated), with audited updates, enforced attendance/complaint rules, overdue badges and a Settings screen.
- Custom roles and permission matrix: admin-only role listing, custom role creation/rename/delete, per-role permission editing from the catalogue, protected `school_admin` role, user-role assignment/removal with self and admin-role guards, effective permissions that union legacy roles, assigned roles and delegations, audited changes, and a Roles screen.
- Parent feedback surveys: manager-created draft/open/closed surveys with configurable anonymity, one parent response per survey, keyed anonymous deduplication, manager-only response counts/averages/distribution/comments, anonymity locked after responses, delete guarded by responses, audited survey changes and a Feedback screen for managers and parents.
- Private complaint attachments: submitter/assignee/manager uploads with magic-byte content detection plus matching extension, configurable size and per-complaint limits, database-private storage with SHA-256 metadata, optional malware scanning with `clean`/`infected`/`not_scanned` status, access re-checked on every download, short-lived HMAC-signed URLs, and an Attachments panel on the Complaints screen.
- Attachment malware scanning adapter: provider-independent scanner with `disabled` (default), deterministic `mock`, and a `clamav` client that streams files to clamd over TCP; infected uploads are rejected and audited, scanner outages fail closed by default, stored files can be re-scanned on demand, `infected`/uncleared rows are blocked from download, an admin-visible scanning-status endpoint, and `scan_engine`/`scan_detail`/`scanned_at` metadata on every attachment.
- Email verification and password reset: single-use hashed codes with expiry, rate-limited generic request endpoints, provider-backed email delivery with an honest `unavailable` status when delivery is disabled, development-only code exposure, a login dialog for reset/verification flows, an unverified-email banner, and token-version session revocation after password reset.
- Conversation membership lifecycle: active/removed membership status enforced on every conversation list, read and write; creator-only member additions; creator/admin removals with creator protection; immediate access revocation for removed members; re-add reactivation; audit events; and a Chatboard members panel with add/remove controls.
- Realtime chat transport: optional WebSocket endpoint with token/tenant handshake, origin allow-listing, revocation checks, database re-checks before every write and delivery, REST-post broadcast, immediate close of removed members before the next delivery, and a 5-second REST polling fallback when `VITE_WS_URL` is unset (the production Vercel deployment uses polling).
- Optional multi-instance chat backplane: when `REDIS_URL` is set, every API instance subscribes to a Redis pub/sub channel per conversation and publishes message frames there, so sockets attached to different instances receive the same event without duplicate local delivery; a failed publish falls back to in-process delivery, malformed events are ignored, the subscriber reconnects with capped exponential backoff, and member removal broadcasts a control-only `membership_sync` event that makes every instance re-check and close its own unauthorized sockets. With no `REDIS_URL` the backplane is a no-op and single-instance behaviour is unchanged.
- Notification delivery retry worker: provider-independent retry scheduler with a conditional `pending`/`failed` → `processing` claim that prevents duplicate sends, exponential backoff with a configurable cap, attempt limits, stale-lock recovery for crashed workers, an admin/principal in-tenant dispatch route, and a token-guarded internal endpoint plus self-hosted CLI for scheduled drains. Retry timing is exposed as `next_attempt_at` on delivery rows.
- English/Urdu localization with RTL: a source-keyed i18n dictionary with English fallback, document `lang`/`dir` switching, Urdu typography and RTL layout rules, a persisted per-user language preference (the school default applies only until the user chooses), and bilingual navigation, dashboard, authentication, settings, students, announcements, attendance and chatboard surfaces. A `check:i18n` script fails CI when a static UI string has no Urdu entry.
- Role-based dashboards and navigation: a tenant-scoped `GET /api/v1/dashboard` endpoint returns role-appropriate metric cards and compact panels (`school_admin`/`principal` school operations, `accountant` finance, `teacher` assigned classes and workload, `parent` verified linked children, `student` own attendance/homework/exams/fees, `receptionist` front desk, and a minimal fallback) computed from real tenant data with no invented values; the frontend filters navigation by role, uses a role-specific quick action, renders live cards/panels with links to their modules, and shows loading/error/retry states plus a signed-out preview. Dashboard cards, hints and panels are bilingual with RTL support.
- Permission-controlled chat-to-action and assistant: a stored `AssistantActionProposal` records each requested action with provider/model, prompt version, normalized parameters, summary, safety flags, requester and reviewer; nothing executes until an eligible human reviewer approves it. The first action catalogue covers school-wide `announcement_draft` (creates a draft, never auto-publishes), `complaint_assignment` (manager assignment with history and notification) and `meeting_slot` (permission-gated slot creation). Structured requests work without any AI provider; the optional adapter stays `disabled` by default (returns `503`, no fabricated actions), `mock` is deterministic for tests/local QA, and OpenAI-compatible endpoints are opt-in. Approval/rejection is audited, rejection requires a reason, executed proposals store their result, and the Assistant screen offers structured forms, an optional natural-language instruction box, a proposal list with approve/reject, and bilingual RTL labels. Migration `021` adds `assistant_action_proposals`.
- P2 SaaS plans and billing: a global plan catalogue seeded with `free`/`starter`/`growth`, one current subscription per tenant with a free-plan fallback, live student/staff usage and remaining counts, opt-in limit enforcement on student creation, staff creation and bulk import, manual platform invoices with open/paid/void lifecycle, an append-only billing event trail, provider-independent checkout (`disabled` by default returns `503`; deterministic `mock` never changes a plan or takes payment), and a platform-admin control plane for plans, tenants, subscriptions and invoices. Platform access is environment-driven through `PLATFORM_ADMIN_EMAILS` so no tenant role can self-upgrade. Migration `022` adds `subscription_plans`, `tenant_subscriptions`, `billing_invoices` and `billing_events`. The tenant Billing screen shows plan/usage/limits/provider/invoices, and the Platform screen appears only for platform administrators with bilingual RTL labels.
- P2 self-hosted installer and update channel: a production compose stack (`docker-compose.selfhost.yml`) with a build-stage frontend image served by nginx, an API image that includes Alembic and the root `VERSION` file, PostgreSQL and Redis; a standard-library `scripts/selfhost/install.py` that generates `.env` secrets, builds, migrates and runs diagnostics; a read-only update channel (`GET /api/v1/system/version` for any authenticated user, `/system/doctor` and `/system/updates` for platform or school administrators) that validates and compares an operator-hosted JSON manifest without downloading or executing code; an operator CLI (`python -m app.cli.selfhost version|doctor|update-check|upgrade`); and `scripts/selfhost/update.py`, which backs up PostgreSQL, verifies an optional archive checksum, rebuilds the stack and applies Alembic migrations. The doctor never returns secrets. No database migration is required.
- P2 advanced analytics, observability and enterprise controls: `GET /api/v1/analytics/overview?days=1..365` computes tenant-scoped aggregates from stored rows for `school_admin`, `principal` and `accountant` (teacher/parent/student receive `403`), covering active/new students and students per class, attendance totals plus a daily series and rate, fees grouped by currency (invoiced and collected flows, current outstanding, no cross-currency sums), complaints (open, overdue against the tenant SLA, created/resolved in range), homework assigned/submitted/graded, messages and active enrollments per class. `backend/app/core/observability.py` adds a lock-protected, bounded in-process metrics registry and `MetricsMiddleware`; `GET /api/v1/system/metrics` (platform administrator or active `school_admin`) reports uptime, request totals, in-flight requests, server errors, p50/p95/p99 latency over the last 2,048 requests and per-route counters keyed by FastAPI route templates (never raw IDs, query strings or tenant data). The frontend adds an `Analytics` screen with a 7/30/90-day range selector, real stat cards, an attendance bar chart, per-currency finance cards and bilingual RTL labels. No database migration is required.
- P0 installable PWA: `frontend/public/manifest.webmanifest` declares name, standalone display, theme/background colours, `start_url`/scope `/` and 192/512/maskable icons; `index.html` links the manifest, 192px icon and apple-touch icon, and `frontend/src/main.jsx` registers `frontend/public/sw.js` only in production builds. The service worker precaches the shell HTML plus the hashed `/assets/` script/style files referenced by it (plus the manifest and icons) during install, deletes `/assets/` entries from older builds, serves hashed assets cache-first, and never caches `/api/*`, `/health`, `/sw.js` or cross-origin traffic. Navigations are network-first with the cached shell as the fallback for network failures and hosting/edge 5xx responses, and a minimal offline page is used only when no shell exists. Cached responses are rebuilt with a reduced header set so `Vary: Origin` and `Content-Encoding` metadata from the host cannot break CORS module requests. `vercel.json` and `frontend/nginx.conf` serve `/sw.js` with `max-age=0, must-revalidate` and `Service-Worker-Allowed: /`, and the manifest as `application/manifest+json`. No database migration is required.
- P2 enterprise access control (IP allow-list): tenant-scoped `GET`/`PUT /api/v1/security/ip-allowlist` behind the existing `school.settings.update` permission, validated and canonicalised IP/CIDR entries (IPv4 and IPv6, deduplicated, max 100) stored in `tenant_settings.ip_allowlist_json` (migration `023`). The rule is disabled by default. When enabled, `current_context` rejects any authenticated tenant request from an address outside the list with `403`, and the chat WebSocket handshake closes before accepting the socket. Enabling requires the caller's own resolved address to be listed, preventing immediate self-lockout; blocked callers cannot read or change the policy. The client address comes from the socket peer, or from `X-Forwarded-For`/`X-Real-IP` only when `TRUST_PROXY_HEADERS=true` (documented as a trusted-proxy-only setting). Changes are audited as `security.ip_allowlist_updated`, and the Settings screen shows the toggle, entries, current IP and allowed/blocked state with Urdu/RTL labels. Migration `023` is required to enable it; before it runs the endpoint reports `available: false` and updates return `503` while every other tenant route keeps working.
- P2 enterprise identity (OIDC single sign-on): tenant-scoped `GET`/`PUT /api/v1/security/sso` behind `school.settings.update` stores a per-tenant OIDC configuration (provider label, issuer, client ID, Fernet-encrypted client secret, scopes, allowed email domains, default role, JIT provisioning toggle) in `tenant_sso_configs` (migration `024`); the secret is encrypted with a key derived from `JWT_SECRET` and is never returned by the API or written to audit metadata. The public flow (`GET /api/v1/auth/sso/{slug}`, `POST /api/v1/auth/sso/{slug}/start`, `GET /api/v1/auth/sso/callback`, `POST /api/v1/auth/sso/exchange`) uses authorization-code + PKCE with a single-use state row (`sso_login_states`) and nonce, exchanges the code at the provider token endpoint, validates the ID token against the provider JWKS (signature, `iss`, `aud`, `exp`, `nonce`; asymmetric algorithms only), requires a configured email domain, resolves the user and membership (provisioning only when JIT is enabled and never with `school_admin`) and issues a short-lived single-use exchange code (`sso_exchange_codes`) that the frontend trades for the normal API JWT. Failures redirect with safe `sso_error` codes; `auth.sso_login` and `auth.sso_jit_provisioned` are audited. A `mock://local` provider is available only outside production. The login screen adds a school-slug SSO entry and handles `?sso_code`/`?sso_error`; the Settings screen adds the SSO panel with Urdu/RTL labels. Migration `024` is required; before it runs the config endpoint reports `available: false`, updates return `503` and every existing route keeps working.
- P2 enterprise provisioning (SCIM 2.0): per-tenant SCIM bearer token managed through `GET /api/v1/security/scim`, `POST /api/v1/security/scim/token` and `DELETE /api/v1/security/scim/token` behind `school.settings.update`; only a SHA-256 digest and non-secret prefix are stored in `tenant_scim_configs` (migration `025`), and the plaintext token is returned once on generation/rotation. SCIM 2.0 endpoints `/scim/v2/ServiceProviderConfig`, `/scim/v2/Users` and `/scim/v2/Groups` authenticate the per-tenant token, return `application/scim+json` including standard `Error` responses, and also enforce the tenant IP allow-list. Users map to `users` + `memberships` + `user_roles` with a primary role from the role extension (`urn:unified-school:scim:schemas:extension:role:1.0`) or `roles[0]`, default `student`, never `school_admin`; the optional guardian extension (`urn:unified-school:scim:schemas:extension:guardian:1.0`) links parent accounts to students as verified `ParentStudentLink` rows (removed links are revoked, never hard-deleted). Groups map to `roles` and `user_roles`: system roles cannot be renamed/deleted, `school_admin` is read-only, custom groups can be renamed and deleted only when empty. Listing supports single simple filters (`userName`, `emails.value`, `displayName`, `name.formatted`, `active`, `id`; `displayName`/`id` for groups) and `startIndex`/`count` pagination. `PATCH`/`PUT` update names, emails, roles, active state and guardian links; `DELETE` users sets the membership to `inactive` (never hard-deletes users or history). Provisioning writes are audited (`scim.user_created`, `scim.user_updated`, `scim.user_deactivated`, `scim.user_reactivated`, `scim.guardian_links_updated`, `scim.group_created`, `scim.group_updated`, `scim.group_deleted`) plus token rotation/revocation. The Settings screen adds a SCIM panel showing the base URL and token prefix with generate/rotate/revoke controls and one-time token display with Urdu/RTL labels. Before migration `025` the config endpoint reports `available: false`, admin writes and SCIM calls return `503` naming migration `025`, and every other route keeps working.
- P0 production reliability and narrow-screen UI fixes: the PWA shell cache is bumped to `unified-school-shell-v3`, navigation requests bypass the HTTP cache (`cache: 'no-store'`), and `main.jsx` reloads once when an existing service-worker controller is replaced so a stale running shell cannot keep old JavaScript after a deploy; `updateViaCache: 'none'` and a visibility-triggered `registration.update()` pick up new workers promptly. The frontend auth refresh only ends the session on an explicit `401` from `/auth/me` for the still-current token, ignores stale responses using a token ref, and treats `/students` or `/chat/conversations` failures as auxiliary so a network/5xx error cannot sign out a fresh login; all token writes go through `applyToken`. An explicit `403` from `/auth/me` for the still-current token (e.g., a suspended/inactive membership or blocked network) clears the unusable session instead of leaving a broken signed-in shell and shows a clear bilingual “access suspended or blocked” message in the sign-in dialog and as a page banner; sign-in `403` responses show the same clear message in the dialog rather than a browser alert. `vercel.json` pins the Vercel function region to `syd1` (close to the Supabase `ap-southeast-2` database), and `bcrypt==4.0.1` is pinned in both `backend/requirements.txt` and `pyproject.toml` so passlib 1.7.4 does not log the missing `bcrypt.__about__` version warning. Responsive CSS keeps the topbar and Sign in/Sign out buttons within narrow (300–375px) LTR/RTL viewports, hides the Search button at ≤360px, gives settings helper paragraphs a 1.6 line-height with `overflow-wrap:anywhere`, and wraps long callback URLs/code. No database migration is required.

- P2 enterprise multi-factor authentication, operator allow-list recovery and encrypted backups: TOTP MFA (migration `026`) adds `user_mfa_settings` (Fernet-encrypted TOTP secret reusing the SSO client-secret helper keyed from `JWT_SECRET`), `user_mfa_recovery_codes` (ten single-use SHA-256 digests, shown once), `mfa_challenges` (short-lived single-use `mfa_challenge` tokens, `typ="mfa_challenge"`, never accepted as access tokens, SHA-256 digest storage and purpose `verify`/`enroll`), `mfa_attempt_lockouts` (per-user code-failure lockout with `429` and `Retry-After`) and `tenant_mfa_settings` (`policy` `optional`/`required`, default optional; `trust_idp_mfa` default false). Enrolment requires the current password plus a valid code (or a fresh enrolment challenge), returns an `otpauth://` URI, manual key and ten recovery codes once; enable/disable bump `token_version`. Password and SSO sign-in return an `mfa_challenge` instead of an access token for enrolled accounts, and `required` policy forces unenrolled `school_admin`/`principal`/`accountant` members through enrolment without permanent lockout. Disable and recovery-code regeneration require the password plus a valid TOTP/recovery code. Lost devices are reset only by another same-tenant `school_admin` or a platform administrator (never self, audited `mfa.reset_by_admin`, target `token_version` bumped, re-enrolment required; no email self-reset). Audit entries never include secrets/codes/tokens. Deploy-safe before migration `026`: status reports `available: false` and MFA writes return `503` naming migration `026`. The frontend adds Settings → Two-step verification (MFA), School MFA policy, user MFA reset and a login code step with a locally rendered inline-SVG QR code (`qrcode-generator`, no external QR requests), recovery-codes screen and Urdu/RTL labels. Operator CLI: `python -m app.cli.selfhost disable-ip-allowlist --tenant-id <id>` or `--tenant-name <name>` disables only the target tenant's IP allow-list, preserves entries and audits `security.ip_allowlist_disabled_by_operator` (`actor_id=null`, `source=operator_cli`); ambiguous/missing tenants or a missing migration `023` exit `2` without changes. Scheduled backups: `.github/workflows/scheduled-backup.yml` runs daily `pg_dump --format=custom --schema=public --no-owner --no-privileges` from `BACKUP_DATABASE_URL`, rejects dumps smaller than 4 KiB or without `TABLE DATA public`, encrypts with `age` to `BACKUP_AGE_RECIPIENT` before uploading only the `.age` artifact (30-day retention), fails loudly when secrets are missing and never echoes secrets; `scripts/ops/restore_drill.ps1`/`.sh` restore plaintext or age-encrypted dumps into a throwaway `postgres:17` container, print revision/user/table counts and remove the container.

## Still requires implementation/integration
- Full Urdu translation of the remaining module bodies (localization, RTL layout, persistence and the core screens are implemented; academics, guardians, teachers, users, audit, delegations, roles, meetings, timeline, homework, exams, complaints, suggestions, feedback, finance and AI-report form labels still fall back to English).
- Complete scope-aware permissions and delegated-permission grant validation.
- Class/resource-scoped role and delegation enforcement (school scope is implemented); custom roles add permission-gated actions but classic screens still use legacy role checks.
- Configured email/SMS/WhatsApp/push providers and a phone/device recipient directory (the retry worker, backoff and idempotent dispatch are implemented; only email has a stored recipient). Realtime WebSockets are implemented for self-hosted deployments; multi-instance fan-out needs a provisioned Redis (`REDIS_URL`) plus one shared backplane, and Vercel serverless keeps using REST polling.
- Malware scanning engine configuration in production (the adapter, ClamAV protocol client, fail-closed behaviour and rescan flow are implemented; deployments run with `ATTACHMENT_SCAN_PROVIDER=disabled` until a clamd endpoint is supplied, and existing `not_scanned` files stay downloadable unless re-scanned).
- Real AI provider credentials and configuration. Subject/homework/exam data is now modelled, but the AI report builder does not yet consume exam results for subject trends; that enrichment and the background AI job/retry worker remain outstanding.
- Real payment-provider integration for billing (checkout, webhooks, renewals, proration, tax, dunning and receipts are not implemented). The default provider is `disabled`; `mock` only exercises the flow locally. Limit enforcement covers student and staff counts only, and a platform administrator is currently bootstrapped through `PLATFORM_ADMIN_EMAILS` rather than a dedicated platform-user record.
- Remaining Stage H work: browser-level accessibility/E2E automation, dependency/container scanning, CSP reporting, and an external penetration test.
- Update delivery hardening: the update manifest is fetched over HTTP(S) with an optional bearer token and the archive sha256 is verified only when the operator passes `--archive`; manifests are not cryptographically signed, there is no automatic rollout, no staged/rollback automation and no image-registry digest verification. Applying an update always requires the operator command with `--yes`.
- Enterprise identity and retention automation: tenant IP allow-listing, OIDC
  single sign-on, SCIM 2.0 provisioning and TOTP multi-factor authentication are
  implemented (see the P2 enterprise entries; migrations `023`, `024`, `025` and
  `026`), with an operator IP allow-list recovery CLI and scheduled encrypted
  backups plus restore-drill scripts. SAML, automated data-retention/deletion
  policies and an external SIEM/export pipeline are not implemented. Existing
  controls cover tenant RBAC, custom roles and delegated permissions, append-only
  audit records, security headers, rate limits and session revocation; the
  metrics endpoint is per-process and intentionally excludes tenant data.
  Deployments needing SAML or policy-driven retention must add them before
  claiming full enterprise identity compliance.
- PWA delivery beyond the app shell: install/offline verification is manual (no browser E2E runner), there is no Web Push or background-sync integration, and the worker caches only the public shell — authenticated screens and tenant data still require a connection.

## Important
Do not deploy this upgrade pack as a production school system until the agent has completed the checklist in `CODING_AGENT_MASTER_PROMPT.md`, generated migrations, run tests and completed a security review.

## Validation record — 2026-12-05 (Stage F)

- Backend Python compilation: passed.
- Backend pytest: 13 tests passed, including Stage F attendance corrections, linked-parent access, tenant isolation, notification idempotency, meeting lifecycle and timeline visibility.
- Frontend production build: passed with Vite.
- Alembic head: `005` (`attendance_corrections`, `notifications`, correction originals and active-booking guard).

## Validation record — 2026-12-05 (Stage H)

- Backend pytest: **26 tests passed** (13 existing + 13 Stage H tests).
- Stage H tests cover security headers, request-id validation, CORS allow-list,
  database readiness, development docs CSP compatibility, production HSTS/docs
  disabling, JWT claim validation and legacy-token compatibility, password
  strength, registration rate limiting, and an end-to-end
  register → class → student → attendance → notification flow.
- Frontend production build: passed with Vite.
- `vercel.json` validated as JSON; frontend CSP allows the existing Google Fonts
  import and same-origin API calls.
- Production deployment and header smoke testing still need to be run after the
  commit is pushed.

### Production smoke — 2026-12-05 (Stage H)

- Vercel production deployment: Ready; both production aliases point to the
  Stage H build.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200 with `database: ok`.
- `/`: 200 with the frontend CSP; `/api/docs`: 404.
- `X-Request-ID` echo, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy` and HSTS verified on the production API.
- Unauthenticated and invalid-token requests to `/api/v1/auth/me`: 401.
- CORS preflight for the canonical production alias: 200 with the expected
  allowed headers; `CORS_ORIGINS` includes both production aliases.

## Validation record — 2026-11-21

- Backend Python compilation: passed.
- Backend pytest: 2 tests passed (`test_cross_tenant_student_is_denied`, `test_suggestion_vote_is_unique`).
- Frontend production build: passed with Vite.
- Docker Compose configuration and live health checks: not yet run in this implementation pass.

## Validation record — 2026-12-05 (Stage G)

- Backend Python compilation: passed.
- Backend pytest: **32 tests passed** (26 existing + 6 Stage G tests).
- Stage G tests cover: disabled provider returns 503 and creates no report,
  mock generation creates a draft, parent visibility is blocked until approval,
  rejection keeps reports hidden, banned medical/ranking language blocks
  approval, prompt-injection observations are flagged, and role/tenant
  isolation is enforced.
- Frontend production build: passed with Vite.
- Alembic head: `006` (`ai_progress_reports`).
- AI is disabled by default (`AI_PROVIDER=disabled`); `/api/v1/ai/status`
  reports `available: false` and generation returns HTTP 503 until a real
  provider is configured. The app remains functional without any AI key and
  never fabricates a report.

### Production smoke — 2026-12-05 (Stage G)

- Production migration applied through `006` using the Supabase session-mode
  pooler; `alembic current` reports `006 (head)`.
- Vercel production deployment: Ready; both production aliases point to the
  Stage G build.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200 with `database: ok`.
- `/api/v1/ai/status` and `/api/v1/students/{id}/ai-progress-reports` return
  401 without a token, confirming the Stage G routes are deployed and protected.
- `/api/docs`: 404; `/`: 200 with the frontend CSP and HSTS; CORS preflight for
  `/api/v1/ai/status`: 200.
- The disabled-provider 503 behaviour and full review workflow are covered by
  the Stage G backend tests. An authenticated production generation check was
  not run to avoid creating a test tenant in the live school database.
- `httpx` was added to the root runtime dependencies after the first deployment
  exposed a missing module; the corrected deployment serves API requests
  normally.

## Validation record — 2026-12-05 (P1 Homework & Exams)

- Backend Python compilation: passed.
- Backend pytest: **37 tests passed** (32 existing + 5 Homework & Exams tests).
- Homework & Exams tests cover subject uniqueness and role checks, homework
  assignment and parent visibility, submission/resubmission and staff grading,
  exam result validation against total marks, publication gating for
  parents/students, publish notifications, class-enrolment checks and
  cross-tenant isolation.
- Frontend production build: passed with Vite; Homework and Exams screens added
  for staff, parents and students.
- Alembic head: `007` (`subjects`, `homework`, `homework_submissions`, `exams`,
  `exam_results`).
- Migration chain `001` → `007` and all new indexes verified on a temporary
  SQLite database.

### Production smoke — 2026-12-06 (P1 Homework & Exams)

- Production migration applied through `007` using the Supabase session-mode
  pooler; `alembic current` reports `007 (head)`, and `subjects`, `homework`,
  `homework_submissions`, `exams` and `exam_results` exist in the production
  database.
- GitHub Actions CI passed for the feature and docs commits.
- Vercel production deployment served the new frontend bundle
  (`index-sdEEockr.js`) on both production aliases.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200 with `database: ok`.
- `/api/v1/subjects`, `/api/v1/homework`, `/api/v1/exams` and
  `/api/v1/students/{id}/homework` return 401 without a token, confirming the
  new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production CRUD was not exercised to avoid creating test
  academic records in the live school database; the same flows are covered by
  the backend tests.

## Validation record — 2026-12-06 (P1 Announcements & Notification Delivery)

- Backend Python compilation: passed.
- Backend pytest: **42 tests passed** (37 existing + 4 announcements/delivery
  tests + 1 scoped student-roster test).
- New tests cover announcement role and audience rules, draft/publish/archive
  lifecycle, class and school recipient fan-out, read-state tracking, expiry
  and audience visibility filters, default disabled delivery provider,
  mock-provider queueing and dispatch, masked recipient output, tenant/auth
  boundaries, and parent-only student roster scoping with resolved class
  labels.
- Frontend production build: passed with Vite; Announcements screen added for
  staff, parents and students.
- Alembic head: `008` (`announcements`, `notification_deliveries`).
- Migration chain `001` → `008` and all new indexes verified on a temporary
  SQLite database.
- External delivery remains disabled by default (`NOTIFICATION_PROVIDER=disabled`);
  enabling `mock`/`smtp`/`webhook` queues delivery rows without changing the
  default in-app behaviour.

### Production smoke — 2026-12-06 (P1 Announcements & Notification Delivery)

- Production migration applied through `008` using the Supabase session-mode
  pooler; `alembic current` reports `008 (head)`, and `announcements` and
  `notification_deliveries` exist in the production database.
- GitHub Actions CI passed for the feature and docs commits.
- Vercel production deployment served the new frontend bundle
  (`index-D-zrh6bm.js`) on both production aliases.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200 with `database: ok`.
- `/api/v1/announcements`, `/api/v1/notifications/delivery/status` and
  `/api/v1/notifications/deliveries` return 401 without a token, confirming the
  new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- External delivery remains disabled in production; no provider credentials
  were configured and no test announcements were created in the live school
  database.

### Live UI QA — 2026-12-06 (dummy local school)

The app was run locally against a temporary SQLite database with a seeded
dummy school and exercised through the browser at a 611px mobile viewport.
Sign-in, overview, students, attendance, meetings, timeline, AI status,
homework submit, exams, announcements (draft/publish/archive/read), delivery
bar, notification bell and parent-vs-staff visibility were checked without
console errors. Fixes made during this pass:

- Resolved student class labels from `class_id` in list/create responses.
- Scoped `GET /api/v1/students` so parents see only verified linked children
  and students see only their own record (staff still see the full roster).
- Removed stale “module foundation” placeholders from Homework, Exams and
  Announcements; they remain only for unimplemented Teachers and Settings.
- Added `aria-label`/`title` to collapsed sidebar navigation buttons for
  accessibility at mobile widths.
- Used the signed-in user's name in the overview greeting and sidebar avatar.
- Hid the “New” badge and “Mark read” action from staff announcement views.
- Wired the Settings sidebar button and corrected the empty-Chatboard copy for
  signed-in users.

## Validation record — 2026-12-07 (P1 Finance & Fee Ledger)

- Backend Python compilation: passed.
- Backend pytest: **46 tests passed** (42 existing + 4 finance tests).
- Finance tests cover finance role boundaries (accountant/principal/admin only),
  fee-structure creation, duplicate and archive handling, idempotent bulk
  invoice generation, parent and student invoice scoping, partial/full payment
  ledger updates, overpayment and paid-invoice rejection, void rules, overdue
  derivation, finance summary totals, receipt numbering, finance notifications
  and cross-tenant isolation.
- Frontend production build: passed with Vite; Finance screen added for staff,
  parents and students.
- Alembic head: `009` (`fee_structures`, `invoices`, `payments`).
- Migration chain `001` → `009` and all new indexes verified on a temporary
  SQLite database.

### Live UI QA — 2026-12-07 (finance, dummy local school)

The Finance screen was exercised against the temporary SQLite school through
the browser at a 611px mobile viewport with no console errors:

- Staff: created a monthly fee structure, generated invoices for both students
  in the class, confirmed the second run skipped existing invoices, recorded a
  partial bank payment (status changed to `partial`, receipt chip shown), and
  voided a temporary overdue invoice with confirmation.
- Parent: saw only their linked child, invoice summary, overdue badge and
  payment/receipt rows; switching away and back re-loaded the correct data.
- Fixed void-action visibility and blocked payment actions on void invoices
  during this pass.

### Production smoke — 2026-12-07 (P1 Finance & Fee Ledger)

- Production migration applied through `009` using the Supabase session-mode
  pooler; `alembic current` reports `009 (head)`, and `fee_structures`,
  `invoices` and `payments` exist in the production database.
- GitHub Actions CI passed for the backend, frontend and docs commits.
- Vercel production deployment served the new frontend bundle
  (`index-DqpE52hs.js`) on both production aliases; the bundle contains the
  finance API paths and Finance screen controls.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200 with `database: ok`.
- `/api/v1/finance/summary`, `/api/v1/fee-structures` and `/api/v1/invoices`
  return 401 without a token, confirming the new routes are deployed and
  protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production CRUD was not exercised to avoid creating fee records
  in the live school database; the same flows are covered by backend tests and
  the local live UI QA pass.

## Validation record — 2026-12-07 (P1 Academic Structure)

- Backend Python compilation: passed.
- Backend pytest: **49 tests passed** (46 existing + 3 academic structure tests).
- Structure tests cover campus/session role boundaries, single-active-session and
  archive rules, class binding to campus and session, bulk enrollment
  idempotency, withdrawn-enrollment reactivation, withdrawal clearing the
  student's current class, archived-session enrollment blocking, parent/student
  enrollment scoping and cross-tenant isolation.
- Frontend production build: passed with Vite; Academics screen added for staff,
  teachers, parents and students.
- Alembic head: `010` (`campuses`, `academic_sessions`, `enrollments`,
  `classes.campus_id`, `classes.academic_session_id`).
- Migration chain `001` → `010` and all new indexes verified on a temporary
  SQLite database.

### Live UI QA — 2026-12-07 (academics, dummy local school)

The Academics screen was exercised against the temporary SQLite school through
the browser at a 611px mobile viewport with no console errors:

- Admin: created a campus and an academic session, created a class bound to both,
  bulk-enrolled both students, confirmed class labels updated on the Students
  list, re-ran the same bulk request (0 created, 2 skipped), withdrew a student
  with confirmation (class cleared, status `withdrawn`), re-enrolled the same
  student (row reactivated rather than duplicated), and confirmed the campus
  archive was blocked while classes referenced it.
- Teacher: read-only campuses, sessions, classes and enrollment lists with no
  management controls.
- Parent: saw only the linked child's enrollment with session and enrolled date.
- Fixed the withdrawn-student re-enrollment rule during this pass; the API now
  reactivates the existing per-session enrollment instead of returning a
  duplicate conflict.

### Production smoke — 2026-12-07 (P1 Academic Structure)

- Production migration applied through `010` using the Supabase session-mode
  pooler; `alembic current` reports `010 (head)`, `campuses`,
  `academic_sessions` and `enrollments` exist, and `classes` has `campus_id`
  and `academic_session_id`.
- GitHub Actions CI passed for the backend and frontend commits.
- Vercel production deployment served the new frontend bundle
  (`index-Dob1NrRy.js`) on both production aliases; the bundle contains the
  campus/session/enrollment API paths and Academics screen controls.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `/api/v1/campuses`, `/api/v1/academic-sessions` and `/api/v1/enrollments`
  return 401 without a token, and `GET /api/v1/enrollments/bulk` returns 405,
  confirming the new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production CRUD was not exercised to avoid creating structure
  records in the live school database; the same flows are covered by backend
  tests and the local live UI QA pass.

## Validation record — 2026-12-07 (P1 Guardian Links & Parent Portal)

- Backend Python compilation: passed.
- Backend pytest: **51 tests passed** (49 existing + 2 guardian link tests).
- Guardian tests cover admin-only user listing and parent filtering, link
  creation with duplicate protection, approve/reject/revoke rules, reactivation
  of rejected or revoked links, staff/parent/student visibility limits, parent
  portal access following link verification, and cross-tenant isolation.
- Frontend production build: passed with Vite; Guardians screen added for
  administrators, teachers and parents.
- No new migration was required; `parent_student_links` already exists from the
  baseline schema and only API/UI behaviour changed.

### Live UI QA — 2026-12-07 (guardians, dummy local school)

The Guardians screen was exercised against the temporary SQLite school through
the browser at a 611px mobile viewport with no console errors:

- Admin: created a pending link for a new student, approved it, revoked it with
  a confirmation prompt, re-created the same pair (reactivated as pending with
  the updated relationship), rejected it, and confirmed the status filters and
  summary counts updated each time.
- Teacher: read-only list of all tenant links with no management form.
- Parent: saw only their own links and no approval controls; verified access
  continued to gate attendance, finance and enrollment data.
- Link reactivation (rejected/revoked → pending) was confirmed through the UI
  during this pass.

### Production smoke — 2026-12-07 (P1 Guardian Links & Parent Portal)

- GitHub Actions CI passed for the backend, frontend and docs commits.
- Vercel production deployment served the new frontend bundle
  (`index-B2TMmb_T.js`) on both production aliases; the bundle contains the
  guardian-link API paths and Guardians screen controls.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `/api/v1/users` and `/api/v1/parent-links` return 401 without a token,
  confirming the new/extended routes are deployed and protected.
- `/api/docs`: 404.
- No schema migration was required for this slice; authenticated production
  flows were not exercised to avoid altering live guardian links, and the same
  flows are covered by backend tests and the local live UI QA pass.

## Validation record — 2026-12-07 (P1 Teacher Workspace)

- Backend Python compilation: passed.
- Backend pytest: **54 tests passed** (51 existing + 3 teacher workspace tests).
- Teacher workspace tests cover admin-only assignment management, assignment
  lifecycle with duplicate protection, archive rules and archived-row
  reactivation, subject/class mismatch rejection, per-teacher assignment
  scoping, workspace rosters and workload stats, the staff `teacher_user_id`
  requirement, parent/student denial and cross-tenant isolation.
- Frontend production build: passed with Vite; Teachers screen added for
  administrators, principals and teachers.
- Alembic head: `011` (`teacher_assignments` with teacher/class/subject
  uniqueness and tenant/teacher, tenant/class, tenant/status indexes).
- Migration chain `001` → `011` and the new table/indexes verified on a
  temporary SQLite database.

### Live UI QA — 2026-12-07 (teacher workspace, dummy local school)

The Teachers screen was exercised against the temporary SQLite school through
the browser at a 611px mobile viewport with no unexpected console errors:

- Admin: selected a teacher, class and subject, created an assignment, watched
  summary counts and the teacher workspace roster update, triggered the
  duplicate-assignment conflict, archived the assignment with a confirmation
  prompt, confirmed the active list and workspace emptied, enabled
  "Include archived" to see the archived row, then re-assigned the same
  teacher/class/subject and confirmed the row reactivated in place.
- Teacher: saw only their own assignment, classes, subject names and student
  roster with no management form or archive control.
- Parent: received the staff-only empty state with no assignment data or forms.

### Production smoke — 2026-12-08 (P1 Teacher Workspace)

- Production migration applied through `011` using the Supabase session-mode
  pooler; `alembic current` reports `011 (head)`, `teacher_assignments` exists
  with its teacher/class/subject unique constraint and index set.
- GitHub Actions CI passed for the backend/frontend feature commit.
- Vercel production deployment served the new frontend bundle
  (`index-BEdMzqwR.js`) on both production aliases; the bundle contains the
  teacher-assignment/workspace API paths and Teachers screen controls.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `/api/v1/teacher-assignments` and `/api/v1/teacher-workspace` return 401
  without a token, confirming the new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production assignment CRUD was not exercised to avoid altering
  the live school's teachers; the same flows are covered by backend tests and
  the local live UI QA pass.

## Validation record — 2026-12-08 (P1 Complaints & Suggestions)

- Backend Python compilation: passed.
- Backend pytest: **57 tests passed** (54 existing + 3 complaint/suggestion
  tests). The new tests cover complaint submit/list scoping, manager
  assignment, server-enforced status transitions, internal-note versus
  parent-reply visibility, submitter reopening, non-confidential staff
  visibility, suggestion moderation, published-only listing, anonymous author
  hiding, vote uniqueness and cross-tenant isolation.
- Frontend production build: passed with Vite; Complaints and Suggestions
  screens added to the sidebar.
- Alembic head: `012` (`suggestions.response`, `suggestions.responded_at` and
  `ix_suggestion_tenant_published`).
- Migration chain `001` → `012` verified on a temporary SQLite database.

### Live UI QA — 2026-12-08 (complaints & suggestions, dummy local school)

The Complaints and Suggestions screens were exercised through the browser at a
611px mobile viewport with no unexpected console errors:

- Parent: submitted a complaint, saw only their own complaint, opened the
  detail, confirmed no manager controls were shown, and after resolution
  confirmed internal notes stayed hidden while the parent-visible reply
  appeared; reopened the complaint with a reason.
- Admin: saw all complaints, assigned the complaint to a teacher, saved an
  internal note and a parent reply, and confirmed the summary/history updated.
- Teacher: saw only the assigned complaint, confirmed internal notes and replies
  were both visible with no assignment form, and moved the complaint to
  `action_taken` then `resolved`.
- Suggestions: parent submitted a suggestion that stayed unpublished until
  moderation; admin enabled "Include unpublished", published it with a `planned`
  status and official response; parent then saw it and voted, with the vote
  button disappearing and counts updating. An anonymous suggestion displayed
  "Anonymous" to parents without leaking the author's name.

### Production smoke — 2026-12-09 (P1 Complaints & Suggestions)

- Production migration applied through `012` using the Supabase session-mode
  pooler; `alembic current` reports `012 (head)`, and `suggestions` now has
  `response`/`responded_at` plus `ix_suggestion_tenant_published`.
- Vercel production served the new frontend bundle (`index-C1cijmos.js`) on the
  production alias; the bundle contains the complaint/suggestion API paths and
  the Complaints/Suggestions screen controls.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `/api/v1/complaints` and `/api/v1/suggestions` return 401 without a token,
  confirming the new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production complaint/suggestion flows were not exercised to
  avoid altering the live school's data; the same flows are covered by backend
  tests and the local live UI QA pass.

## Validation record — 2026-12-09 (Admin User Lifecycle & CSV Import)

- Backend Python compilation: passed.
- Backend pytest: **60 tests passed** (57 existing + 3 user-management tests).
  The new tests cover admin-only listing/filters, account creation, name/role/
  status updates, immediate suspension, self role/status protection, non-admin
  denial, CSV import row results with duplicate handling, audit records and
  cross-tenant isolation.
- Frontend production build: passed with Vite; Users admin screen added.
- No schema migration is required; the feature uses existing `users`,
  `tenant_memberships`, `user_roles` and `audit_logs` tables, so the Alembic
  head remains `012`.

### Live UI QA — 2026-12-09 (admin user lifecycle, dummy local school)

The Users screen was exercised through the browser at a 611px mobile viewport
with no unexpected console errors:

- Admin: saw the existing accounts with role/status badges, created a new
  teacher account, edited it to the accountant role and suspended membership,
  confirmed the suspended account immediately received HTTP 403 on `/auth/me`,
  restored it with a confirmation prompt, and imported a two-row CSV where the
  new email was created and the duplicate email failed only that row.
- Teacher: received the administrator-only empty state with no user forms or
  account data.

### Production smoke — 2026-12-09 (Admin User Lifecycle & CSV Import)

- Vercel production served the new frontend bundle (`index-DCn8YWH_.js`) on the
  production alias; the bundle contains `/api/v1/users/import`, "School
  accounts", "Bulk CSV import", "Include inactive", "Create user" and the
  administrator-only empty-state copy.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/users`, `POST /api/v1/users/import` and
  `PATCH /api/v1/users/{id}` return 401 without a token, confirming the new
  routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- No migration was required: the feature reuses `users`, `tenant_memberships`,
  `user_roles` and `audit_logs`, so production remains at Alembic head `012`.
- Authenticated production account edits were not exercised to avoid altering
  the live school's data; the flows are covered by backend tests and the local
  live UI QA pass.

## Validation record — 2026-12-09 (Admin Audit Log)

- Backend Python compilation: passed.
- Backend pytest: **62 tests passed** (60 existing + 2 audit-log tests). The new
  tests cover admin-only listing/export, action/resource/date/text filters,
  pagination, metadata redaction for password/token/secret fields, tenant
  isolation, CSV headers/content and the `audit.exported` trail event.
- Frontend production build: passed with Vite; Audit Log screen added.
- No schema migration is required: the feature reads and appends to the existing
  `audit_logs` table, so the Alembic head remains `012`.

### Live UI QA — 2026-12-09 (audit log, dummy local school)

The Audit Log screen was exercised through the browser with no unexpected
console errors:

- Admin: saw the existing `user.updated`/`users.imported` events with actor,
  resource, IP and metadata, filtered to `user.updated` (2 matches), exported the
  filtered CSV and received `text/csv` with redacted metadata, and confirmed the
  export notice.
- Teacher: received the administrator-only empty state with no audit data or
  forms.

### Production smoke — 2026-12-09 (Admin Audit Log)

- Vercel production served the new frontend bundle (`index-Bkms_8sR.js`) on the
  production alias; the bundle contains `/api/v1/audit-logs`,
  `/api/v1/audit-logs/export`, "Audit trail", "Export CSV", "Matching events"
  and the administrator-only empty-state copy.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/audit-logs` and `GET /api/v1/audit-logs/export` return 401
  without a token, confirming the new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- No migration was required: the feature reads and appends to the existing
  `audit_logs` table, so production remains at Alembic head `012`.
- Authenticated production audit reads/exports were not exercised to avoid
  exporting live school data; the flows are covered by backend tests and the
  local live UI QA pass.

## Validation record — 2026-12-09 (Delegation Center)

- Backend Python compilation: passed.
- Backend pytest: **64 tests passed** (62 existing + 2 delegation tests). The new
  tests cover the permission catalogue, admin-only management, grantee
  visibility, real delegated `parents.create` access, duplicate/unknown/self/
  past-expiry/cross-tenant rejection, immediate revoke effect, expired-row
  filtering (including naive SQLite timestamps) and delegation audit records.
- Frontend production build: passed with Vite; Delegations screen added.
- Migration `013` adds `delegated_permissions.reason`; the Alembic head is `013`.
- Expiry handling was corrected so a stored naive `expires_at` is treated as UTC
  instead of remaining active forever.

### Live UI QA — 2026-12-09 (delegation center, dummy local school)

The Delegations screen was exercised through the browser with no unexpected
console errors:

- Admin: saw the 12-code permission catalogue and active school accounts,
  granted `parents.create` to an accountant with a reason and future expiry,
  saw the active card, then revoked it with a confirmation prompt and saw the
  revoked status and counters update.
- Grantee: saw only their own delegated permission and reason while active, and
  the permission disappeared (record retained as revoked) after the admin
  revoked it.

### Production smoke — 2026-12-09 (Delegation Center)

- Production migration `013` was applied through the Supabase session-mode
  pooler; `alembic_version` reports `013` and `delegated_permissions` now has
  the `reason` column.
- Vercel production served the new frontend bundle (`index-yKsIoQZE.js`) on the
  production alias; the bundle contains `/api/v1/delegations`,
  `/api/v1/delegations/me`, `/api/v1/access/permissions`, "Grant permission",
  "Active and past delegations" and "Your delegated permissions".
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/delegations`, `GET /api/v1/delegations/me` and
  `GET /api/v1/access/permissions` return 401 without a token, confirming the
  new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production grants/revocations were not exercised to avoid
  altering live school access; the flows are covered by backend tests and the
  local live UI QA pass.

## Validation record — 2026-12-09 (School Settings)

- Backend Python compilation: passed.
- Backend pytest: **66 tests passed** (64 existing + 2 school-settings tests).
  The new tests cover settings defaults and tenant isolation, admin/delegated
  update permissions with teacher denial, timezone and SLA validation, the
  future-attendance guard, complaint SLA/overdue calculation, the complaint
  rejection policy and `settings.updated` auditing.
- Frontend production build: passed with Vite; Settings screen and complaint
  overdue badges added.
- Migration `014` adds the `tenant_settings` table; the Alembic head is `014`.

### Live UI QA — 2026-12-09 (school settings, dummy local school)

The Settings screen was exercised through the browser with no unexpected
console errors:

- Admin: saw the default policy (UTC, English, 48-hour SLA, future attendance
  blocked, rejection allowed), saved Asia/Karachi, Urdu, a 72-hour SLA, future
  attendance allowed and rejection disabled, saw the summary and language
  switch update, and confirmed the values persisted after a reload.
- Complaints: with rejection disabled the "rejected" filter option disappeared,
  and a complaint backdated past the 72-hour SLA showed the overdue badge.
- Teacher: saw the policy and summary read-only, with every field disabled and
  no save button.

### Production smoke — 2026-12-09 (School Settings)

- Production migration `014` was applied through the Supabase session-mode
  pooler; `alembic_version` reports `014` and `tenant_settings` has all expected
  columns.
- Vercel production served the new frontend bundle (`index-ms89dOka.js`) on the
  production alias; the bundle contains `/api/v1/settings`, "How these rules are
  enforced", "Allow future-dated attendance", "Allow complaint rejection",
  "Complaint SLA" and the overdue badge.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET` and `PATCH /api/v1/settings` return 401 without a token, confirming the
  new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production settings changes were not exercised to avoid altering
  the live school's policy; the flows are covered by backend tests and the local
  live UI QA pass.

## Validation record — 2026-12-09 (Custom Roles & Permission Matrix)

- Backend Python compilation: passed.
- Backend pytest: **67 tests passed** (66 existing + 1 roles test). The new test
  covers admin-only role listing, the permission catalogue, custom role creation
  and validation, matrix updates, protected system roles, assignment/removal,
  effective access through a custom role, self/admin-role guards, tenant
  isolation and role audit records.
- Frontend production build: passed with Vite; Roles screen and permission
  matrix added.
- No schema migration is required: the feature uses the existing `roles`,
  `permissions`, `role_permissions` and `user_roles` tables, so the Alembic head
  remains `014`.

### Live UI QA — 2026-12-09 (roles, dummy local school)

The Roles screen was exercised through the browser with no unexpected console
errors:

- Admin: saw six system roles and the 12-code catalogue, created a custom role
  with `school.settings.update`, assigned it to an accountant, confirmed the
  assignment list and counts, saved a permission-matrix change, then removed the
  assignment and deleted the role.
- Effect: the accountant could PATCH `/api/v1/settings` while the custom role was
  assigned and received 403 immediately after removal.
- Teacher: saw the administrator-only empty state with no forms or role data.

### Production smoke — 2026-12-09 (Custom Roles & Permission Matrix)

- Vercel production served the new frontend bundle (`index-C5_Dk21J.js`) on the
  production alias; the bundle contains `/api/v1/roles`, "Permission matrix",
  "Create role", "Assign roles" and the administrator-only empty-state copy.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/roles` and `GET /api/v1/users/{id}/roles` return 401 without a
  token, confirming the new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- No migration was required: the feature uses the existing `roles`,
  `permissions`, `role_permissions` and `user_roles` tables, so production
  remains at Alembic head `014`.
- Authenticated production role changes were not exercised to avoid altering the
  live school's access model; the flows are covered by backend tests and the
  local live UI QA pass.

## Validation record — 2026-12-10 (Parent Feedback Surveys)

- Backend Python compilation: passed.
- Backend pytest: **69 tests passed** (67 existing + 2 feedback tests). The new
  tests cover manager-only survey creation and results, parent-only responses,
  one response per parent, open/closed visibility, anonymity locking after the
  first response, anonymous respondent hiding, duplicate rejection, audit
  behaviour and tenant isolation.
- Frontend production build: passed with Vite; Feedback screen added with
  manager survey management and parent response forms.
- Migration `015` adds `feedback_surveys` and `feedback_responses`; the local QA
  database was upgraded from `014` to `015` successfully.

### Live UI QA — 2026-12-10 (feedback, dummy local school)

The Feedback screen was exercised through the browser with no unexpected console
errors:

- Admin: saw the empty state, created an identified open survey, then saw its
  response count and average after a parent responded.
- Parent: saw only the open survey, submitted a 4/5 rating with a comment, and
  the form was replaced by the recorded response note.
- Manager results: showed the identified respondent name/email, rating, comment,
  distribution and submitted time.
- Anonymous: the admin created an anonymous open survey; the parent submitted a
  3/5 response and the manager results showed `Anonymous` with no respondent
  identity.
- Lifecycle: closing the anonymous survey updated the open/closed counts and
  removed it from the parent's visible survey list.
- Teacher: saw the read-only "Feedback surveys are for parents and school
  managers" empty state.
- Duplicate responses, anonymity locking and tenant isolation are covered by the
  backend tests.

### Production smoke — 2026-12-10 (Parent Feedback Surveys)

- Production migration `015` was applied through the Supabase pooler; the live
  `alembic_version` is `015`, and `feedback_surveys`/`feedback_responses` exist
  with the expected columns.
- Vercel production served the new frontend bundle (`index-Hm4dF4Vk.js`) on the
  production alias; the bundle contains `/api/v1/feedback/surveys`,
  "Create survey", "Anonymous responses", "Submit feedback" and the
  parent/manager empty-state copy.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/feedback/surveys` and
  `GET /api/v1/feedback/surveys/{id}/results` return 401 without a token,
  confirming the new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production surveys were not created to avoid adding live school
  data; the flows are covered by backend tests and the local live UI QA pass.

## Validation record — 2026-12-10 (Complaint Attachments)

- Backend Python compilation: passed.
- Backend pytest: **71 tests passed** (69 existing + 2 attachment tests). The new
  tests cover the signed upload/download flow, submitter/manager/assignee access,
  non-visible staff and cross-tenant denial, tampered/expired signatures,
  content/extension/size validation, attachment limits and audit records.
- Frontend production build: passed with Vite; an Attachments panel was added to
  complaint detail with upload, honest scan status, formatted size and download.
- Migration `016` adds `complaint_attachments`; the local QA database was upgraded
  from `015` to `016` successfully.

### Live UI QA — 2026-12-10 (complaint attachments, dummy local school)

The Complaints screen was exercised through the browser with no unexpected
console errors:

- Parent: signed in, submitted a facilities complaint, opened it and saw the
  empty Attachments panel with the configured limits.
- Parent: selected a small PDF, clicked "Upload attachment", and saw the success
  notice plus `qa-note.pdf` listed with `Not Scanned`, `application/pdf` and `77 B`.
- Parent: clicked Download; the signed request returned 200 and no console errors
  were recorded.
- Manager/assignee access, non-visible staff denial, expired/tampered signatures,
  limits and audit behaviour are covered by the backend tests.

### Production smoke — 2026-12-10 (Complaint Attachments)

- Production migration `016` was applied through the Supabase pooler; the live
  `alembic_version` is `016`, and `complaint_attachments` exists with the expected
  columns.
- Vercel production served the new frontend bundle (`index-B1JkWI2d.js`) on the
  production alias; the bundle contains `/api/v1/complaints`, "Attachments",
  "Upload attachment" and "Download".
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/complaints`, `GET .../attachments`, `POST .../attachments` and
  `GET .../attachments/{id}/download` return 401 without a token, confirming the
  new routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production attachments were not created to avoid adding live
  school data; the flows are covered by backend tests and the local live UI QA
  pass.

## Validation record — 2026-12-11 (Email Verification & Password Reset)

- Backend Python compilation: passed.
- Backend pytest: **74 tests passed** (71 existing + 3 auth-token tests). The new
  tests cover email verification request/confirm, generic unknown-account
  responses, mock email delivery, one-time code use, expiry, password strength,
  reset-triggered access-token revocation, reuse rejection and audit records.
- Frontend production build: passed with Vite; the login dialog now includes
  forgot-password and verify-email flows, and an unverified-email banner appears
  in the workspace.
- Migration `017` adds `users.email_verified`, `users.token_version` and
  `auth_tokens`; the local QA database was upgraded from `016` to `017`
  successfully.

### Live UI QA — 2026-12-11 (auth flows, dummy local school)

The auth flows were exercised through the browser with no unexpected console
errors:

- Admin: saw the "Your email is not verified yet" banner, opened Verify email,
  requested a development code, confirmed it, and the banner disappeared.
- Signed out state: opened Forgot password, requested a reset code for the QA
  parent account, set a new password, and signed in successfully with it.
- Session revocation: the parent's previous token was replaced by the new login;
  the admin token was restored afterwards for monitoring.
- Backend tests cover one-time use, expiry, unknown-account responses and
  reset-triggered token revocation.

### Production smoke — 2026-12-11 (Email Verification & Password Reset)

- Production migration `017` was applied through the Supabase pooler; the live
  `alembic_version` is `017`, `auth_tokens` exists, and `users` has
  `email_verified` and `token_version`.
- Vercel production served the new frontend bundle (`index-CJDDQnBh.js`); the
  bundle contains the password-reset and email-verification API paths plus
  "Forgot password?", "Send reset code", "Verify your email" and
  "Send verification code".
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- `GET /api/v1/auth/me` returns 401 without a token; a reset request for an
  unknown email returns `200 {"status":"accepted","delivery":"unavailable"}`
  without a development code, and bogus reset/verification confirms return 400.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.
- Authenticated production reset/verification emails were not triggered to avoid
  touching live accounts and because email delivery is not configured; the flows
  are covered by backend tests and the local live UI QA pass.

## Validation record — 2026-12-11 (Conversation Membership Lifecycle)

- Backend Python compilation: passed.
- Backend pytest: **76 tests passed** (74 existing + 2 chat-membership tests). The
  new tests cover creator-only additions, creator/admin removals, creator
  protection, removed-member access loss across lists/reads/writes, re-add
  reactivation, audit events and tenant isolation.
- Frontend production build: passed with Vite; the Chatboard now shows active
  members, add/remove controls for the creator/admin, and member names/roles.
- Migration `018` adds the conversation-membership lifecycle columns; the local
  QA database was upgraded from `017` to `018` successfully.

### Live UI QA — 2026-12-11 (chat membership, dummy local school)

The Chatboard was exercised through the browser with no unexpected console
errors:

- Admin: created "QA Membership Room", saw the creator listed with the owner
  role and an add-member picker.
- Admin: added QA Teacher, saw "2 active", sent a message, then removed QA
  Teacher and saw "1 active".
- Removed member: a direct API check with the teacher token returned 403 for both
  reading and sending messages after removal.
- Backend tests cover re-add reactivation, creator protection, audit records and
  tenant isolation.

### Production smoke — 2026-12-11 (Conversation Membership Lifecycle)

- Production migration `018` was applied through the Supabase pooler; the live
  `alembic_version` is `018`, and `conversation_members` has `role_in_group`,
  `added_by`, `joined_at`, `status`, `removed_at` and `removed_by`.
- Vercel production served the new frontend bundle (`index-MvE3bN6h.js`); the
  bundle contains `/chat/conversations`, `/members`, "Members",
  "Add a school member" and "Remove".
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- Conversation list, member-list and message routes return 401 without a token,
  confirming the updated routes are deployed and protected.
- `/api/docs`: 404; `/` served with the frontend CSP and HSTS.

## Validation record — 2026-12-11 (Realtime Chat Transport)

- Backend pytest: **80 tests passed** (76 existing + 4 WebSocket tests). The new
  tests cover member connect/send/broadcast, REST-post broadcast, invalid and
  revoked tokens, non-member and tenant-mismatch rejection, origin allow-listing,
  and removal mid-connection closing the socket before delivery.
- Frontend production build: passed with Vite.
- No schema change; the local QA database remains at Alembic `018 (head)`.

### Live UI QA — 2026-12-11 (WebSocket, dummy local school)

Local Vite was started with `VITE_WS_URL=ws://127.0.0.1:8000` and the backend at
`127.0.0.1:8000`:

- Admin and QA Teacher both showed **Live** in the open "QA Membership Room".
- Admin sent a message over the socket and the teacher tab received it while
  polling was disabled; the teacher replied and the admin tab received it.
- Admin removed QA Teacher while both sockets were connected: the teacher socket
  closed with `4403`, the UI showed "You no longer have access to this
  conversation.", switched to Polling, and the next admin message was **not**
  delivered to the removed member.
- Re-adding QA Teacher restored the active membership.

### Production smoke — 2026-12-11 (Realtime Chat Transport)

- The Git push to `main` produced a new Vercel production deployment; the served
  bundle is `index-f0FGI1mJ.js`.
- `VITE_WS_URL` is unset in production, so Vite constant-folds the WebSocket
  branch out and the shipped bundle uses the honest 5-second REST polling
  fallback. The bundle contains `/chat/conversations`, the composer fallback
  (`readyState===WebSocket.OPEN`) and the "Polling" label.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200.
- Conversation list and message routes return 401 without a token; a plain HTTP
  GET to the WebSocket path returns 404 (Vercel serverless does not accept
  long-lived WebSocket upgrades).
- `/api/docs`: 404; `/` is served with the frontend CSP and HSTS.
- No claim is made that production currently delivers realtime messages: the
  WebSocket transport is available for a self-hosted API origin, while Vercel
  production stays on polling.

## Honest remaining limitations

The project contains working MVP foundations and first-stage domain APIs, but it is not complete against all acceptance criteria. Remaining work includes:
- complete role dashboards and Urdu translation of the remaining module bodies (navigation, dashboard, auth, settings, students, announcements, attendance and chatboard are bilingual);
- complaint attachment overdue/escalation tracking (private storage, signed downloads, malware scanning, assignment/status history and internal notes are implemented);
- Multi-instance realtime operations (the optional Redis backplane is implemented, but production has no `REDIS_URL`, so it runs single-instance in-process; Vercel uses REST polling) and shared pub/sub for other workloads (for example queues and cache) for horizontal scaling;
- CSV imports for academic data (campuses, sessions, classes and enrollments are implemented) and per-class enforcement of attendance/homework/exam permissions (teacher assignments and workspace are implemented, but those other modules still use role-level staff access);
- complete attendance corrections and notification idempotency (in-app delivery, provider adapters, retry worker and backoff are implemented; configured provider credentials and non-email recipient directories remain);
- AI adapter, review workflow and safeguards (provider disabled/mock and human review implemented; real provider configuration and exam-result-based subject trends remain);
- secure HttpOnly cookie authentication or refresh-token rotation;
- upload malware scanning (private storage and signed URLs are implemented);
- MFA and cookie-based session hardening (email verification, password reset, rate limits and reset-triggered session revocation are implemented);
- comprehensive 16-case backend/frontend test suite;
- Docker live health checks and restore rehearsal.

## Validation record — 2026-12-11 (Notification Delivery Retry Worker)

- Backend pytest: **85 tests passed** (80 existing + 5 retry tests). The new
  tests cover single-send claiming, duplicate-run rejection, exponential backoff
  with a cap, `next_attempt_at` gating, attempt limits, stale `processing` lock
  recovery, and the token-guarded internal dispatch endpoint (`404` unset token,
  `401` missing/wrong token, cross-tenant drain).
- Migration `019` adds `notification_deliveries.next_attempt_at` plus its index;
  the local QA database was upgraded from `018` to `019` successfully.
- Local internal endpoint QA: no token → 401, wrong token → 401, correct
  `X-Internal-Token` → 200 with provider/result JSON; the
  `python -m app.modules.notification_worker --once` CLI printed the same result
  shape.
- No default behaviour change: with `NOTIFICATION_PROVIDER=disabled` no delivery
  rows are created and the in-app notification centre is unaffected.

### Production smoke — 2026-12-11 (Notification Delivery Retry Worker)

- Production migration `019` was applied through the Supabase pooler; the live
  `alembic_version` is `019`, and `notification_deliveries` has
  `next_attempt_at` plus `ix_notification_deliveries_next_attempt_at`.
- The Git push to `main` auto-deployed the new backend.
- `POST /api/v1/internal/notifications/dispatch` returns `404` because
  `NOTIFICATION_WORKER_TOKEN` is unset in production (the route stays hidden).
- `/api/v1/notifications/deliveries/dispatch` and
  `/api/v1/notifications/delivery/status` return `401` without a token.
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200; `/api/docs`: 404.
- External delivery remains disabled in production; enabling it requires a
  provider, a worker token and either the self-hosted CLI or a cron job.

## Validation record — 2026-12-11 (Urdu/RTL localization)

- `npm run check:i18n`: **140 static `t()` literals, 0 missing Urdu entries**.
  The check fails CI when a static UI string has no Urdu translation; dynamic
  calls such as `t(active)`, `t(name)` or `t(me?.role)` intentionally fall back
  to English.
- `npm run build`: production build passes.
- Local browser QA against the Vite dev server:
  - the language toggle switches the navigation, dashboard, settings,
    announcements, chatboard and sign-in dialog between English and Urdu;
  - `document.documentElement.lang`/`dir` switch between `en`/`ltr` and
    `ur`/`rtl`, and the `.app` root receives the `rtl` class;
  - the chosen language persists in `localStorage` (`us_lang`) across reloads,
    and the school `default_language` applies only when the user has not chosen;
  - zero console errors during the EN↔UR toggle and screen traversal.
- Known limitation: the module bodies listed above still render English labels;
  only the covered screens are fully bilingual.

## Validation record — 2026-12-11 (Attachment Malware Scanning)

- Backend pytest: **95 tests passed** (85 existing + 10 scanning tests). New
  tests cover the disabled default, clean scans (engine and timestamp recorded,
  download allowed), infected-upload rejection with an audit event and no stored
  row, fail-closed scanner errors (`503`), fail-open errors (`error` status,
  download then blocked once fail-closed is restored), re-scan quarantine of a
  stored file with the `complaint.attachment_quarantined` audit event, rescan
  permissions/tenant isolation and disabled-scanner rejection, provider factory
  selection, and the clamd `zINSTREAM` wire protocol against a fake daemon for
  both `OK` and `FOUND` verdicts.
- Migration `020` adds `scan_engine`, `scan_detail` and `scanned_at` to
  `complaint_attachments`; the local QA database was upgraded from `019` to
  `020` successfully.
- Local end-to-end smoke with `ATTACHMENT_SCAN_PROVIDER=mock`:
  `GET /api/v1/attachments/scanning-status` → `available: true`;
  a clean PDF upload → `200` with `scan_status: clean` and `scan_engine: mock`;
  an EICAR-marked PDF → `422 "Attachment failed malware scanning"` with no row
  stored; the clean file downloaded (`200`); re-scan returned `clean`; the
  rejection audit entry existed.
- Local browser QA on the Complaints screen: the attachment badge shows
  `Clean` with the engine, the `Scan` action reports "Attachment scanned." and
  the privacy note switches from "no malware scanner is configured" to
  "uploads are scanned for malware with mock and infected files are rejected."
  Zero console errors.
- No default behaviour change: with `ATTACHMENT_SCAN_PROVIDER=disabled` uploads
  keep `scan_status: not_scanned`, no network call is made and downloads behave
  exactly as before.

### Production smoke — 2026-12-12 (Attachment Malware Scanning)

- Production migration `020` was applied through the Supabase session-mode
  pooler; `alembic_version` is `020` and `complaint_attachments` has
  `scan_engine`, `scan_detail` and `scanned_at`.
- The Git push to `main` auto-deployed the new backend and frontend
  (`index-Sv4xoRSS.js`).
- `/api/v1/health`: 200; `/api/v1/health/ready`: 200; `/api/docs`: 404.
- `/api/v1/attachments/scanning-status` returns `401` without a token, confirming
  the protected route is deployed.
- Scanning remains disabled in production (no `ATTACHMENT_SCAN_*` variables are
  set), so uploads keep the historical `not_scanned` behaviour; enabling it
  requires a clamd endpoint and the deployment variables above.

## Validation record — 2026-12-12 (Multi-instance chat backplane)

- Backend pytest: **102 tests passed** (95 existing + 7 backplane tests). New
  tests cover the disabled no-op default, `REDIS_URL` factory selection, two
  independent instances receiving the same published frame, publish-failure
  reporting, handler delivery through a real WebSocket, local fallback when
  publishing fails, and a removed member being closed with `4403` on every
  instance while the remaining member keeps receiving messages.
- Lifespan wiring replaced the deprecated `on_event` startup/shutdown hooks, so
  the suite runs without FastAPI deprecation warnings.
- No default behaviour change: with `REDIS_URL` unset the backplane is a no-op,
  `_chat_broadcast` performs the existing in-process delivery (duplicate frames
  are only suppressed when a publish succeeds), and no Redis connection is
  opened.
- Known limitation: the publish path is best-effort. A publish that succeeds on
  Redis but is lost before delivery (for example a subscriber reconnecting) is
  not replayed; clients recover through the existing REST polling fallback and
  conversation history.

### Production smoke — 2026-12-12 (Multi-instance chat backplane)

- The Git push to `main` auto-deployed the backend; `/api/v1/health` and
  `/api/v1/health/ready` return `200` and `/api/docs` returns `404`.
- Production has no `REDIS_URL`, so the backplane is the no-op default and the
  API keeps the existing in-process behaviour; the frontend bundle is unchanged
  (`index-Sv4xoRSS.js`) because this change is backend-only.
- Enabling multi-instance fan-out requires a Redis URL on every self-hosted API
  instance (`REDIS_URL`); Vercel serverless continues to use REST polling and
  does not host long-lived WebSockets.

## Validation record — 2026-12-12 (Role-based dashboards & navigation)

- Backend pytest: **108 tests passed** (102 existing + 6 role-dashboard tests in
  `backend/tests/test_dashboard.py`). New tests cover administrator school
  totals, teacher assigned-class scoping, parent verified linked children,
  student own attendance/homework/exams, accountant finance focus, and the
  authentication plus cross-tenant `X-Tenant-Id` rejection path.
- `GET /api/v1/dashboard` is read-only and adds no tables or migrations. It
  returns `role`, `generated_at`, `cards` and `panels`; card keys and panel sets
  differ per role, and every value is derived from tenant-scoped rows already
  readable through the module APIs.
- Frontend `npm run check:i18n`: **143 static literals, 0 missing Urdu
  entries**; `npm run build` passed with Vite.
- Live UI QA against the local QA database: the administrator Overview rendered
  real cards (`students_total=2`, `teachers_total=2`, `attendance_rate=0.0`,
  `fees_collected=1000` of `3000` invoiced, `open_complaints=4`,
  `unread_notifications=2`) and populated students/complaints/announcements
  panels with API-backed rows; clicking a card opened its module (`Students`).
- Role QA: the teacher account showed only permitted navigation (no Users,
  Audit Log, Delegations, Roles, Guardians, Teachers or Finance), teacher cards
  scoped to one assigned class and two students, and the signed-out Overview
  showed the role-dashboard preview. The Urdu toggle translated card labels,
  hints and panel titles and switched the document to RTL.
- Browser console reported **0 errors or warnings** across these views.
- Local QA used the running Docker Redis container for the backplane smoke and
  the QA SQLite database; a stale backend process on port 8000 was restarted so
  the new endpoint was actually served.
- Known limitation: dashboard data refreshes on view entry and on the explicit
  retry action; there are no customisable widgets, saved layouts or background
  auto-refresh yet.

### Production smoke — 2026-12-13 (Role-based dashboards & navigation)

- The Git push to `main` (`a465113`) auto-deployed both Vercel projects.
  `/api/v1/health` and `/api/v1/health/ready` return `200`, `/api/docs` returns
  `404`, and an unauthenticated `GET /api/v1/dashboard` returns `401`, proving
  the new route is live and protected.
- The production frontend now serves bundle `index-BTSkIYLy.js` (previously
  `index-Sv4xoRSS.js`); the role-filtered sidebar, dashboard cards/panels,
  quick action and Urdu dashboard strings are included.
- No new environment variables are required: dashboards read existing
  tenant-scoped tables. Production still has no `REDIS_URL` or malware-scan
  provider, so those features retain their documented defaults.
- A signed-in production walkthrough was not run because no production QA
  credentials are stored; the equivalent role flows were validated locally
  against the QA database and are covered by the six dashboard tests.



## Validation record — 2026-12-13 (Permission-controlled chat-to-action & assistant)

- Backend pytest: **115 tests passed** (108 existing + 7 assistant tests in
  `backend/tests/test_assistant_actions.py`). New tests cover the disabled
  provider returning `503` without creating a proposal, structured
  announcement approval creating a draft with no notification fan-out, teacher
  denial for announcements plus an approved meeting slot, complaint assignment
  with history and notification, rejection-requires-a-reason and the
  post-rejection `409` guard, mock natural-language parsing, and cross-tenant
  proposal isolation.
- Migration `021` adds the `assistant_action_proposals` table and its indexes.
  The local QA database was upgraded from `020` to `021` and the table,
  columns and indexes were verified directly.
- API smoke (mock provider): a structured announcement proposal was created as
  `pending_approval`, approved to `executed`, and produced a school-wide
  announcement with `status=draft` (never published). A mock natural-language
  instruction parsed into a pending announcement, rejecting without a reason
  returned `422`, rejecting with a reason returned `rejected`, and the tenant
  proposal list showed both rows.
- Frontend `npm run check:i18n` passed with **0 missing Urdu entries**;
  `npm run build` passed with Vite.
- Live UI QA against the local QA database with the mock provider: the
  administrator Assistant screen created a structured announcement proposal,
  approved it (`Action executed.`, then `Executed` with
  `status=draft` result), rejected a second proposal with a reason
  (`Proposal rejected.`), and created a pending proposal through the
  natural-language box. Status pills render `Pending approval`, `Executed`,
  `Rejected` and `Failed` labels. The teacher account saw only the
  `Meeting slot` action, created and approved a slot (`status=available`), and
  could not see or approve another tenant's proposals. The Urdu toggle
  translated the assistant screen and switched the document to RTL.
- Browser console reported **0 errors** across these views.
- Known limitation: the AI adapter is `disabled` by default in production, so
  natural-language instructions return `503` there until a provider and key are
  configured; structured proposals plus human approval work without any
  provider. Assistant action coverage is intentionally narrow (announcement
  draft, complaint assignment, meeting slot) and no action executes
  autonomously.

### Production smoke — 2026-12-13 (Permission-controlled chat-to-action & assistant)

- The Git push to `main` (`e8f8cef`) auto-deployed both Vercel projects.
  `/api/v1/health` and `/api/v1/health/ready` return `200` (database `ok`),
  `/api/docs` returns `404`, and an unauthenticated
  `GET /api/v1/assistant/actions` returns `401`, proving the new route is live
  and protected.
- Production migration `021` was applied through the Supabase session-mode
  pooler; `alembic_version` is `021` and `assistant_action_proposals` has all
  20 expected columns plus its six indexes.
- The production frontend now serves bundle `index-CEQHlEws.js` (previously
  `index-BTSkIYLy.js`); the Assistant navigation entry, structured forms,
  proposal list and Urdu RTL strings are included.
- Production keeps `AI_PROVIDER=disabled` (the default): the natural-language
  assistant box is hidden and instructions would return `503` until an
  administrator configures a provider and key. Structured proposals plus human
  approval work with no provider, and no action executes without approval.
- A signed-in production walkthrough was not run because no production QA
  credentials are stored; the equivalent admin and teacher flows were validated
  locally against the QA database and are covered by the seven assistant tests.

## Validation record — 2026-12-13 (SaaS plans and billing)

- Backend pytest: **126 tests passed** (115 existing + 11 billing tests in
  `backend/tests/test_billing.py`). The new tests cover the free-plan fallback
  and seeded catalogue, billing-role denial, platform-admin-only control plane,
  subscription assignment with a single row and event, student/staff limit
  `402`s, enforcement-off bypass, invoice create/mark-paid/void with tenant
  scoping, checkout `503` when disabled and deterministic `mock` behaviour that
  leaves the plan unchanged, platform usage/remaining reporting, and the
  no-self-upgrade guard.
- Migration `022` adds `subscription_plans`, `tenant_subscriptions`,
  `billing_invoices` and `billing_events`, and seeds `free` (100 students/15
  staff), `starter` (500/60) and `growth` (2000/250). The local QA database was
  upgraded from `021` to `022`; `alembic_version`, all four tables and the
  seeded plan rows were verified directly.
- API smoke against the local QA database with `BILLING_PROVIDER=disabled` and
  `PLATFORM_ADMIN_EMAILS=qa.admin@example.com`: `/auth/me` reported
  `is_platform_admin=true`; the tenant view returned the free plan with live
  usage and `Enforced`; the plan catalogue returned `free`/`starter`/`growth`;
  checkout returned `503`; the teacher token received `403` on billing; a
  platform subscription assignment switched the tenant to `starter`; a manual
  invoice was created (`INV-202612-...`), listed only for its tenant and marked
  `paid`; the platform invoice list showed it; and the plan was reverted to
  `free`.
- Frontend `npm run check:i18n` passed with **0 missing Urdu entries**;
  `npm run build` passed with Vite.
- Live UI QA against the local QA database: the administrator Billing screen
  showed the free plan, `2 / 100` students, `4 / 15` staff, `Enforced`, the
  disabled-provider explanation, all three plans and the paid invoice. The
  Platform navigation entry appeared only for the allow-listed administrator;
  assigning `starter` updated the tenant row and remaining counts
  (`498 / 56`), a manual invoice created from the form was marked paid, and the
  plan was reverted to `free`. A teacher session showed neither Billing nor
  Platform, and Urdu/RTL translated both navigation labels and screens
  (`rtl: true`). Browser console reported **0 errors**.
- Known limitations: no real payment provider, webhooks, renewals, proration,
  tax, dunning or receipts; checkout is `503` by default and `mock` never
  changes a subscription; enforcement covers student and staff counts only;
  platform administrators are bootstrapped from `PLATFORM_ADMIN_EMAILS`, not a
  dedicated platform-user record.

### Production smoke — 2026-12-13 (SaaS plans and billing)

- The Git push to `main` (`e17a8cc`) auto-deployed both Vercel projects.
  `/api/v1/health` and `/api/v1/health/ready` return `200` (database `ok`),
  `/api/docs` returns `404`, and unauthenticated `GET /api/v1/billing/plan`
  and `GET /api/v1/platform/tenants` both return `401`, proving the new routes
  are live and protected.
- Production migration `022` was applied through the Supabase session-mode
  pooler; `alembic_version` is `022`, all four billing tables and their indexes
  exist, and `subscription_plans` contains `free` (100/15), `starter` (500/60)
  and `growth` (2000/250).
- The production frontend now serves bundle `index-tfKWMn-4.js`; the Billing
  navigation entry and screens are included. Platform stays hidden until
  `PLATFORM_ADMIN_EMAILS` is configured, and the production database currently
  has no tenants/students/staff, so enabling plan enforcement is safe.
- Production keeps `BILLING_PROVIDER=disabled`: checkout returns `503` and no
  payment is taken. Plan changes remain a platform-administrator action through
  the environment allow-list.
- A signed-in production walkthrough was not run because no production QA
  credentials are stored; the equivalent administrator, platform and teacher
  flows were validated locally against the QA database and are covered by the
  eleven billing tests.

## Validation record — 2026-12-13 (Self-hosted installer and update channel)

- Backend pytest: **133 tests passed** (126 existing + 7 self-host tests in
  `backend/tests/test_selfhost.py`). The new tests cover the authenticated
  `/system/version` response (installed version, revision, environment, no
  secret fields), `403` for a teacher and `200` for a school administrator on
  `/system/doctor` and `/system/updates`, the honest `configured: false` state
  when `UPDATE_MANIFEST_URL` is unset, a mocked manifest reporting
  `latest_version`/`update_available`/migrations, rejection of invalid
  versions, path-like migration labels, non-http download URLs and malformed
  sha256 values, and semver ordering including prerelease and the
  `min_supported_version` block.
- No migration was added: the installed version comes from the new root
  `VERSION` file (`0.2.0`), the production image copies it next to the Alembic
  files, and `/system/version` reports the existing `022` revision.
- Local API smoke against the QA database: authenticated
  `GET /api/v1/system/version` returned `0.2.0` with `migration_revision: 022`;
  `/system/doctor` returned `status: ok` with checks for database, revision,
  JWT secret length, environment, update channel and database backend;
  `/system/updates` returned `configured: false` without a manifest URL; the
  same route without a token returned `401`.
- CLI smoke with `PYTHONPATH=backend`: `python -m app.cli.selfhost version`
  printed version `0.2.0` and revision `022`; `doctor` printed the same checks
  and exited `0`; `update-check` printed `configured: false` and exited `0`.
  `scripts/selfhost/update.py --dry-run` reported the unconfigured channel
  without changing files, and `scripts/selfhost/install.py --dry-run
  --skip-start` reused the existing `.env` instead of rewriting it.
- `frontend` `npm run check:i18n` passed with **0 missing Urdu entries** and
  `npm run build` passed. This slice adds no new UI screen.
- Production compose stack validation: `docker compose -f
  docker-compose.selfhost.yml build` built both the backend image (Python 3.12,
  requirements, Alembic files and `/app/VERSION`) and the staged frontend image
  (Vite production bundle served by nginx). The stack was started on
  `HTTP_PORT=8090`: PostgreSQL and Redis became healthy, the backend healthcheck
  passed, nginx served `/` (`200`) and proxied `GET /api/v1/health` to the API
  (`200`, `{"status":"ok"}`). With an empty PostgreSQL database,
  `python -m app.cli.selfhost upgrade --yes` inside the container applied
  migrations `001`→`022`, and the image CLI reported version `0.2.0`,
  `environment: production` and revision `022`. Unauthenticated
  `/api/v1/system/version` and `/api/v1/system/doctor` through nginx returned
  `401`. The test stack was stopped afterwards.
- Known limitations: the manifest is not signed, automatic rollout/rollback and
  registry digest verification are not implemented, and TLS termination must be
  supplied by an operator-managed reverse proxy in front of the stack.

### Production smoke — 2026-12-14 (Self-hosted installer and update channel)

- The push `ce9bce5` auto-deployed the Git-connected Vercel projects.
  `/api/v1/health` and `/api/v1/health/ready` return `200`, `/api/docs` returns
  `404`, and the new unauthenticated routes `GET /api/v1/system/version`,
  `/api/v1/system/doctor` and `/api/v1/system/updates` all return `401`, proving
  they are live and protected. Existing `/api/v1/billing/plan` and
  `/api/v1/platform/tenants` still return `401`, and the frontend returns `200`.
- No database migration was required by this slice; production remains at
  revision `022`. The production bundle is unchanged (`index-tfKWMn-4.js`)
  because this slice adds operator/API plumbing and no screen.
- Production does not set `UPDATE_MANIFEST_URL`, so an authenticated
  administrator sees the honest `configured: false` response instead of a fake
  update. The SaaS deployment is unaffected by the self-hosted compose stack,
  which is not used by Vercel.

## Validation record — 2026-12-14 (Advanced analytics, observability and enterprise controls)

- Backend pytest: **142 tests passed** (133 existing + 9 analytics/observability
  tests in `backend/tests/test_analytics.py`). The new tests cover authentication
  and teacher denial, real aggregate values (students, attendance rate/series,
  per-currency invoiced/collected/outstanding, complaint open/overdue/created/
  resolved with the tenant SLA, homework, messages and enrollments), `days=1`
  versus `days=30` event filtering, cross-tenant isolation, `1..365` query
  validation, metrics authentication and role checks, the snapshot shape,
  route-template labels (raw tenant ids never appear) and the absence of the JWT
  secret or bearer values in the response.
- Local API smoke on the QA database: `/api/v1/analytics/overview` and
  `/api/v1/system/metrics` return `401` without a token; an authenticated school
  administrator receives real tenant aggregates and a metrics snapshot with
  route labels such as `GET /api/v1/analytics/overview`.
- `frontend` `npm run check:i18n` passed with **0 missing Urdu entries** and
  `npm run build` passed. The new Analytics nav is limited to
  `school_admin`/`principal`/`accountant`; teacher, parent and student do not see
  it.
- No database migration was added. Aggregates read existing tables and the
  metrics registry keeps everything in process memory.
- Known limitations: metrics are per-process and reset on restart, latency
  percentiles cover only the most recent 2,048 requests, multi-instance
  deployments must aggregate snapshots externally, and SSO/SCIM/IP allow-listing
  and automated retention remain out of scope as documented above.

### Production smoke — 2026-12-14 (Advanced analytics, observability and enterprise controls)

- The push `c9459b5` auto-deployed the Git-connected Vercel projects. The
  frontend serves the new bundle `assets/index-F7QyEt-k.js`, and the Analytics
  navigation entry renders in the signed-out shell with a clean console.
- `/api/v1/health` and `/api/v1/health/ready` return `200`, `/api/docs` returns
  `404`, and both new routes are live and protected without a token:
  `GET /api/v1/analytics/overview` and `GET /api/v1/system/metrics` return `401`.
  The existing `/api/v1/system/version`, `/api/v1/system/doctor`,
  `/api/v1/billing/plan` and `/api/v1/platform/tenants` still return `401`.
- Production carried no database migration for this slice and remains at
  revision `022`. Production has a single tenant with no analytics activity, so
  authenticated production screens show honest empty/zero states rather than
  demo data; the full aggregate path was exercised against the local QA database
  where real students, attendance, invoices, complaints, homework and messages
  exist.

### Validation record - 2026-12-15 (Installable PWA)

- `frontend` `npm run check:i18n` passed with **0 missing Urdu entries** and
  `npm run build` passed. `frontend/dist` contains `manifest.webmanifest`,
  `sw.js`, `icons/` (192, 512, maskable 512 and apple-touch) and the current
  hashed bundle; no PWA code is generated at runtime.
- Icons are generated once by a Pillow script kept outside the repository, so no
  image library is added to the frontend or backend dependencies.
- Preview QA on `http://127.0.0.1:4173/` (production build, Vite preview): the
  page links `/manifest.webmanifest` and `/icons/icon-192.png`, the worker
  registers only in the production build, reaches `activated` at scope `/`, and
  the `unified-school-shell-v2` cache contains `/`, the manifest, the three
  icons and the hashed `assets/index-*.js`/`*.css` files referenced by the cached
  shell. No `/api/*` entry is cached.
- Offline QA: after stopping the preview server, navigating to `127.0.0.1:4173`
  served the cached shell (`200`), the hashed script and stylesheet loaded from
  the worker cache instead of the network, the signed-out app shell rendered, and
  the console had **0 errors**. API requests were not served from the cache.
- A real defect was found and fixed during this QA: preview/hosting responses
  carry `Vary: Origin`, while module scripts are fetched in CORS mode with an
  `Origin` header, so `caches.match(request)` missed. The worker now matches with
  `ignoreVary` and rebuilds cached responses with a reduced header set, which also
  drops `Content-Encoding` metadata for decoded bodies. Navigation fallback was
  additionally extended to hosting/edge `5xx` responses and the missing-asset
  path now returns `504` instead of an undefined response.
- Headers: `vercel.json` serves `/sw.js` with `Cache-Control: public, max-age=0,
  must-revalidate` and `Service-Worker-Allowed: /`, and the manifest as
  `application/manifest+json`; `frontend/nginx.conf` mirrors this with
  exact-match locations and `expires` so inherited security headers stay intact.
- No backend change and no database migration were added for this slice.

### Production smoke - 2026-12-15 (Installable PWA)

- The push `f38035a` auto-deployed the Git-connected Vercel frontend. The
  production document now references `assets/index--Fkrub0X.js`, plus
  `rel="manifest"`, the 192px icon and the apple-touch icon, and carries the
  updated theme colour and description.
- `/manifest.webmanifest` returns `200` as
  `application/manifest+json; charset=utf-8` with a valid name, standalone
  display and three icons; `/sw.js` returns `200` as
  `application/javascript; charset=utf-8` with
  `Cache-Control: public, max-age=0, must-revalidate` and
  `Service-Worker-Allowed: /`.
- All four icons (`icon-192`, `icon-512`, `maskable-512`,
  `apple-touch-icon`) return `200 image/png`.
- In the production browser tab the worker installs, activates at site scope,
  controls the page and precaches `/`, the manifest, the icons and the current
  hashed JS/CSS into `unified-school-shell-v2`. A reload is served through the
  active worker with the signed-out shell rendered and **0 console errors**.
- `GET /api/v1/health` still returns `200`, and protected API routes such as
  `/api/v1/analytics/overview` still return `401` without a token; the worker
  never caches API traffic. No backend deploy or database migration was needed.

### Validation record - 2026-12-15 (Enterprise access control: IP allow-list)

- Backend pytest: **148 tests passed** (142 existing + 6 in
  `backend/tests/test_ip_allowlist.py`). The new tests cover default-off
  behaviour, administrator-only read/update (`403` for teachers), canonical
  IPv4/IPv6/CIDR storage and deduplication, invalid entries and the 100-entry
  cap, the enabling guard that requires the caller's current address, enforcement
  (`403`) for addresses outside the list, blocked callers being unable to read or
  disable the policy, tenant isolation, audit rows, the WebSocket helper (peer
  address, trusted forwarded address, IPv6 miss), and the pre-migration
  compatibility path (`available: false`, settings still `200`, update `503`,
  no insert of the missing columns).
- Alembic head is `023`; `023_tenant_ip_allowlist` adds
  `ip_allowlist_enabled`/`ip_allowlist_json` and was applied to the local QA
  database. The migration and model use the same defaults, so existing rows stay
  disabled with an empty list.
- Deploy safety before the migration: the API keeps serving a database at
  revision `022`. The columns are ORM-deferred and created with server defaults,
  so the plain `tenant_settings` insert no longer writes the missing columns
  (`GET /settings` still works for a tenant without a settings row), enforcement
  treats a missing schema as "no policy", `GET
  /api/v1/security/ip-allowlist` returns `200` with `available: false`, and `PUT`
  returns `503` naming migration `023`. The Settings panel disables the form and
  shows the same message until the migration is applied.
- Local API QA on the QA tenant with `TRUST_PROXY_HEADERS=true`: default GET
  returns disabled with `client_ip` `127.0.0.1`; a teacher gets `403`; enabling
  with `127.0.0.1` succeeds and stores `127.0.0.1/32`; `/settings` succeeds from
  the allowed peer and returns the allow-list `403` for `X-Forwarded-For:
  192.0.2.44`; the blocked address cannot read or disable the policy; enabling
  with a list that omits the caller returns `422` naming the address; disabling
  restores the blocked address immediately. Two audit rows record the enabled
  flag and caller address.
- Frontend: `npm run check:i18n` passed with 296 static literals and **0 missing
  Urdu entries**; `npm run build` passed. In the local UI the Settings panel shows
  the toggle, entries, `Your current IP: 127.0.0.1` and `Allowed` state; saving
  shows a success notice, the enabling guard surfaces the API `422` as an alert,
  disabling persists, the panel translates to Urdu with RTL, and the console has
  no application errors.
- Known limitations: sign-in itself is not blocked (the policy is tenant data and
  is enforced after authentication), a blocked administrator needs a database
  edit or an allowed address to recover, and the allow-list is checked per
  request with one indexed settings lookup (no caching). At the time of this
  validation run production Supabase reported revision `022`; the feature stays
  `available: false` until migration `023` is applied there (commands in
  `docs/DEPLOYMENT.md`). Later correction: production revision was manually
  verified as `025` (head) on 2026-12-17 after a manual `pg_dump` of the public
  schema, and migrations `024` and `025` were applied via the Supabase session
  pooler (see the 2026-12-18 smoke entry).

### Validation record - 2026-12-17 (Enterprise identity: OIDC SSO)

- Backend pytest: **154 tests passed** (148 existing + 6 in
  `backend/tests/test_sso.py`). The new tests cover default configuration and
  administrator-only access (`403` for teachers), validation of issuer/domains/
  secret/role (including `school_admin` rejection and mock/http rejection in
  production), encrypted secret storage without secret leakage, tenant
  isolation, the mock-provider end-to-end flow (start → callback → exchange →
  `/auth/me`, single-use state and exchange-code replay rejection, JIT
  provisioning and audit rows), domain rejection, JIT-off rejection for unknown
  users, inactive-membership rejection, existing-member sign-in, real OIDC ID
  token validation (signature/JWKS, `iss`, `aud`, `exp`, `nonce`, `alg: none`,
  bad signature, unverified/missing email) and the pre-migration compatibility
  path (`available: false`, update/start `503` naming migration `024`).
- Alembic head is `024`; `024_tenant_oidc_sso` adds `tenant_sso_configs`,
  `sso_login_states` and `sso_exchange_codes` idempotently and was applied to
  the local QA database.
- Local API QA on the QA tenant: admin GET returns `available: true`,
  `enabled: false`; teacher GET is `403`; enabling the mock provider with
  domain `example.com` succeeds; public info reports enabled; start returns the
  callback URL; the callback redirects to the frontend with `sso_code`; exchange
  returns a JWT; `/auth/me` shows the provisioned `teacher` membership and
  verified email; replaying the exchange code returns `400`; an outside domain
  redirects with `sso_error=domain_not_allowed`; disabling SSO makes start
  return `404`.
- Frontend: `npm run check:i18n` passed with 321 static literals and **0 missing
  Urdu entries** (46 new entries including SSO error messages and role labels);
  `npm run build` passed. Local browser QA: the Settings SSO panel renders the
  form, callback URL and mock hint; saving shows the success notice with no
  alert; the login modal shows the school-slug SSO entry; continuing with SSO
  navigates through the API callback and back to the frontend, exchanges the
  code, signs in as the provisioned teacher and renders with **0 console
  errors**; the `sso_code` query parameter is removed from the URL.
- Known limitations: the mock provider is available only outside production;
  SAML is not implemented; a real identity provider still needs to be configured
  by the school. At the time of this validation run production Supabase reported
  revision `022`; later correction: production revision was manually verified as
  `025` (head) on 2026-12-17 after a manual `pg_dump` of the public schema, and
  migrations `024` and `025` were applied via the Supabase session pooler (see
  the 2026-12-18 smoke entry).

### Production smoke - 2026-12-17 (OIDC SSO)

- The push `3caf7d4` auto-deployed the Git-connected Vercel frontend, which now
  serves bundle `assets/index-23g8Iise.js`; the bundle contains the SSO login
  entry, Settings SSO panel and `/auth/sso/exchange` call.
- The API project serves the new routes: unauthenticated
  `GET /api/v1/security/sso` returns `401` (not `404`), `GET
  /api/v1/auth/sso/some-school` returns `404` (school not found, not `500`),
  `/api/v1/security/ip-allowlist` and `/api/v1/settings` still return `401`,
  and `/api/v1/health` returns `200`.
- At the time of these checks the production database reported revision `022`,
  so the compatibility path was active there: the SSO config reported
  `available: false` and updates/start returned `503` naming migration `024`
  until migrations `023` and `024` were applied in Supabase. Later correction:
  production revision was manually verified as `025` (head) on 2026-12-17 after
  a manual `pg_dump` of the public schema, and migrations `024` and `025` were
  applied via the Supabase session pooler. Signed-in verification of the
  allow-list and SSO panels is pending administrator credentials and, for a real
  provider, the school's OIDC details and `SSO_FRONTEND_URL`.

### Production smoke - 2026-12-16 (IP allow-list)

- The push `89ab289` auto-deployed the Git-connected Vercel frontend, which now
  serves bundle `assets/index-IWcSIyW6.js`.
- The API project serves the new route: unauthenticated
  `GET`/`PUT /api/v1/security/ip-allowlist` return `401 application/json`
  (a route that was not deployed would return `404`), `/api/v1/health` returns
  `200`, and `/api/v1/settings` and `/api/v1/auth/me` still return `401` without
  a token instead of `500`, so the deploy did not break existing routes.
- At the time of these checks the production database reported revision `022`,
  so the compatibility path was active there: the feature reported
  `available: false` and updates returned `503` until migration `023` was
  applied. Later correction: production revision was manually verified as `025`
  (head) on 2026-12-17 after a manual `pg_dump` of the public schema. Signing in
  and enabling the allow-list remains pending administrator credentials and the
  allow-list block test from another network.

### Validation record - 2026-12-17 (Enterprise provisioning: SCIM 2.0)

- Backend pytest: **162 tests passed** (154 existing + 8 in
  `backend/tests/test_scim.py`). The new tests cover the administrator token
  lifecycle (one-time plaintext, hashed storage, rotation, revocation, audit,
  teacher `403`), SCIM bearer authentication and standard Error responses,
  ServiceProviderConfig, cross-tenant isolation, Users create/filter/pagination
  (role extension and `roles[0]`, default `student`, `school_admin` rejection,
  duplicate `409`, plan-limit `402`), PATCH/PUT/DELETE rules (deactivate,
  reactivate, name/email/role changes, school-admin role protection, invalid
  paths/operations, DELETE deactivates without hard-delete), guardian links
  (verified links, revocation without deletion, cross-tenant rejection), Groups
  mapped to roles (filters, pagination, member add/remove/replace, rename,
  empty-only delete, system-role and `school_admin` protections), IP allow-list
  enforcement on SCIM (`403` SCIM error) and the pre-migration compatibility
  path (`available: false`, admin writes and SCIM calls `503` naming migration
  `025`).
- Alembic head is `025`; `025_tenant_scim` adds `tenant_scim_configs`
  idempotently and was applied to the local QA database.
- Local API QA on the QA tenant: admin GET returns `available: true`,
  `enabled: false`; token generation returns a `scim_` token once with a
  non-secret prefix; ServiceProviderConfig returns `application/scim+json`;
  user creation returns `201`; listing returns paginated results; PATCH
  deactivates and reactivates; group creation with a member succeeds; a bad
  bearer token returns a SCIM `401` error; deleting a non-empty group returns
  `409`, removing members allows `204`; DELETE on the user deactivates it with
  `204`; revoking the token makes SCIM return `401`.
- Frontend: `npm run check:i18n` passed with 344 static literals and **0 missing
  Urdu entries** (23 new entries for the SCIM panel); `npm run build` passed.
  Local browser QA: the Settings SCIM panel renders the base URL and disabled
  state; Generate SCIM token shows the one-time token once and switches status
  to Enabled; Rotate shows the confirmation dialog and updates the token prefix
  and creation time; Revoke confirms and returns to Disabled with no token
  prefix; switching to Urdu renders the SCIM panel in RTL with translated
  labels; **0 console errors** throughout.
- Deployment routing: `vercel.json` rewrites `/scim/v2/*` to the Python
  function alongside `/api/*`, and `frontend/nginx.conf` proxies `/scim/` to the
  backend for the self-hosted stack (otherwise the SPA fallback would answer).
- Known limitations: SCIM supports one simple filter expression per request,
  no bulk/sort/etag, and never hard-deletes users, groups with members or
  history; SAML is not implemented. At the time of this validation run
  production Supabase reported revision `022`; later correction: production
  revision was manually verified as `025` (head) on 2026-12-17 after a manual
  `pg_dump` of the public schema, and migrations `024` and `025` were applied
  via the Supabase session pooler (see the 2026-12-18 smoke entry).

### Production smoke - 2026-12-17 (SCIM 2.0 provisioning)

- The pushes `d57fcf8` (SCIM slice) and `050f388` (route `/scim/v2` to the API
  on Vercel and nginx) auto-deployed. The production frontend serves bundle
  `assets/index-CaO8A84P.js`, which contains the SCIM panel strings
  (`SCIM 2.0 provisioning`, `Generate SCIM token`, `Rotate SCIM token`,
  `Revoke SCIM token`) and the `/api/v1/security/scim/token` call.
- The API project serves the new admin route: unauthenticated
  `GET /api/v1/security/scim` returns `401 application/json`;
  `/api/v1/security/sso`, `/api/v1/settings` still return `401` and
  `/api/v1/health` returns `200`.
- `/scim/v2/Users` and `/scim/v2/ServiceProviderConfig` now reach the API
  function instead of the SPA fallback: without a token they return
  `401 application/scim+json` with the standard SCIM Error schema
  (`schemas: ["urn:ietf:params:scim:api:messages:2.0:Error"]`,
  `detail: "A SCIM bearer token is required"`). At the time of these checks the
  production database reported revision `022`; with a dummy bearer token they
  returned `503 application/scim+json` with detail
  `SCIM provisioning is unavailable until database migration 025 is applied`,
  confirming the deploy-safe compatibility path was active. Later correction:
  production revision was manually verified as `025` (head) on 2026-12-17 after
  a manual `pg_dump` of the public schema, and migrations `024` and `025` were
  applied via the Supabase session pooler. The 2026-12-18 smoke then returned
  `401 Invalid SCIM bearer token` for a dummy token, agreeing with that revision.
  Signed-in SCIM verification remains pending administrator credentials and SCIM
  with a real IdP; allow-list block test from another network, real OIDC
  provider and backup restore drill are also pending.

### Validation record - 2026-12-18 (Production reliability and narrow-screen UI)

- Backend: `bcrypt==4.0.1` pinned in `backend/requirements.txt` and
  `pyproject.toml`; installed in the local venv and verified with
  warnings-as-errors that passlib 1.7.4 hashes and verifies with no bcrypt
  version warning. Full pytest suite: **162 passed** (only the pre-existing
  Starlette `anyio.abc.BlockingPortal` deprecation warning remains).
- Frontend: `npm run check:i18n` passed with **344 static literals and 0
  missing Urdu entries**; `npm run build` passed and produced
  `dist/assets/index-BlgRqAYT.css` and `dist/assets/index-B13w92il.js`.
  `node --check frontend/public/sw.js` passed and `dist/sw.js` contains the
  `unified-school-shell-v3` cache name; `vercel.json` parses with
  `"regions": ["syd1"]`.
- Local browser QA against the rebuilt app in LTR and RTL at 300/320/375px:
  topbar, language, Sign out/Sign in and notification actions stayed within the
  viewport with no horizontal offenders; Sign out height was 29px and did not
  wrap; the settings "How these rules are enforced" paragraph rendered at
  19.2px line-height (1.6) with its first line fully visible in English and
  Urdu; the long SSO callback URL code wrapped inside its panel. No console
  errors.
- Auth refresh hardening was verified by code inspection and the rebuilt app:
  only a current-token explicit `401` on `/api/v1/auth/me` calls `applyToken('')`
  and clears `me`; auxiliary `/students` and `/chat/conversations` failures are
  caught without clearing the session, and stale responses from an older token
  are discarded using `tokenRef`. The production stale-shell update path
  (existing `v2` worker replaced by `v3` + reload) is recorded in the production
  smoke entry after deployment.
- Known limitation: the service-worker upgrade and reload path is inherently a
  browser production behavior; local development intentionally registers no
  worker, so final confirmation is the post-deploy production bundle/cache
  check and a returning-browser check when available.

### Production smoke - 2026-12-18 (Production reliability and narrow-screen UI)

- Commit `9abf423` (source + docs) auto-deployed. Production HTML serves
  `assets/index-B13w92il.js` and `assets/index-BlgRqAYT.css`; the CSS contains
  the appended topbar/button rules, the `.panel-head p{...line-height:1.6}`
  rule and the Search hide rule at ≤360px. `sw.js` returns `200` with
  `Cache-Control: public, max-age=0, must-revalidate`,
  `Service-Worker-Allowed: /`, cache name `unified-school-shell-v3` and the
  navigation `cache: 'no-store'` fetch.
- Production browser check (fresh load, signed out): the worker is active and
  controlling the page, the only cache is `unified-school-shell-v3`, and it
  contains `/`, `/manifest.webmanifest`, the three icons and the current
  `assets/index-B13w92il.js` and `assets/index-BlgRqAYT.css` entries, with no
  `/api/*` entries. Console errors: **0**. The tab did not have an existing
  `v2` controller at the start of this check, so the v2→v3 controllerchange
  reload path was not reproduced in this production tab; the worker/version
  and cache contents above and the source listener are verified.
- API `GET /api/v1/health` returns `200` `{"status":"ok","service":"unified-school-api"}`
  with `X-Vercel-Id: sin1::syd1::...`, confirming the function runs in `syd1`.
  Unauthenticated `/api/v1/auth/me`, `/api/v1/security/scim` and
  `/api/v1/security/sso` return `401`.
- SCIM compatibility check: `/scim/v2/Users` and
  `/scim/v2/ServiceProviderConfig` return `401 application/scim+json` with
  `A SCIM bearer token is required` without a token, and
  `401 ... "Invalid SCIM bearer token"` with a dummy bearer token (rather than
  the migration-`025` `503`). This agrees with the production database revision
  manually verified on 2026-12-17 as `025` (head), after a manual `pg_dump` of
  the public schema; migrations `024` and `025` were applied via the Supabase
  session pooler. Earlier 2026-12-17/18 smoke entries that recorded revision
  `022` reflect the HTTP compatibility checks before that manual database
  verification and are superseded. Still pending: allow-list block test from
  another network, real OIDC provider, SCIM with a real IdP, backup restore
  drill; signed-in verification also needs production administrator credentials
  and provider configuration.
- Local validation for this fix remains recorded above: 162 backend tests,
  bcrypt 4.0.1 passlib check, 344/0 i18n, production build, `sw.js` syntax and
  LTR/RTL browser QA at 300/320/375px.

### Validation record - 2026-12-18 (Suspended/blocked account access message)

- Frontend auth refresh: an explicit `403` from `/api/v1/auth/me` for the
  still-current token now clears the unusable session (`applyToken('')`), clears
  `me`/students/chats, opens the sign-in dialog and shows the clear message
  “Your access has been suspended or blocked. Contact your school
  administrator.” (or the backend's school IP allow-list detail); dismissing the
  dialog keeps a page banner with the same message instead of a broken
  signed-in shell. A sign-in `403` shows the same message in the dialog rather
  than a browser alert. Stale-token checks, explicit-`401` handling, network/5xx
  and auxiliary-failure tolerance remain unchanged.
- Urdu/RTL: added Urdu entries for the suspended/blocked message, the IP
  allow-list block detail, `Incorrect email or password` and the generic sign-in
  failure, and rendered the auth alerts through `t()`. `npm run check:i18n`
  passed with **344 static literals and 0 missing Urdu entries**; `npm run build`
  passed (produced `dist/assets/index-DpR9e1Yl.js` and unchanged
  `dist/assets/index-BlgRqAYT.css`).
- Backend: full pytest suite **162 passed** (only the pre-existing Starlette
  `anyio.abc.BlockingPortal` deprecation warning). The backend behavior was
  unchanged; existing `/auth/me` suspension tests remain green.
- Local browser QA against the rebuilt app and local API with a suspended
  membership: reloading with the old token got `403` on `/api/v1/auth/me`,
  `sessionStorage.us_token` was cleared, the sign-in dialog opened with the
  exact English message and no broken signed-in loading state; closing the
  dialog left the persistent English banner; submitting the suspended account
  showed the same message in the dialog with **0 browser alerts**; switching to
  Urdu reloaded with `dir="rtl"` and showed the exact Urdu message. The only
  browser log entries were the expected `403` network responses for the
  intentional suspended-account requests; there were **0 uncaught JavaScript
  exceptions / app console errors**.
- Documentation correction: production Alembic revision is `025` (head),
  manually verified on 2026-12-17 after a manual `pg_dump` of the public schema;
  migrations `024` and `025` were applied via the Supabase session pooler.
  Remaining pending: allow-list block test from another network, real OIDC
  provider, SCIM with a real IdP, backup restore drill.

### Production smoke - 2026-12-18 (Suspended-account access message)

- Commit `b497847` auto-deployed. Production HTML serves
  `assets/index-DpR9e1Yl.js` and unchanged `assets/index-BlgRqAYT.css`; the JS
  bundle contains the English and Urdu suspended/blocked messages, the
  `No active school membership` mapping and the IP allow-list block detail.
- `/sw.js` still returns `200` with
  `Cache-Control: public, max-age=0, must-revalidate`,
  `Service-Worker-Allowed: /`, `unified-school-shell-v3` and no-store
  navigations. API `/api/v1/health` returns `200` with
  `X-Vercel-Id: sin1::syd1::...`; unauthenticated `/api/v1/auth/me`,
  `/api/v1/security/scim` and `/api/v1/security/sso` return `401`; a dummy SCIM
  bearer token returns `401 Invalid SCIM bearer token`, agreeing with production
  database revision `025` (head).
- Production browser check (fresh profile) with a session token and the
  `/api/v1/auth/me` response intercepted as
  `403 {"detail":"No active school membership"}`: the deployed bundle served
  `assets/index-DpR9e1Yl.js`, cleared `sessionStorage.us_token`, opened the
  sign-in dialog with the exact “Your access has been suspended or blocked.
  Contact your school administrator.” alert and left no broken dashboard
  loading state, with **0 uncaught JavaScript exceptions**. The real API `403`
  path was verified locally (above); signed-in production verification with a
  real suspended account still needs production administrator credentials.

### Validation record - 2026-12-19 (MFA, allow-list recovery CLI, encrypted backups)

- Backend: `test_mfa.py` **7 passed** and `test_cli_ip_allowlist.py` +
  `test_selfhost.py` **10 passed**; full pytest suite **172 passed** (162
  existing + 7 MFA + 3 CLI tests; only the pre-existing Starlette
  `anyio.abc.BlockingPortal` deprecation warning). Fixed `StaleDataError` in
  recovery-code replacement by switching bulk deletes to
  `synchronize_session="fetch"` (and removing a stray UTF-8 BOM from
  `backend/app/api/mfa_routes.py`).
- Frontend: `npm run check:i18n` passed with **392 static literals and 0
  missing Urdu entries**; `npm run build` passed and produced
  `dist/assets/index-MliDr2Nb.js` (536,691 bytes) and
  `dist/assets/index-C87DToBX.css` (35,523 bytes). The QR code renders locally as
  inline SVG via `qrcode-generator` with no external request or CSP relaxation,
  with a manual-key fallback and bilingual/RTL MFA and login code screens.
- Restore-drill scripts: `scripts/ops/restore_drill.ps1` and
  `scripts/ops/restore_drill.sh` require three consecutive `pg_isready` probes
  (avoiding the `postgres:17` temporary init-server shutdown race), restore only
  into a throwaway container that is always removed, and were verified for both
  plaintext and `age`-encrypted dumps (`restore_drill=ok`, `alembic_version=025`,
  `users=1`, `public_tables=58` on the production pre-`026` dump
  `E:\SMS-backups\before-026.dump`, 235,333 bytes; the Windows PowerShell script
  and the WSL `bash` script both passed).
- Age and scheduled backup configuration: generated a classic X25519 age keypair
  (`-pq=false`, 62-character `age1...` recipient for compatibility with the apt
  `age` client); private identity stored outside the repo at
  `E:\SMS-backups\age-key.txt` with owner-only ACLs. Set repository secrets
  `BACKUP_DATABASE_URL` (Supabase session pooler `aws-0-ap-southeast-2:5432`)
  and `BACKUP_AGE_RECIPIENT` via `gh secret set`; `gh secret list -R
  asifgondal786/SMS` shows both and no required backup secret is missing.
  Encrypt/decrypt roundtrip on the dump produced a 235,581-byte `.age` file
  whose `age` restore drill passed; the temporary encrypted file was removed.
- Rehearsal 1: restored `E:\SMS-backups\before-025.dump` (243,178 bytes) into a
  throwaway `postgres:17` container; `alembic current` was `023` and `upgrade
  head` applied `023 -> 024 -> 025 -> 026`, ending at `026 (head)` with 63
  public tables including the five MFA tables.
- Rehearsal 2: restored fresh production dump `before-026.dump` into a throwaway
  container, applied `025 -> 026`, and ran a real-PostgreSQL API smoke
  (register → MFA setup → enable with TOTP → two-step login/verify →
  recovery-code regeneration → required policy → disable → status disabled):
  `pg_mfa_api_smoke=ok`.
- Production migration: session-pooler pre-check showed `alembic current` =
  `025`; after the rehearsals were green, `python -m alembic -c alembic.ini
  upgrade head` against production applied `Running upgrade 025 -> 026, tenant
  multi-factor authentication (TOTP) tables`; `alembic current` reports
  `026 (head)` and the five MFA tables exist in production. No production SSO,
  SCIM or IP allow-list was enabled and no test tenants/data were created in
  production; production email delivery remains unconfigured, so no flow depends
  on email.

### Production smoke - 2026-12-19 (MFA, allow-list recovery CLI, encrypted backups)

- Commit `f0e6217` auto-deployed. Production HTML serves
  `assets/index-MliDr2Nb.js` (525,643 bytes served) and
  `assets/index-C87DToBX.css`; the JS bundle contains the MFA strings
  (`Two-step verification`, `otpauth`, `recovery_codes`, `mfa_challenge`,
  `qrcode`) and the CSS contains the MFA styles.
- `/api/v1/health` returns `200` (`{"status":"ok"}`) and
  `/api/v1/health/ready` returns `200` with `database: ok`; every response
  carries `X-Vercel-Id` with `sin1::syd1::...` confirming the `syd1` function
  region.
- Unauthenticated `/api/v1/auth/me`, `/api/v1/security/ip-allowlist`,
  `/api/v1/security/sso`, `/api/v1/security/scim`,
  `/api/v1/auth/mfa/status` and `/api/v1/security/mfa` all return `401`
  (`Not authenticated`) — not `404`/`503` — confirming the new routes are
  deployed and protected. A dummy SCIM bearer token returns
  `401 Invalid SCIM bearer token`.
- `/sw.js` returns `200` with `Cache-Control: public, max-age=0,
  must-revalidate`, `Service-Worker-Allowed: /` and
  `unified-school-shell-v3`.
- Production browser check (fresh tab): the page loaded the new bundle with
  **0 console errors** and **0 uncaught JavaScript exceptions**.
- No production SSO, SCIM or IP allow-list was enabled and no test tenants/data
  were created. Signed-in MFA enrolment verification remains with the owner's
  account; backup secrets are set (see `docs/DEPLOYMENT.md`).
