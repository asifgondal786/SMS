# Handover and operating guide

Last updated: **2026-12-18**
Repository: `github.com/asifgondal786/SMS` (branch `main`)
Feature state: SCIM 2.0 provisioning slice plus production reliability/auth-refresh, suspended-account access message, `syd1` region, bcrypt pin and narrow-screen UI fixes

This document is the single entry point for a new maintainer or coding agent. It
summarises what is built, what is deployed, what is pending, how to verify
changes, and the conventions that must be followed. Detailed per-slice records
live in `docs/IMPLEMENTATION_STATUS.md`; this file is the map and the runbook.

The feature state described here corresponds to the SCIM 2.0 provisioning slice
(migration `025`) plus the documentation commits after it; use `git log` for the
exact tip.

---

## 1. Documentation discipline (standing rule)

Every completed change must update the Markdown documentation in the same
commit — not in a later catch-up commit. Minimum set:

| Change type | Documents to update |
| --- | --- |
| Any feature slice | `docs/IMPLEMENTATION_STATUS.md` — feature bullet + a new `### Validation record - <date>` entry |
| New/changed API or component | `docs/ARCHITECTURE.md` |
| New/changed table, column, migration | `docs/DATABASE_SCHEMA.md` and `docs/DEPLOYMENT.md` (head, migration list) |
| Env var, proxy, hosting or runtime behaviour | `docs/DEPLOYMENT.md`, `.env.example` (local file, git-ignored), `README.md` when user-visible |
| QA/test procedure | `docs/TESTING.md` |
| Roadmap status change | `docs/ROADMAP.md` and this file (`docs/HANDOVER.md`) |
| Production deploy/verification | `docs/IMPLEMENTATION_STATUS.md` — `### Production smoke - <date>` entry |
| Endpoint examples | `docs/API_EXAMPLES.md` |

After every push that reaches production, record a production smoke entry with
the deployed bundle/commit, the checks that passed and anything still pending.
Never describe a disabled or unverified feature as working.

---

## 2. What the system is

A multi-tenant school management platform:

- **Frontend**: React + Vite (JavaScript), installable PWA shell, English/Urdu
  with RTL, role-based navigation, admin/teacher/parent/student dashboards.
- **Backend**: FastAPI + SQLAlchemy 2, single modular monolith
  (`backend/app`), Alembic migrations, JWT auth, tenant-scoped queries.
- **Database**: PostgreSQL (Supabase in production; SQLite for local tests).
- **Optional**: Redis pub/sub for multi-instance chat, provider-independent AI,
  email/SMTP or webhook notifications, malware scanning adapter, self-hosted
  compose stack.

Architecture: `docs/ARCHITECTURE.md`. Schema: `docs/DATABASE_SCHEMA.md`.
Deployment: `docs/DEPLOYMENT.md`. Tests: `docs/TESTING.md`.

---

## 3. State at a glance

| Area | Status | Notes |
| --- | --- | --- |
| P0 foundation (tenancy, identity, roles, students, classes, chat, responsive UI) | Done | Includes session revoke, rate limiting, security headers |
| P0 installable PWA | Done | Manifest, icons, production-only worker, offline shell, precached hashed assets; `v3` cache with no-store navigations and update reload |
| P1 academic structure, guardians/parent portal, teacher workspace | Done | Campuses, sessions, sections, enrollments, verified links, assignments |
| P1 attendance, homework, exams | Done | Corrections workflow, meeting bookings, submissions and results |
| P1 announcements and notification delivery | Done (email) | Retry worker; SMS/WhatsApp/push providers pending |
| P1 finance and fee ledger | Done | Fee structures, invoices, payments, balances, per-currency summaries |
| P1 complaints, suggestions, feedback | Done | Tracking codes, SLA, attachments with malware-scan adapter |
| P2 AI assistant and chat-to-action | Done with mock provider | Human approval queue; real provider credentials pending |
| P2 SaaS plans and billing | Done manually | Plan catalogue, subscriptions, manual invoices, platform control plane; payment gateway pending |
| P2 self-hosted installer and update channel | Done | Compose stack, installer, read-only update manifest; signature/rollout hardening pending |
| P2 advanced analytics and observability | Done | Tenant aggregates, per-process metrics, no tenant data in metrics |
| P2 enterprise controls | **Done (verification pending)** | IP allow-list (migration `023`) plus operator recovery CLI, OIDC SSO (migration `024`), SCIM 2.0 provisioning (migration `025`) and TOTP MFA (migration `026`) implemented; automated retention/SIEM pending; signed-in allow-list/OIDC/SCIM/MFA production verification still needs administrator credentials |
| Scheduled encrypted backups | **Done** | Daily GitHub Actions `pg_dump` of production public schema, `age`-encrypted before artifact upload (30-day retention); restore-drill scripts verified on 2026-12-19 against a throwaway `postgres:17` container |
| Production database | **Revision `026` (head)** | Migrated `025 -> 026` on 2026-12-19 after a fresh `pg_dump` to `E:\SMS-backups\before-026.dump` and rehearsals in throwaway containers; `alembic current` reports `026 (head)` and the five MFA tables exist. Remaining: allow-list block test, real OIDC provider, SCIM with a real IdP, signed-in/owner MFA verification |

Current numbers: **172 backend tests passing**, frontend build passing,
`check:i18n` at **392 static literals with 0 missing Urdu entries**.

---

## 4. Completed work (detailed)

