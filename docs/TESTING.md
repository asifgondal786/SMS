# Testing

## Backend

```powershell
cd backend
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
pytest -q
```

`requirements.txt` pins `passlib[bcrypt]==1.7.4` with `bcrypt==4.0.1` (mirrored in
`pyproject.toml`); keep both pins in sync so passlib does not log
`error reading bcrypt version`. To verify password hashing without that warning:

```powershell
python -c "import warnings, bcrypt; from passlib.context import CryptContext; warnings.simplefilter('error'); c=CryptContext(schemes=['bcrypt']); h=c.hash('TestPassword123!'); assert c.verify('TestPassword123!', h); print(bcrypt.__version__)"
```

The current suite contains 172 tests:

- `test_security_boundaries.py` — cross-tenant access denial, scoped student
  roster visibility (parents see only verified linked children, with resolved
  class labels) and database-enforced duplicate suggestion voting.
- `test_stage_f.py` — attendance corrections, linked-parent access, tenant
  isolation, notification idempotency, meeting lifecycle and timeline
  visibility.
- `test_stage_g.py` — disabled AI provider returns 503 without creating a
  report, mock generation creates a draft, human review is required before
  parent visibility, rejection stays hidden, banned medical/ranking language
  blocks approval, prompt-injection observations are flagged, and role/tenant
  isolation is enforced.
- `test_stage_h.py` — security headers, request-id handling, CORS allow-list,
  database readiness, development docs CSP compatibility, production
  HSTS/docs disabling, JWT claims and legacy-token compatibility, password
  strength, registration rate limiting, and an end-to-end
  register → class → student → attendance → notification flow.
- `test_homework_exams.py` — subject creation and duplicate handling, homework
  assignment and parent visibility, homework submission/resubmission and staff
  grading, exam result entry with total-marks validation, result publication
  and parent visibility gating, parent notifications on publish, role
  boundaries, class-enrolment checks and cross-tenant isolation.
- `test_announcements_delivery.py` — announcement role and audience rules,
  draft/publish/archive lifecycle, class and school recipient fan-out,
  read-state tracking, expiry and audience visibility filters, default
  disabled delivery provider, mock-provider queueing and dispatch, masked
  recipient output, and tenant/auth boundaries for announcements and delivery.
- `test_finance.py` — finance role boundaries (accountant/principal/admin only),
  fee-structure creation, duplicate and archive handling, idempotent bulk invoice
  generation, parent and student invoice scoping, partial/full payment ledger,
  overpayment and paid-invoice rejection, void rules, overdue derivation,
  finance summary totals, receipt numbering, in-app finance notifications and
  cross-tenant isolation.
- `test_academic_structure.py` — campus/session role boundaries, campus and
  session lifecycle with a single active session, class binding to campus and
  session, bulk enrollment idempotency and per-student error rows, withdrawn
  enrollment reactivation in the same session, withdrawal clearing the
  student's current class, archived-session enrollment blocking, parent and
  student enrollment scoping, and cross-tenant isolation.
- `test_guardian_links.py` — admin-only user listing and parent filtering,
  guardian link creation with duplicate protection, approve/reject/revoke
  status rules, reactivation of a rejected or revoked link, staff/parent/student
  visibility limits, parent portal access that follows link verification, and
  cross-tenant isolation.
- `test_teacher_workspace.py` — admin-only assignment management, assignment
  lifecycle with duplicate/archive rules and archived-row reactivation,
  subject/class mismatch rejection, per-teacher assignment scoping, teacher
  workspace roster and workload stats, staff `teacher_user_id` requirement,
  parent/student denial, and cross-tenant isolation.
- `test_complaints_suggestions.py` — complaint submit/list scoping, manager
  assignment, server-enforced status transitions, internal-note versus
  parent-reply visibility, submitter reopening with a reason, non-confidential
  staff visibility, suggestion submission/moderation, published-only listing,
  anonymous author hiding, per-user vote uniqueness and cross-tenant isolation.
- `test_user_management.py` — admin-only user listing/filters, account creation,
  full-name/role/status updates, immediate suspension behaviour, self role/status
  protection, non-admin denial, CSV import row results with duplicate handling,
  audit records and cross-tenant isolation.
- `test_audit_logs.py` — admin-only audit listing and export, action/resource/
  actor/date/text filters, pagination, metadata redaction for password/token/
  secret fields, tenant isolation, CSV export headers and content, and the
  `audit.exported` trail event.
- `test_delegations.py` — admin-only permission catalogue and delegation
  management, grantee visibility, real delegated `parents.create` access,
  duplicate/unknown/self/past-expiry/cross-tenant rejection, immediate revoke
  effect, expired-row filtering (including naive timestamps), and delegation
  audit records.
- `test_complaint_attachments.py` — signed upload/download flow, submitter,
  manager and assignee access, non-visible staff and cross-tenant denial,
  tampered/expired signatures, content/extension/size validation, attachment
  limits and audit records.
- `test_attachment_scanning.py` — disabled-provider defaults, clean scans with
  engine/timestamp metadata, infected upload rejection and audit without a
  stored row, fail-closed and fail-open scanner errors, download blocking for
  quarantined/uncleared files, re-scan permissions and tenant isolation, the
  scanning-status endpoint, provider factory selection, and the clamd
  `zINSTREAM` protocol against a fake daemon for `OK`/`FOUND` verdicts.
- `test_auth_tokens.py` - email verification and password reset request/confirm
  flows, generic unknown-account responses, mock email delivery, one-time code
  use, expiry, password strength, reset-triggered access-token revocation and
  audit records.
- `test_chat_membership.py` - creator-only additions, creator/admin removals,
  creator protection, removed-member access loss across lists/reads/writes,
  re-add reactivation, audit events and tenant isolation.
- `test_chat_websocket.py` - member connect/send/broadcast over WebSocket,
  REST-post broadcast to connected sockets, invalid/revoked tokens, non-member
  and tenant-mismatch rejection, origin allow-listing, and removal mid-connection
  closing the socket before delivery.
- `test_chat_backplane.py` - disabled no-op default, `REDIS_URL` factory
  selection, two instances receiving the same published frame, publish-failure
  reporting, backplane-handler delivery to a real WebSocket, local fallback when
  publishing fails, and `membership_sync` closing a removed member on every
  instance while the remaining member keeps receiving messages.
- `test_notification_retry.py` - single-send claiming, duplicate-run rejection,
  exponential backoff with cap, `next_attempt_at` gating, attempt cap, stale
  `processing` lock recovery, and the token-guarded internal dispatch endpoint
  (`404` unset token, `401` missing/wrong token, cross-tenant drain).
- `test_feedback.py` - manager-only survey creation and results, parent-only
  responses, one response per parent, open/closed visibility, anonymity locking
  after responses, anonymous respondent hiding, duplicate rejection, audit
  behaviour and tenant isolation.
- `test_roles.py` — admin-only role listing/management, the permission
  catalogue, custom role creation and validation, permission-matrix updates,
  protected system roles, user-role assignment/removal, delegated effect through
  a custom role, self/administrator-role restrictions, tenant isolation and
  role audit records.
- `test_school_settings.py` — settings defaults and tenant isolation,
  admin/delegated update permissions with teacher denial, timezone and SLA
  validation, the future-attendance guard, complaint SLA/overdue calculation,
  the complaint rejection policy and `settings.updated` auditing.
- `test_dashboard.py` — role-aware dashboard cards/panels from real tenant rows:
  administrator school totals, teacher assigned-class scoping, parent verified
  linked children, student own attendance/homework/exams, accountant finance
  focus, authentication requirement and cross-tenant `X-Tenant-Id` rejection.
- `test_assistant_actions.py` — permission-controlled chat-to-action proposals:
  the disabled provider returns `503` without storing a proposal, a structured
  announcement proposal stays `pending_approval` until approved and then
  creates a `draft` announcement with no notification fan-out, a teacher is
  denied announcement requests but can create and approve a `meeting_slot`,
  complaint assignment records history and notifies the assignee, rejection
  requires a reason and blocks later approval with `409`, the mock provider
  parses a natural-language instruction, and proposals are tenant-isolated.