### 4.1 Foundation, identity and security

- Tenant creation, `X-Tenant-Id` switching with active-membership verification,
  JWT access tokens, token versioning for session revoke.
- Role/permission/delegation engine: system permissions, seeded school roles,
  custom roles with a permission matrix, school-scoped delegated grants with
  mandatory reasons and expiry.
- Registration and login rate limits stored in the database (shared across
  serverless instances), single-use hashed email-verification and
  password-reset codes.
- API security headers, HSTS in production, request-id propagation, explicit
  CORS allow-list, `/api/v1/health` and `/api/v1/health/ready`.
- Admin user lifecycle (create/update/deactivate), audit log with filters and
  CSV export, delegation center.
- Frontend bearer token kept in `sessionStorage` (secure-cookie migration still
  outstanding).
- Auth refresh hardening: only an explicit `401`/`403` from `/api/v1/auth/me`
  for the still-current token clears the local session. `403` (suspended or
  inactive membership, or blocked network) clears the unusable token and shows a
  clear bilingual suspended/blocked message in the sign-in dialog and page
  banner; network/5xx errors, auxiliary data failures and stale token responses
  keep the signed-in session, and blocked sign-in attempts show the same message
  in the dialog instead of a browser alert.

### 4.2 School operations

- Students, classes, campuses, academic sessions (single active session),
  sections and enrollments.
- Guardian links with pending/verified/rejected/revoked lifecycle, parent
  portal, privacy rules for linked children.
- Teacher assignments per class/subject and teacher workspace.
- Attendance with teacher/admin marking, parent/student read-only views,
  correction requests and review, meeting slot booking with duplicate guards.
- Homework, submissions, exams and results.
- Announcements with draft/publish/archive, class targeting and notification
  delivery rows; retry worker with backoff and idempotent dispatch.
- Finance: fee structures, idempotent bulk invoices, payments, balances,
  per-currency summaries.
- Complaints (tracking codes, manager assignment, SLA, rejection rules),
  suggestions with votes/responses, parent feedback surveys, private complaint
  attachments with magic-byte validation and an opt-in malware scanner.
- Chatboard: conversations, membership lifecycle (active/removed), REST
  broadcast, optional WebSocket transport with origin/token checks, optional
  Redis backplane, REST polling fallback on serverless.

### 4.3 SaaS, operations and frontend

- Plans (`free`/`starter`/`growth`), one current subscription per tenant,
  opt-in student/staff limit enforcement, manual invoices with append-only
  billing events, platform-administrator control plane across tenants.
- Self-hosted stack (`docker-compose.selfhost.yml`), installer
  (`scripts/selfhost/install.py`), version/doctor/update endpoints, operator CLI
  and `scripts/selfhost/update.py` (backup + rebuild + migrate).
- Analytics aggregates, per-process metrics with route-template labels, version
  reporting.
- Role-based dashboards and navigation, admin settings, English/Urdu dictionary
  with RTL, Urdu typography.
- Installable PWA: `frontend/public/manifest.webmanifest`, 192/512/maskable and
  apple-touch icons, `frontend/public/sw.js` registered only in production
  builds. The worker precaches the shell HTML plus the hashed script/style files
  it references, deletes stale `/assets/` entries, serves hashed assets
  cache-first, never caches `/api/*`, `/health`, `/sw.js` or cross-origin
  traffic, and serves the cached shell for navigation failures and hosting 5xx.
  Cached responses are rebuilt with `ignoreVary` and a reduced header set so
  `Vary: Origin` / `Content-Encoding` cannot break CORS module requests.

### 4.4 Tenant IP allow-list (migration `023`)

- `backend/app/core/ip_access.py`: IPv4/IPv6/CIDR parsing and canonicalisation
  (`/32`, `/128`), deduplication, 100-entry cap, client-IP resolution, policy
  evaluation, HTTP enforcement, WebSocket helper, and a schema-compatibility
  loader.
- `GET`/`PUT /api/v1/security/ip-allowlist` behind `school.settings.update`.
  Enabling requires the caller's current IP to be listed (anti-lockout); a
  blocked address cannot read or change the policy.
- Enforcement in `dependencies.current_context` for every authenticated tenant
  route, and in the chat WebSocket handshake before accepting a socket.
- Client address: socket peer by default; `TRUST_PROXY_HEADERS=true` makes the
  first valid `X-Forwarded-For` (or `X-Real-IP`) authoritative. Must stay off
  when clients can reach the API directly.
- Storage: `tenant_settings.ip_allowlist_enabled` (default false) and
  `ip_allowlist_json` (default `[]`) — migration `023`.
- Audit: `security.ip_allowlist_updated` with enabled flag, entry count and
  caller IP.
- Deploy-safe compatibility: the columns are ORM-deferred with server defaults,
  and the settings insert writes only base columns, so a database still at `022`
  keeps working; the endpoint reports `available: false` and `PUT` returns
  `503` until the migration is applied.
- Settings UI: admin-only panel with toggle, entries textarea, current IP and
  allowed/blocked state, save, success/error notices, Urdu/RTL labels.
- Validation: 6 tests in `backend/tests/test_ip_allowlist.py`, full suite 148
  at the time, local API and UI QA, production smoke recorded in
  `docs/IMPLEMENTATION_STATUS.md`.

### 4.5 Tenant OIDC single sign-on (migration `024`)