- `test_billing.py` — SaaS plans and manual billing: free-plan fallback and the
  seeded catalogue, billing-role denial, platform-administrator-only control
  plane (`PLATFORM_ADMIN_EMAILS`), subscription assignment with one row and
  event per change, student and staff limit `402`s, enforcement-off bypass,
  invoice create/mark-paid/void lifecycle with tenant scoping, checkout `503`
  when disabled and deterministic `mock` behaviour without changing the plan,
  platform usage/remaining reporting, and the no-self-upgrade guard.
- `test_selfhost.py` — self-hosted version, doctor and update channel:
  `/system/version` requires authentication and reports the installed version
  without secrets, `/system/doctor` and `/system/updates` return `403` for a
  teacher and `200` for a school administrator, an unconfigured channel reports
  `configured: false`, a mocked manifest reports the latest version and
  availability, and manifest validation rejects invalid versions, path-like
  migration labels, non-http download URLs and malformed digests. Semver
  ordering and the `min_supported_version` block are unit-tested.
- `test_analytics.py` — tenant analytics and operational metrics: analytics
  requires authentication and denies a teacher, administrator responses contain
  real student/attendance/fee/complaint/homework/message/enrollment aggregates,
  the attendance series and rate are computed from stored records, fees stay
  separated per currency with current outstanding balances, `days=1` versus
  `days=30` filters events correctly, another tenant's rows never leak, `days`
  outside `1..365` returns `422`, metrics requires authentication and denies a
  teacher (`403`) while allowing a school administrator, the snapshot reports
  uptime/requests/status classes/percentiles, route labels use FastAPI templates
  with no tenant id in unknown-path labels, and responses contain no JWT secret
  or bearer values.
- `test_ip_allowlist.py` — tenant IP allow-list: default-off state and
  administrator-only read/update (`403` for teachers), IPv4/IPv6/CIDR
  canonicalisation and deduplication, invalid entries and the 100-entry cap,
  the enabling guard that requires the caller's current address, enforcement
  (`403`) for addresses outside the list, blocked callers unable to read or
  disable the policy, tenant isolation, audit rows, the WebSocket IP helper
  (peer address, trusted forwarded address, IPv6 miss), and the pre-migration
  compatibility path (`available: false`, settings still `200`, update `503`).
- `test_sso.py` — tenant OIDC single sign-on: default configuration and
  administrator-only read/update (`403` for teachers), issuer/domain/secret/role
  validation (including `school_admin` rejection and mock/http rejection in
  production), encrypted secret storage with no secret in responses, tenant
  isolation, the mock-provider end-to-end flow (start → callback → exchange →
  `/auth/me`, single-use state and exchange-code replay rejection, JIT
  provisioning and audit rows), domain rejection, JIT-off rejection for unknown
  users, inactive-membership rejection, existing-member sign-in, real OIDC ID
  token validation (JWKS signature, `iss`, `aud`, `exp`, `nonce`, `alg: none`,
  bad signature, unverified/missing email), expired/unknown state and provider
  errors, and the pre-migration compatibility path (`available: false`, update
  and start `503` naming migration `024`).
- `test_scim.py` — tenant SCIM 2.0 provisioning: administrator token lifecycle
  (one-time plaintext, hashed storage, rotation, revocation, audit, teacher
  `403`), SCIM bearer authentication and Error responses, ServiceProviderConfig,
  cross-tenant isolation, Users create/filter/pagination (role extension and
  `roles[0]`, default `student`, `school_admin` rejection, duplicate `409`,
  plan-limit `402`), PATCH/PUT/DELETE rules (deactivate, reactivate,
  name/email/role changes, school-admin role protection, invalid paths/operations,
  DELETE deactivates without hard-delete), guardian links (verified links,
  revocation without deletion, cross-tenant rejection), Groups mapped to roles
  (filters, pagination, member add/remove/replace, rename, empty-only delete,
  system-role and `school_admin` protections), IP allow-list enforcement on SCIM
  (`403` SCIM error) and the pre-migration compatibility path
  (`available: false`, admin writes and SCIM calls `503` naming migration `025`).
- `test_mfa.py` — multi-factor authentication (TOTP, migration `026`):
  enrolment setup secret and `otpauth://` URI, encrypted secret storage, enable
  with password and valid code returning ten single-use recovery codes once,
  two-step login returning a `mfa_challenge` (never an access token) and
  `/auth/mfa/verify` with TOTP or recovery code, recovery-code reuse rejection,
  per-time-step replay rejection, code-attempt lockout (`429` with
  `Retry-After` after the threshold), required-policy forced enrolment for
  `school_admin`/`principal`/`accountant` with a finite enrolment path and
  other-role exemptions, disable and recovery-code regeneration requiring the
  current password plus a valid code, SSO exchange applying local MFA unless
  `trust_idp_mfa` is set, same-tenant administrator and platform-admin device
  reset (never self, bumping `token_version` and auditing
  `mfa.reset_by_admin`), cross-tenant isolation, unauthenticated `401`, audit
  rows free of secrets/codes/tokens, and the pre-migration compatibility path
  (`available: false`, writes `503` naming migration `026`).
- `test_cli_ip_allowlist.py` — operator allow-list recovery CLI: disabling by
  exact case-insensitive tenant name affects only that tenant, preserves the
  stored entries JSON, reports `changed`/`was_enabled`/`entries_preserved` and
  audits `security.ip_allowlist_disabled_by_operator` with `actor_id=null` and
  `source=operator_cli`; missing tenants, ambiguous duplicate names (listing
  matching IDs, exit `2`) and a database without migration `023` (exit `2`,
  no writes) are covered; idempotent re-runs are still audited.

Manual MFA, IP allow-list, OIDC SSO, SCIM, restore-drill and backup QA are
described below.

Operator CLI and scripts are smoke-tested manually:

```powershell
cd backend
python -m app.cli.selfhost version
python -m app.cli.selfhost doctor
python -m app.cli.selfhost update-check
cd ..
python scripts/selfhost/update.py --dry-run
python scripts/selfhost/install.py --dry-run --skip-start
```

`version` must print the root `VERSION` value and the current Alembic revision,
`doctor` must exit `0` only when no check fails, and `update-check` with no
`UPDATE_MANIFEST_URL` must print `configured: false` and exit `0`. The installer
dry-run must not rewrite an existing `.env`.

## Frontend

```powershell
cd frontend
npm install
npm run check:i18n
npm run build
```

`npm run check:i18n` reads every static `t('...')` literal from `src/App.jsx`
and fails when an English string has no Urdu entry in `src/i18n.js`; dynamic
calls (`t(active)`, `t(name)`, `t(me?.role)`) are expected to fall back to
English. The production build must pass before deployment. Also run
`node --check public/sw.js` after service-worker edits and parse `vercel.json`
when changing deployment configuration.

Auth-refresh hardening QA (frontend): sign in, then simulate a failing auxiliary
request (`/api/v1/students` or `/api/v1/chat/conversations` returning `500` or
offline) and confirm the session stays signed in and the shell does not clear
`sessionStorage.us_token`. A network error or `5xx` on `/api/v1/auth/me` must
also keep the session; only an explicit `401` or `403` from `/api/v1/auth/me`
for the current token may clear it. A delayed response from an old token must
not sign out a newer login. Suspended-account QA: sign in, suspend the user's
membership (e.g., through the Users admin screen or a local QA database), then
reload with the old token so `/api/v1/auth/me` returns `403`. The client must
clear `sessionStorage.us_token`, show the sign-in dialog with the clear “Your
access has been suspended or blocked…” message (and keep the banner if the
dialog is dismissed) instead of a signed-in shell with endless loading, and a
sign-in attempt with the suspended account must show the same message in the
dialog (not a browser alert). Check the message in both English and Urdu RTL.
For deployed builds, check `/sw.js` returns
`Cache-Control: public, max-age=0, must-revalidate` and
`Service-Worker-Allowed: /`, and the worker cache is `unified-school-shell-v3`.