- `backend/app/core/sso.py`: OIDC helpers (discovery/JWKS caches, PKCE, token
  exchange, asymmetric ID-token validation with `iss`/`aud`/`exp`/`nonce`,
  Fernet secret encryption derived from `JWT_SECRET`, domain/issuer/scope
  validation, `mock://local` outside production) and the schema-compatibility
  loader (`load_sso_config`).
- `backend/app/api/sso_routes.py`: admin `GET`/`PUT /api/v1/security/sso`
  (`school.settings.update`, secret never returned) and public
  `GET /auth/sso/{slug}`, `POST /auth/sso/{slug}/start`,
  `GET /auth/sso/callback`, `POST /auth/sso/exchange` (rate-limited start and
  exchange).
- `backend/app/models/sso_models.py`: `tenant_sso_configs`,
  `sso_login_states`, `sso_exchange_codes` — migration `024`.
- Flow: authorization-code + PKCE, single-use hashed state and nonce, JWKS
  validation, mandatory allowed email domains, JIT off by default and never
  `school_admin`, inactive users/memberships rejected, single-use exchange code
  traded for the normal JWT. Audit rows: `auth.sso_login`,
  `auth.sso_jit_provisioned`, `security.sso_updated`.
- Frontend: login school-slug SSO entry, `?sso_code`/`?sso_error` handling
  (StrictMode-safe single consumption), Settings SSO panel with Urdu/RTL labels;
  46 new Urdu entries (321 literals, 0 missing).
- Deploy-safe compatibility: before migration `024` the config endpoint reports
  `available: false`, `PUT` and start return `503` naming migration `024`, and
  all existing routes keep working.
- Validation: 6 tests in `backend/tests/test_sso.py`, full suite **154 passed**,
  local API and browser QA, production smoke recorded in
  `docs/IMPLEMENTATION_STATUS.md`.

### 4.6 Tenant SCIM 2.0 provisioning (migration `025`)

- `backend/app/core/scim.py`: token generation/hashing (`scim_` prefix, SHA-256
  digest), SCIM schema constants, simple filter and pagination parsing, and the
  SCIM Error helper.
- `backend/app/api/scim_routes.py`: admin `GET /api/v1/security/scim`,
  `POST /api/v1/security/scim/token` (generate/rotate, one-time plaintext) and
  `DELETE /api/v1/security/scim/token` behind `school.settings.update`; SCIM
  endpoints `/scim/v2/ServiceProviderConfig`, `/scim/v2/Users` and
  `/scim/v2/Groups` with per-tenant Bearer auth, `application/scim+json`,
  standard Error responses and IP allow-list enforcement.
- `backend/app/models/scim_models.py`: `tenant_scim_configs` (enabled,
  `token_hash`, `token_prefix`, created/updated metadata) — migration `025`.
- Users map to `users` + `memberships` + `user_roles`: primary role from the
  role extension (`urn:unified-school:scim:schemas:extension:role:1.0`) or
  `roles[0]`, default `student`, allowed roles `student`/`teacher`/`parent`/
  `accountant`/`receptionist`, never `school_admin`; the existing school
  administrator cannot be modified through SCIM. Guardian extension
  (`urn:unified-school:scim:schemas:extension:guardian:1.0`) creates verified
  `ParentStudentLink` rows for parents and revokes removed links without
  deleting them. `DELETE` and `active: false` set membership `inactive` and never
  hard-delete users or history.
- Groups map to `roles` + `user_roles`: system roles cannot be renamed/deleted,
  `school_admin` is read-only, custom groups can be renamed and deleted only
  when empty. Filters (`userName`, `emails.value`, `displayName`,
  `name.formatted`, `active`, `id`; `displayName`/`id` for groups) and
  `startIndex`/`count` pagination; PATCH requires the PatchOp schema; PUT
  replaces provided attributes. Writes audited (`scim.user_created`,
  `scim.user_updated`, `scim.user_deactivated`, `scim.user_reactivated`,
  `scim.guardian_links_updated`, `scim.group_created`, `scim.group_updated`,
  `scim.group_deleted`, `security.scim_token_rotated`,
  `security.scim_token_revoked`).
- Frontend: Settings SCIM 2.0 provisioning panel (base URL, status, token prefix
  and creation time, generate/rotate/revoke with confirmation dialogs, one-time
  token display and copy button); 23 new Urdu entries (344 literals, 0 missing).
- Deploy-safe compatibility: before migration `025` the config endpoint reports
  `available: false`, admin writes and SCIM calls return `503` naming migration
  `025`, and every existing route keeps working.
- Validation: 8 tests in `backend/tests/test_scim.py`, full suite **162 passed**,
  local API and browser QA, production smoke recorded in
  `docs/IMPLEMENTATION_STATUS.md` once deployed.

### 4.7 Latest slice — production reliability and narrow-screen UI fixes

- Stale service-worker shell: `frontend/public/sw.js` cache is
  `unified-school-shell-v3`; navigation fetches use `cache: 'no-store'` so a
  deploy is not masked by HTTP cache. `frontend/src/main.jsx` registers with
  `updateViaCache: 'none'`, triggers `registration.update()` when the tab
  becomes visible, and reloads once on `controllerchange` only when an existing
  controller is replaced (first install does not reload).
- Auth refresh hardening: `App.jsx` tracks the active token in `tokenRef` and
  routes every token write through `applyToken`. `refresh(activeToken)` clears
  the session only on an explicit `401` from `/api/v1/auth/me` for the
  still-current token; network/5xx/403 errors and auxiliary `/students` or
  `/chat/conversations` failures keep the session, and stale responses from an
  older token are ignored.
- Runtime region: `vercel.json` adds `"regions": ["syd1"]`, placing the Vercel
  function in Sydney near the Supabase `ap-southeast-2` database.
- bcrypt compatibility: `bcrypt==4.0.1` is pinned in `backend/requirements.txt`
  and `pyproject.toml` so passlib 1.7.4 does not emit the bcrypt version
  warning (`bcrypt.__about__` was removed in newer releases).
- Narrow-screen UI: `frontend/src/style.css` keeps topbar/actions and Sign in /
  Sign out buttons inside 300–375px LTR/RTL viewports, hides the Search button
  at ≤360px, sets settings helper paragraphs to `line-height:1.6` with
  `overflow-wrap:anywhere`, and wraps long callback URL code. `App.jsx` marks
  the Search button with `search-btn` for the narrow-screen rule.
- Validation: 162 backend tests, bcrypt 4.0.1 passlib check, `check:i18n` 344/0,
  production build, `node --check sw.js`, JSON check and local browser QA at
  300/320/375px in English/Urdu RTL recorded in `docs/IMPLEMENTATION_STATUS.md`.
- Production smoke: commit `9abf423` deployed; production serves
  `assets/index-B13w92il.js` / `assets/index-BlgRqAYT.css`, `sw.js` v3 with
  update-safe headers, browser cache `unified-school-shell-v3` containing the
  current shell/assets, API health `200` in region `syd1` and SCIM schema
  present (`401 Invalid SCIM bearer token` for a dummy token). Full record is in
  `docs/IMPLEMENTATION_STATUS.md`.

### 4.8 Latest slice — MFA, allow-list recovery CLI and encrypted backups

- **MFA (migration `026`)**: `backend/app/core/mfa.py` implements RFC 6238 TOTP
  (skew window, per-time-step replay protection), Fernet encryption reusing the
  SSO client-secret helper keyed from `JWT_SECRET`, ten single-use SHA-256
  recovery codes, single-use `mfa_challenge` tokens (`typ="mfa_challenge"`,
  purpose `verify`/`enroll`, digest stored in `mfa_challenges`) and per-user
  code-attempt lockout (`mfa_attempt_lockouts`, `429` with `Retry-After`).
  `backend/app/api/mfa_routes.py` adds `GET /auth/mfa/status`, `POST
  /auth/mfa/setup`, `/auth/mfa/enable`, `/auth/mfa/verify`, `/auth/mfa/disable`,
  `/auth/mfa/recovery-codes/regenerate`, `GET`/`PUT /security/mfa`, `POST
  /users/{id}/mfa/reset` (same-tenant `school_admin`) and `POST
  /platform/users/{id}/mfa/reset` (platform admin). Password login and SSO
  exchange return an `mfa_challenge` instead of an access token for enrolled
  users, and an enrolment challenge (never permanent lockout) when a `required`
  tenant policy applies to unenrolled `school_admin`/`principal`/`accountant`
  roles; SSO applies local MFA unless the tenant enables `trust_idp_mfa`.
  Enable/disable bump `token_version`; disable and recovery-code regeneration
  require password plus a valid code; admin reset bans self-reset, bumps the
  target's `token_version`, clears secrets/codes/lockouts and audits
  `mfa.reset_by_admin`; there is no email self-reset. Audit entries never
  contain secrets/codes/tokens. Before migration `026` status reports
  `available: false` and MFA writes return `503` naming migration `026`. The
  frontend adds Settings → Two-step verification (MFA), School MFA policy, user
  reset and a login code step; the QR code renders locally as inline SVG via
  `qrcode-generator` (no external requests/CSP change) with a manual-key
  fallback, recovery-codes screen and Urdu/RTL labels.
- **Operator allow-list recovery CLI**: `backend/app/cli/selfhost.py` adds
  `disable-ip-allowlist --tenant-id <id>` / `--tenant-name <name>`; it disables
  only the target tenant's rule, preserves stored entries, is idempotent and
  audits `security.ip_allowlist_disabled_by_operator` (`actor_id=null`,
  metadata `source="operator_cli"`). Unknown/ambiguous names or a database
  before migration `023` exit `2` without changes.
- **Scheduled encrypted backups and restore drills**:
  `.github/workflows/scheduled-backup.yml` runs daily (and on dispatch)
  `pg_dump --format=custom --schema=public --no-owner --no-privileges` using the
  `BACKUP_DATABASE_URL` secret, refuses dumps smaller than 4096 bytes or without
  a `TABLE DATA public` TOC entry, encrypts with `age` to the
  `BACKUP_AGE_RECIPIENT` secret before upload, uploads only the `.age` artifact
  with 30-day retention, fails loudly on missing secrets and never echoes
  secrets. Age private identity is kept outside the repo at
  `E:\SMS-backups\age-key.txt`; `scripts/ops/restore_drill.ps1` and
  `restore_drill.sh` restore plaintext or encrypted dumps into a throwaway
  `postgres:17` container (three consecutive `pg_isready` probes), print the
  Alembic revision, user count and public table count, and always remove the
  container.