Narrow-screen UI QA (manual/browser, both English and Urdu RTL): at 300, 320,
360 and 375px widths on Settings and Overview, confirm the topbar crumb and
actions stay inside the viewport, the Sign in/Sign out button never wraps or
clips, Search hides at ≤360px, helper paragraphs under panel headings have
1.6 line-height with no clipped first line, long callback URLs/code wrap inside
their panel, and the console stays error-free.

Role dashboard QA is manual: sign in as an administrator, teacher, parent and
student (or the seeded QA users), confirm the sidebar hides modules the role
cannot use, that dashboard cards/panels match the role's real records, that
card/panel links open their module, that the language toggle translates the
dashboard and switches the document to RTL, and that the console stays error
free. The signed-out Overview shows a role-dashboard preview instead of empty
metrics.

Assistant QA is manual: with `AI_PROVIDER=mock` (or with structured forms only),
open the Assistant screen, prepare an announcement draft, confirm it starts as
`Pending approval` and that nothing executes until `Approve` is used (approval
creates a `draft`, never a published announcement); reject a proposal with a
reason and confirm the `422` when the reason is empty; sign in as a teacher and
confirm only `Meeting slot` is offered and creating/approving it produces an
available slot. With the default `disabled` provider, an instruction sent
through the natural-language box must return `503` rather than a fabricated
proposal.

Billing QA is manual: as an administrator open Billing and confirm the current
plan (free by default), live student/staff usage against limits, the plan
catalogue and tenant invoices; with `BILLING_PROVIDER=disabled` (the default)
there is no checkout button and the screen explains that a platform
administrator handles plan changes; with `mock`, checkout returns a mock session
and does not change the plan. As a teacher, confirm Billing is absent. Set
`PLATFORM_ADMIN_EMAILS` to the administrator's email, reload, open Platform,
assign a plan, confirm the tenant Billing view reflects it, create a manual
invoice, mark it paid, then redefine the plan back to free. Removing the email
from `PLATFORM_ADMIN_EMAILS` must hide Platform again. Confirm Urdu/RTL on both
screens and a clean console.

Analytics QA is manual: sign in as an administrator or accountant, open
Analytics, switch the range between 7, 30 and 90 days, and confirm the cards,
attendance bars and per-currency fee rows match `GET
/api/v1/analytics/overview?days=N` for that tenant. A school with no rows must
show honest empty states rather than demo numbers. Sign in as a teacher, parent
and student and confirm Analytics is absent from the sidebar and the API returns
`403`. As a school administrator, fetch `GET /api/v1/system/metrics` and confirm
route labels are templates (for example `GET /api/v1/students/{student_id}`)
and contain no tenant ids, user ids or query strings. Confirm the analytics
screen translates to Urdu, switches to RTL and keeps the console clean.

School IP allow-list QA is manual and needs a proxy header in local QA:
start the API with `TRUST_PROXY_HEADERS=true`, sign in as a school
administrator, open Settings and confirm the allow-list is disabled with an
empty entry box and a visible current-IP value. Enabling without your current IP
must fail with a readable error; adding it and saving (also as a CIDR such as
`203.0.113.0/24`) must succeed, show `Allowed`, and write an audit row. Repeat a
protected request with a different `X-Forwarded-For` value and confirm the API
returns `403` while the allowed address still works. Disable the list and confirm
the blocked address recovers. Teachers and receptionists must not see or call the
endpoint (`403`), and a second tenant must stay unaffected. Urdu/RTL and a clean
console are required. Compatibility path: against a database at revision `022`
the Settings panel shows `available: false` with the form disabled, every other
Settings field still works, and `PUT /security/ip-allowlist` returns `503`.

School OIDC SSO QA is manual (mock provider outside production, or a real
provider with the callback URL registered):