- Validation: 7 MFA tests + 3 CLI tests (full suite **172 passed**),
  `check:i18n` 392 literals/0 missing, production build
  `assets/index-MliDr2Nb.js` / `assets/index-C87DToBX.css`, throwaway-container
  rehearsals, restore-drill plaintext/encrypted validation and production
  migration `025 -> 026` recorded in `docs/IMPLEMENTATION_STATUS.md`.
- Production smoke (2026-12-19): commit `f0e6217` deployed and served
  `assets/index-MliDr2Nb.js` / `assets/index-C87DToBX.css`; health/ready `200`,
  unauthenticated MFA/security routes `401`, dummy SCIM token
  `401 Invalid SCIM bearer token`, `X-Vercel-Id` contains `syd1`, browser load
  with 0 console errors; full record in `docs/IMPLEMENTATION_STATUS.md`.

---

## 5. Deployed environment

| Item | Value |
| --- | --- |
| Frontend (Vercel) | `https://unified-school-sohaibahmedgondal-4578.vercel.app` |
| API (Vercel) | `https://unified-school-two.vercel.app` |
| Production frontend bundle at handover | `assets/index-MliDr2Nb.js` and `assets/index-C87DToBX.css` (MFA / allow-list CLI / encrypted-backup slice) |
| Production function region | `syd1` (`vercel.json` `"regions": ["syd1"]`; `X-Vercel-Id` shows `syd1`) |
| Supabase project ref | `lzfeguvzajqttqzqzrrv` |
| Production DB revision | `026` (head), migrated `025 -> 026` on 2026-12-19 via the Supabase session pooler after a fresh `pg_dump` (`E:\SMS-backups\before-026.dump`) and throwaway-container rehearsals; five MFA tables verified |
| Scheduled production backups | GitHub Actions `scheduled-backup.yml` daily at `02:17 UTC`; secrets `BACKUP_DATABASE_URL` and `BACKUP_AGE_RECIPIENT` set; age private identity at `E:\SMS-backups\age-key.txt` (outside repo, owner must preserve/back it up offline) |
| Local CI | GitHub Actions `ci.yml`: backend pytest, frontend i18n + build |

Both Vercel projects auto-deploy from `main`. A push therefore changes
production; verify after every push (health, bundle hash, key routes).

### Known production facts

- API docs/OpenAPI are disabled in production; `/openapi.json` returns the
  frontend HTML. Use the local API for schema inspection.
- Vercel serverless cannot host long-lived WebSockets: leave `VITE_WS_URL` and
  `REDIS_URL` unset there; the frontend falls back to REST polling.
- The API only sees the Vercel edge address, so `TRUST_PROXY_HEADERS=true` is
  required for a meaningful IP allow-list there (Vercel overwrites
  `X-Forwarded-For`).
- Production sign-in credentials are not stored in this repository or in this
  document. Production is at Alembic revision `026` (head): migrated
  `025 -> 026` on 2026-12-19 via the Supabase session pooler after a fresh
  production `pg_dump` (`E:\SMS-backups\before-026.dump`) and throwaway-container
  rehearsals; the five MFA tables were verified in production. Earlier `024`/
  `025` migrations were applied the same way and the 2026-12-18 SCIM check
  (`401 Invalid SCIM bearer token` for a dummy token) agrees with the lineage.
  Signed-in allow-list/OIDC/SCIM/MFA verification still needs production
  administrator credentials and provider configuration. Still pending:
  allow-list block test from another network, real OIDC provider, SCIM with a
  real IdP, owner-signed-in MFA enrolment check.
- Scheduled production backups: the daily GitHub Actions workflow uses the
  `BACKUP_DATABASE_URL` (session pooler `aws-0-ap-southeast-2:5432`) and
  `BACKUP_AGE_RECIPIENT` repository secrets (both set). The age **private**
  identity is outside the repo at `E:\SMS-backups\age-key.txt`; copy it to
  offline storage and never commit it. Without it encrypted artifacts cannot be
  restored.
- OIDC SSO needs `SSO_CALLBACK_BASE_URL`/`SSO_FRONTEND_URL` only when the public
  origins differ from the request base/first `CORS_ORIGINS`; the production
  frontend and API origins are different hosts, so set `SSO_FRONTEND_URL` to the
  frontend origin before enabling a real provider. Rotating `JWT_SECRET`
  invalidates stored SSO client secrets.

### Recent commits

| Commit | Summary |
| --- | --- |
| `f0e6217` | feat: add MFA, allow-list recovery CLI and encrypted backups |
| `b497847` | fix: show suspended-account message and correct production DB docs |
| `eac631d` | docs: record 2026-12-18 production reliability smoke |
| `9abf423` | fix: harden PWA updates, auth refresh, region and narrow UI |
| `e01a126` | docs: record SCIM 2.0 production smoke |
| `050f388` | fix: route `/scim/v2` to the API on Vercel and nginx |
| `d57fcf8` | feat: add tenant SCIM 2.0 provisioning with deploy-safe migration guard |
| `415b2b4` | docs: record OIDC SSO production smoke |
| `3caf7d4` | feat: add tenant OIDC SSO with deploy-safe migration guard |
| `05bd2b3` | docs: describe enterprise controls as incremental |
| `c014576` | docs: finalize handover commit references |
| `6a12164` | docs: add handover guide and refresh all project docs |
| `8052af3` | docs: record IP allow-list production smoke |
| `89ab289` | feat: add tenant IP allow-list with deploy-safe migration guard |
| `7fc233e` | docs: record PWA build, offline and production validation |
| `f38035a` | feat: complete installable PWA shell |

---

## 6. Local development and QA runbook

### Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q          # full suite, ~5 minutes
```

Run the API (SQLite QA database example):

```powershell
cd backend
$env:DATABASE_URL='sqlite:///C:/Users/<you>/AppData/Local/Temp/opencode/qa_local.db'
$env:APP_ENV='development'
$env:JWT_SECRET='<local-only-secret>'
$env:CORS_ORIGINS='http://localhost:5173,http://127.0.0.1:5173'
$env:TRUST_PROXY_HEADERS='true'   # needed to QA the IP allow-list via X-Forwarded-For
$env:AI_PROVIDER='mock'
$env:BILLING_PROVIDER='disabled'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Migrations from the repository root (note the `alembic.ini` location):

```powershell
$env:PYTHONPATH="$PWD\backend"
$env:DATABASE_URL='<sqlalchemy url>'
.\backend\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe -m alembic -c alembic.ini heads
```

### Frontend

```powershell
cd frontend
npm run check:i18n      # fails on any missing Urdu entry
npm run build
npm run dev -- --port 5173 --host 127.0.0.1
```

PWA verification must use the production build (`npm run build` +
`npm run preview -- --port 4173`), never the dev server, because the worker is
registered only when `import.meta.env.PROD`.

### Manual QA accounts

Create them through the API (`POST /api/v1/auth/register` for the first
administrator, then `POST /api/v1/users` for teacher/parent/student) or reuse a
local-only QA database. Do not commit credentials, tokens or `.env` files.

---

## 7. Pending work

### 7.1 Remaining production verification

The production Alembic revision was migrated to `026` (head) on 2026-12-19
via the Supabase session pooler (`Running upgrade 025 -> 026, tenant
multi-factor authentication (TOTP) tables`). Before the upgrade a fresh
production public-schema dump was taken to `E:\SMS-backups\before-026.dump` and
verified with the restore drill (`alembic_version=025`, `users=1`,
`public_tables=58`), and the dump was restored into a throwaway `postgres:17`
container for the `025 -> 026` rehearsal and a real-Postgres MFA API smoke. The
2026-12-18 smoke confirming that a dummy SCIM bearer token returns `401 Invalid
SCIM bearer token` (not the migration-`025` `503`) agrees with the lineage.
Earlier smoke entries that recorded revision `022` reflect the HTTP
compatibility checks before the manual database verification and are
superseded.

Remaining production verification with administrator credentials:
1. Confirm the API project has `TRUST_PROXY_HEADERS=true` and
   `SSO_FRONTEND_URL=<production frontend origin>` (the frontend and API are on
   different Vercel hosts), and set `SCIM_BASE_URL` to the public API origin if
   the request base URL is not already the right host; redeploy if the
   environment changed.
2. Sign in as a school administrator, open Settings → IP allow-list, enable it
   with the current IP included, then run the **allow-list block test from
   another network** (`403` expected) and disable it afterwards.
3. Configure and verify a **real OIDC provider** in Settings → Single sign-on
   (OIDC); do not enable the mock provider in production.
4. Connect SCIM to a **real IdP** (generate a token in Settings → SCIM 2.0
   provisioning, configure the provider with the base URL and token, verify
   Users/Groups provisioning, then rotate or revoke as needed).
5. Sign in with the owner's account, open Settings → Two-step verification
   (MFA), enrol an authenticator, confirm the local QR code and one-time
   recovery codes, then verify a two-step sign-in (admin reset path only if
   needed). Keep production testing to the owner account; do not create test
   tenants or data in production.
6. Confirm `/api/v1/health` and normal tenant screens still work, record a
   `### Production smoke - <date>` entry in `docs/IMPLEMENTATION_STATUS.md`
   and commit/push it.

If another database is behind `026`, apply the idempotent migrations with
Alembic against the Supabase session pooler (port `5432`):

```powershell
$env:PYTHONPATH="$PWD\backend"
$env:DATABASE_URL='postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres'
.\backend\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
```

The direct host `db.<project-ref>.supabase.co` may not resolve (some projects
disable direct IPv4); use the session pooler shown in the Supabase dashboard.
Never use the transaction pooler (port `6543`) for schema changes. Migrations
`023`, `024`, `025` and `026` are idempotent; their DDL is in
`alembic/versions/`.

### 7.2 P2 enterprise controls (next roadmap items)

Choose one slice at a time and follow the documentation discipline above.

**A. OIDC single sign-on — implemented (migration `024`).** Production schema
is at revision `026` (head). Pending only a real OIDC provider (issuer, client
ID/secret, allowed domains, default role, `SSO_FRONTEND_URL`) and its signed-in
verification. SAML remains a later option.

**B. SCIM 2.0 provisioning — implemented (migration `025`).** Production schema
is at revision `026` (head). Pending SCIM with a real IdP and signed-in
verification (create a token in Settings, configure the provider with the token
and base URL, then verify provisioning).

**C. Multi-factor authentication — implemented (migration `026`).**
Production schema is at revision `026` (head). Pending owner signed-in
enrolment/verification only; SSO applies local MFA unless a tenant explicitly
enables `trust_idp_mfa`.

**D. Automated retention and SIEM export**
- Retention policy table per data class (audit logs, notifications, messages,
  attachments, attendance), with dry-run, legal hold/exemptions and a scheduled
  worker (CLI or cron) that is idempotent and audited.