- Start the API with `APP_ENV=development`, apply migration `024`, sign in as a
  school administrator and open Settings → Single sign-on (OIDC). Confirm the
  panel is disabled by default, shows the callback URL, and that the mock hint
  appears only outside production. Save the mock configuration (`mock://local`,
  domain `example.com`, default role `teacher`, JIT on) and confirm the success
  notice and that the client secret is never displayed after saving.
- Sign out, open Sign in, enter a school slug and email, and choose Continue
  with single sign-on. The browser must return to the frontend with the code
  exchanged, the signed-in user must show the provisioned role, the `sso_code`
  query parameter must be gone, and the console must be clean. Replaying the
  callback URL must redirect with `sso_error=invalid_state`; an email outside
  the allowed domains must redirect with `sso_error=domain_not_allowed`; with
  JIT off an unknown email must redirect with `sso_error=not_provisioned`.
  Disabling SSO must make start return `404`.
- Teachers and other roles must not see the panel or call `GET`/`PUT
  /api/v1/security/sso` (`403`). A second tenant must be unaffected. In
  production the mock issuer must be rejected with `422`.
- Compatibility path: against a database at revision `023` the panel shows
  `available: false` with the form disabled, `PUT /security/sso` and start
  return `503` naming migration `024`, and every other screen keeps working.

School SCIM 2.0 QA is manual and uses the SCIM panel plus an API client (or an
identity provider):

- Apply migration `025`, sign in as a school administrator and open
  Settings → SCIM 2.0 provisioning. Confirm the base URL is shown, the status is
  Disabled and no token is configured. Generate a token: confirm it starts with
  `scim_`, is shown exactly once, the status switches to Enabled, the prefix and
  creation time appear, and reloading the page never shows the token again.
- Call `GET /scim/v2/ServiceProviderConfig`, `POST /scim/v2/Users` (for example a
  teacher or parent), `GET /scim/v2/Users?filter=userName eq "..."`,
  `PATCH /scim/v2/Users/{id}` to deactivate/reactivate, `POST /scim/v2/Groups`
  with members, PATCH member add/remove, and `DELETE` the emptied group. Confirm
  `application/scim+json` responses, the standard Error schema for bad tokens
  (`401`), duplicates (`409`) and invalid filters (`400`), and that `DELETE` on a
  user deactivates rather than removes it.
- Confirm a `school_admin` role or group change is rejected, that a non-empty
  group cannot be deleted (`409`), that a second tenant's token cannot see or
  modify the first tenant's users/groups, and that the SCIM token cannot assign
  `school_admin`. With the school IP allow-list enabled, a blocked address must
  receive a `403` SCIM error.
- Rotate the token and confirm the old token fails with `401` while the new one
  works; revoke it and confirm all SCIM calls return `401` and the panel returns
  to Disabled. Confirm SCIM panel labels in Urdu/RTL and a clean console.
- Compatibility path: against a database at revision `024` the panel shows
  `available: false` with controls disabled, `POST`/`DELETE /security/scim/token`
  and every SCIM call return `503` naming migration `025`, and every other
  screen keeps working.

Multi-factor authentication (TOTP) QA is manual (local API with migration `026`):

- Sign in as a school administrator, open Settings → Two-step verification
  (MFA), choose Set up, and confirm the QR code renders locally as inline SVG
  (no network request in the Network panel) next to the manual Base32 key and
  the `otpauth://` details. Submit the current password and a current 6-digit
  code; confirm success, then confirm the ten recovery codes are shown once, can
  be copied, and disappear after leaving/reloading the page.
- Reload and confirm the panel shows enabled state with recovery codes
  remaining; sign out and sign in with email + password: the response has
  `mfa_required: true` and `mfa_challenge`, no access token is stored yet, and
  the login dialog asks for a code. Enter a TOTP code (or a recovery code) and
  confirm sign-in completes. Reusing the same recovery code must fail, and
  reusing the same TOTP time step must be rejected.