- Export pipeline (CSV/JSON + HMAC-signed webhook) for audits; never export
  secrets. Tests: boundary dates, hold exclusions, idempotent reruns.

### 7.3 Other known gaps (from `docs/IMPLEMENTATION_STATUS.md`)

- Full Urdu translation of the remaining module bodies (core screens are done).
- Scope-aware permissions and delegation enforcement beyond school scope;
  classic screens still use legacy role checks.
- Configured SMS/WhatsApp/push providers and a phone/device recipient directory.
- Production malware-scanning engine (`ATTACHMENT_SCAN_PROVIDER=clamav` with a
  clamd endpoint; fail-closed is implemented).
- Real AI provider credentials; AI reports do not yet consume exam results; the
  background AI job/retry worker is pending.
- Real payment gateway (checkout, webhooks, renewals, proration, tax, dunning,
  receipts); limit enforcement covers student/staff counts only.
- Stage H: browser E2E/accessibility automation, dependency/container scanning,
  CSP reporting, external penetration test.
- Self-hosted update hardening: signed manifests, staged rollout, rollback and
  image retagging.
- PWA beyond the shell: Web Push, background sync, automated install/offline
  E2E.
- External security review before public launch. (MFA and encrypted scheduled
  backups with restore drills are now implemented; production email delivery
  remains unconfigured and no flow relies on email.)

---

### 7.4 Decisions needed from the product owner

1. Confirm the enterprise sequence after MFA/backups: automated retention/SIEM
   export next (SAML remains a later option).
2. Provide the identity provider details (issuer, client id/secret, allowed
   email domains, default role) for the first real OIDC integration and confirm
   whether JIT provisioning is wanted for that provider.
3. Decide retention windows per data class (audit logs, notifications, messages,
   attachments, attendance) and whether a legal hold is required.
4. Confirm whether `TRUST_PROXY_HEADERS=true`, `SSO_FRONTEND_URL` and
   `SCIM_BASE_URL` are set on the API project (production database revision
   `026` head was migrated on 2026-12-19).
5. Confirm the first real providers to configure: AI, email/SMTP, payment
   gateway, malware scanning.
6. Store `E:\SMS-backups\age-key.txt` offline in a safe place (and decide
   whether to raise the 30-day backup artifact retention up to 90 days).

---

## 8. Per-change checklist (definition of done)

1. Keep changes additive and backward compatible; never make a disabled feature
   look enabled.
2. Tenant-scope every query; use `require_permission` for new admin actions;
   write audit rows for security-relevant changes; never log secrets.
3. Backend: add tests (including a cross-tenant case and an error path); run
   the full suite.
4. Frontend: add Urdu entries for every new static literal; run
   `check:i18n` and `build`; verify the screen manually in both languages and
   RTL, with a clean console.
5. If schema changed: write an idempotent Alembic migration, update
   `DATABASE_SCHEMA.md`, `DEPLOYMENT.md` (head + list) and `.env.example`.
6. Update `IMPLEMENTATION_STATUS.md` (feature bullet + validation record) and
   every other affected document in the same commit.
7. Commit + push one logical change; wait for Vercel; smoke-test production
   (`/api/v1/health`, bundle hash, changed routes) and record it.
8. Never paste credentials into chat, docs or source. Confirm destructive
   operations (data deletion, forced worktree removal, production rollback)
   before running them.

---

## 9. Risks and limitations worth knowing

- **Production database at `026` (head)**: migrated `025 -> 026` on 2026-12-19
  via the Supabase session pooler after a fresh `pg_dump` and throwaway
  rehearsals; five MFA tables verified. Still pending: allow-list block test
  from another network, real OIDC provider, SCIM with a real IdP, owner-signed-in
  MFA check. If a deployment points at an older database (before `026`), MFA
  status reports `available: false` and MFA writes return `503` naming migration
  `026`; allow-list/SSO/SCIM similarly remain inert with conservative
  compatibility responses.
- **MFA secret key and lockout**: TOTP secrets (active and pending) use Fernet
  encryption keyed from `JWT_SECRET`; rotating `JWT_SECRET` makes stored MFA
  secrets unreadable until affected users get an administrator reset and
  re-enrol (same for SSO client secrets). Lost devices require another
  `school_admin` in the tenant or a platform administrator to reset; no email
  self-reset. Repeated invalid codes lock the user for `MFA_LOCKOUT_MINUTES`.
  A `required` policy forces unenrolled `school_admin`/`principal`/`accountant`
  users into enrolment after sign-in, which is intentional and finite.
- **Backup encryption key**: the age private identity lives outside the repo at
  `E:\SMS-backups\age-key.txt` and is not in GitHub. Back it up offline; losing
  it makes all `.dump.age` artifacts unrecoverable. `BACKUP_DATABASE_URL`
  (session-pooler libpq URL) and `BACKUP_AGE_RECIPIENT` must stay set as
  repository secrets. Artifacts expire after 30 days (raise to 90 if wanted).
- **PWA shell upgrades**: the v3 worker calls `skipWaiting()`/`clients.claim()`,
  and an existing controlled page reloads once on `controllerchange`; `/sw.js`
  stays `Cache-Control: max-age=0, must-revalidate`, and `updateViaCache: 'none'`
  plus visibility-triggered updates avoid stale shells after a deploy.