- Enter wrong codes repeatedly to reach the configured threshold (default 5):
  the threshold attempt returns `401`, the next attempt returns `429` with
  `Retry-After` and the dialog shows a readable error. Clear the lockout row in
  a local QA database to continue.
- Open Settings → School MFA policy and switch to Required; confirm
  `school_admin`/`principal`/`accountant` accounts without enrolment are guided
  through enrolment after sign-in (never permanently locked out), while
  teachers/parents/students are not forced. Reopen Two-step verification,
  regenerate recovery codes (current password + valid code required; old codes
  stop working), then disable MFA (current password + valid code required) and
  confirm old sessions are invalidated and login returns a normal access token.
- As an administrator, use Settings → Users → Reset MFA on a non-self member in
  the same school (never offered for self); confirm the target must re-enrol and
  the audit log shows `mfa.reset_by_admin` with no secrets/codes. Verify a second
  tenant's administrator cannot reset the first tenant's user (`404`/`403`).
- SSO path: confirm an SSO exchange for a local MFA-enabled user returns
  `mfa_required: true` with an `mfa_challenge`, unless the tenant policy has
  `trust_idp_mfa` enabled. Compatibility path: against a database at revision
  `025`, `GET /auth/mfa/status` returns `available: false`, MFA writes return
  `503` naming migration `026`, and every other screen keeps working.
- Confirm the panel and login code step translate to Urdu/RTL and the console
  stays error free.

Scheduled backup and restore-drill QA is manual and uses synthetic or
non-production dumps only:

```powershell
# Restore a plaintext dump into a throwaway postgres:17 container
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\ops\restore_drill.ps1 -DumpPath <dump-path>
# Restore an age-encrypted .age dump (age on PATH)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\ops\restore_drill.ps1 `
  -DumpPath <backup.dump.age> -AgeIdentity <age-key-file>
# WSL/Linux equivalent
bash scripts/ops/restore_drill.sh <dump-path> [age-identity] [port]
```

Both scripts must print `restore_drill=ok`, the Alembic revision, a non-zero
user count and public-table count, and remove the container. Test the scheduled
workflow with `workflow_dispatch` only after `BACKUP_DATABASE_URL` and
`BACKUP_AGE_RECIPIENT` are set; confirm the run fails loudly when either secret
is missing, rejects a dump under 4 KiB or without `TABLE DATA public`, uploads
only the `.age` artifact with 30-day retention, and never prints the URL, key or
dump contents. Run `docker run --rm postgres:17 pg_restore --list <dump>` on a
local copy to confirm the plaintext TOC contains a `TABLE DATA public` entry.

PWA QA is manual and uses the production build, never the Vite dev server
(development intentionally registers no worker):

```powershell
cd frontend
npm run build
npm run preview -- --port 4173 --host 127.0.0.1
```

Open `http://127.0.0.1:4173/` and confirm in DevTools that
`link[rel=manifest]` and the icon link resolve, the worker is `activated` at
scope `/`, and the cache `unified-school-shell-v3` contains `/`,
`/manifest.webmanifest`, the icons and the hashed `/assets/*.js`/`*.css` files
from the current `index.html`. No `/api/*` entry may appear. Then stop the
preview server and reload: the app shell must still render (the signed-out
shell is enough), the script and stylesheet requests must be served from the
cache, and the console must stay free of errors. Reloading once online after a
new build must replace the cached assets rather than accumulate them. When a
previously active `v2`/older worker is replaced by `v3`, an existing controlled
tab reloads once on `controllerchange`; confirm the URL changes have no stale
HTML (`Cache-Control`/network panel shows the navigation fetched with no-store)
and the old `/assets/` entries are gone.

Manual English/Urdu verification: toggle the top-bar language button, confirm
navigation, dashboard, settings, announcements, chatboard and the sign-in dialog
switch language, that `document.documentElement.dir` becomes `rtl`, that the
choice survives a reload (`localStorage` key `us_lang`) and that the browser
console stays clean. Browser-level accessibility and end-to-end automation
(keyboard navigation, dialog focus) is still outstanding and should be added
with Playwright or an equivalent browser runner.