- **Vercel region**: `vercel.json` pins `syd1` to match Supabase
  `ap-southeast-2`. If the database moves, update `"regions"` and verify the
  function-region part of `X-Vercel-Id` after deploy.
- **Bcrypt pin**: keep `bcrypt==4.0.1` in both `backend/requirements.txt` and
  `pyproject.toml` while passlib is `1.7.4`; newer bcrypt 4.x wheels trigger the
  passlib version-reading warning.
- **SCIM token**: only the SHA-256 digest and prefix are stored; the plaintext is
  shown once. Rotating or revoking takes effect immediately, so the identity
  provider must be updated after rotation. SCIM never hard-deletes users or
  groups with members and supports one simple filter expression per request.
- **SSO secret key**: client secrets are encrypted with a key derived from
  `JWT_SECRET`; rotating it requires re-entering stored secrets. SSO is off
  until an administrator configures and enables it.
- **Per-request policy lookup**: enforcement adds one settings query per
  authenticated request; consider a short-lived cache if load becomes an issue.
- **Self-lockout recovery**: a blocked administrator needs an allowed network or
  a database edit (`tenant_settings.ip_allowlist_enabled = false`).
- **Sign-in is not IP-restricted** by design (policy is tenant data). Add
  pre-auth enforcement only with a documented recovery path.
- **Tokens in `sessionStorage`**: still readable by XSS; secure-cookie migration
  is outstanding.
- **Serverless**: no long-lived WebSockets; chat uses REST polling in
  production unless a separate API process is used.
- **Metrics are per-process** and must stay free of tenant data.
- **Manual QA only** for PWA install/offline and bilingual UX; no browser E2E
  runner yet.
- **`.env.example` is git-ignored** (`.gitignore` has `.env*`), so it is a local
  reference only; production values live in Vercel/Supabase settings.

---

## 10. Where things live

| Path | Purpose |
| --- | --- |
| `backend/app/api/routes.py` | Most HTTP/WebSocket routes (large file; follow existing patterns) |
| `backend/app/core/` | Config, security, authorization, IP access, SSO and SCIM helpers, platform helpers |
| `backend/app/api/sso_routes.py` | OIDC SSO admin and public routes |
| `backend/app/models/sso_models.py` | SSO tables (migration `024`) |
| `backend/app/api/scim_routes.py` | SCIM admin token and `/scim/v2` provisioning routes |
| `backend/app/core/scim.py` | SCIM token hashing, schema constants, filter/pagination and error helpers |
| `backend/app/models/scim_models.py` | SCIM configuration table (migration `025`) |
| `backend/app/api/mfa_routes.py` | MFA status, setup, enable, verify, disable, recovery-code, policy and admin-reset routes |
| `backend/app/core/mfa.py` | TOTP generation/verification, Fernet encryption, recovery codes, challenge/lockout helpers |
| `backend/app/models/mfa_models.py` | MFA tables (migration `026`) |
| `backend/app/cli/selfhost.py` | Operator CLI including `disable-ip-allowlist` recovery |
| `scripts/ops/restore_drill.ps1`, `restore_drill.sh` | Restore dumps (plain/age) into a throwaway `postgres:17` container and print evidence |
| `.github/workflows/scheduled-backup.yml` | Daily encrypted production `pg_dump` upload |
| `backend/app/modules/` | Feature modules, upgrade models, notification/attachment/selfhost logic |
| `backend/app/models/models.py` | Core ORM models (tenant settings, users, roles, students, chat) |
| `backend/app/schemas.py` | Pydantic request/response models |
| `backend/app/dependencies.py` | Auth context, tenant membership, IP enforcement |
| `alembic/versions/` | Migrations `001`–`026` (head `026`) |
| `frontend/src/App.jsx` | Main SPA (views, state, API calls) |
| `frontend/src/QrCode.jsx` | Local inline-SVG QR renderer for MFA enrolment (no external requests) |
| `frontend/src/i18n.js`, `frontend/scripts/check-i18n.mjs` | Urdu dictionary and literal check |
| `frontend/public/` | Manifest, service worker, icons |
| `frontend/nginx.conf`, `vercel.json` | Hosting headers, `/scim/` proxy/rewrite and SPA rewrites |
| `scripts/selfhost/` | Installer/update tooling |
| `docker-compose.selfhost.yml` | Production compose stack |
| `docs/` | All project documentation (this file is the entry point) |

---

## 11. First-day actions for the next maintainer

1. Read this file, `docs/IMPLEMENTATION_STATUS.md` (latest validation records)
   and `docs/ROADMAP.md`.
2. Run the backend suite and the frontend checks locally; confirm **172 tests**
   and a clean build.
3. Production database revision is `026` (head) — migrated `025 -> 026` on
   2026-12-19 via the Supabase session pooler after a fresh `pg_dump` and
   throwaway rehearsals. Remaining pending: allow-list block test from another
   network, real OIDC provider, SCIM with a real IdP, owner-signed-in MFA
   verification. Also confirm `TRUST_PROXY_HEADERS=true`, `SSO_FRONTEND_URL`
   and (if needed) `SCIM_BASE_URL` on the API project, then record the smoke
   entries.
4. Verify the scheduled backup secrets (`gh secret list -R asifgondal786/SMS`)
   and keep a safe offline copy of `E:\SMS-backups\age-key.txt`.
5. Pick the next enterprise slice (automated retention/SIEM export), confirm the
   sequence with the product owner, then implement one slice at a time with the
   checklist in section 8.
