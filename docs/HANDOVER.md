# Handover and operating guide

Last updated: **2026-12-16**
Repository: `github.com/asifgondal786/SMS` (branch `main`)
Feature state: commit `89ab289` plus the documentation commits that follow it

This document is the single entry point for a new maintainer or coding agent. It
summarises what is built, what is deployed, what is pending, how to verify
changes, and the conventions that must be followed. Detailed per-slice records
live in `docs/IMPLEMENTATION_STATUS.md`; this file is the map and the runbook.

The feature state described here corresponds to commit `89ab289` (the IP
allow-list slice) plus the documentation commits after it; use `git log` for the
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
| P0 installable PWA | Done | Manifest, icons, production-only worker, offline shell, precached hashed assets |
| P1 academic structure, guardians/parent portal, teacher workspace | Done | Campuses, sessions, sections, enrollments, verified links, assignments |
| P1 attendance, homework, exams | Done | Corrections workflow, meeting bookings, submissions and results |
| P1 announcements and notification delivery | Done (email) | Retry worker; SMS/WhatsApp/push providers pending |
| P1 finance and fee ledger | Done | Fee structures, invoices, payments, balances, per-currency summaries |
| P1 complaints, suggestions, feedback | Done | Tracking codes, SLA, attachments with malware-scan adapter |
| P2 AI assistant and chat-to-action | Done with mock provider | Human approval queue; real provider credentials pending |
| P2 SaaS plans and billing | Done manually | Plan catalogue, subscriptions, manual invoices, platform control plane; payment gateway pending |
| P2 self-hosted installer and update channel | Done | Compose stack, installer, read-only update manifest; signature/rollout hardening pending |
| P2 advanced analytics and observability | Done | Tenant aggregates, per-process metrics, no tenant data in metrics |
| P2 enterprise controls | **Partial** | IP allow-list implemented (migration `023`); SSO, SCIM, retention/SIEM pending |
| Production database | **Revision `022`** | Migration `023` not yet applied; feature reports `available: false` until then |

Current numbers: **148 backend tests passing**, frontend build passing,
`check:i18n` at **296 static literals with 0 missing Urdu entries**.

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

### 4.4 Latest slice — tenant IP allow-list (migration `023`)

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
- Validation: 6 tests in `backend/tests/test_ip_allowlist.py`, full suite 148,
  local API and UI QA, production smoke recorded in
  `docs/IMPLEMENTATION_STATUS.md`.

---

## 5. Deployed environment

| Item | Value |
| --- | --- |
| Frontend (Vercel) | `https://unified-school-sohaibahmedgondal-4578.vercel.app` |
| API (Vercel) | `https://unified-school-two.vercel.app` |
| Production frontend bundle at handover | `assets/index-IWcSIyW6.js` |
| Supabase project ref | `lzfeguvzajqttqzqzrrv` |
| Production DB revision | `022` (migration `023` pending) |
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
  document. The production database is at revision `022`, so the allow-list is
  not yet usable in production.

### Recent commits

| Commit | Summary |
| --- | --- |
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

### 7.1 Immediate production step — apply migration `023`

The feature is deployed but inert until the production database knows the two
columns.

**Preferred — Alembic against the Supabase session pooler (port `5432`):**

```powershell
$env:PYTHONPATH="$PWD\backend"
$env:DATABASE_URL='postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres'
.\backend\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
```

The direct host `db.<project-ref>.supabase.co` may not resolve (some projects
disable direct IPv4); use the session pooler shown in the Supabase dashboard.
Never use the transaction pooler (port `6543`) for schema changes.

**Alternative — Supabase SQL editor (only if Alembic is unavailable).** The
migration is idempotent and equivalent to:

```sql
ALTER TABLE tenant_settings
  ADD COLUMN IF NOT EXISTS ip_allowlist_enabled boolean NOT NULL DEFAULT false;
ALTER TABLE tenant_settings
  ADD COLUMN IF NOT EXISTS ip_allowlist_json text NOT NULL DEFAULT '[]';
UPDATE alembic_version SET version_num = '023' WHERE version_num = '022';
```

Only run the `UPDATE` if the two columns were actually created by that
statement, so Alembic history stays truthful.

**After the migration:**

1. Ensure the API project has `TRUST_PROXY_HEADERS=true` and redeploy if the
   environment changed.
2. Sign in as a school administrator, open Settings → IP allow-list. It must
   report `available: true` and the current IP.
3. Enable with the current IP included; confirm `Allowed`, a success notice and
   an audit entry. Test a different `X-Forwarded-For` value → `403`; blocked
   callers cannot read or disable the policy. Disable afterwards.
4. Confirm `/api/v1/health` and normal tenant screens still work.
5. Record a `### Production smoke - <date>` entry in
   `docs/IMPLEMENTATION_STATUS.md` and commit/push it.

### 7.2 P2 enterprise controls (next roadmap items)

Choose one slice at a time and follow the documentation discipline above.

**A. OIDC single sign-on (recommended next)**
- Tenant identity settings (issuer, client id, client secret reference, allowed
  email domains, default role, JIT provisioning on/off) with admin UI and audit.
- `/auth/sso/start` + `/auth/sso/callback` with state, nonce, PKCE and strict
  redirect allow-listing; validate `iss`/`aud`/`exp`/`nonce`; map the user to a
  tenant by configured domain; issue the existing JWT.
- Reject or require approval for unknown domains; never auto-join a tenant
  without an explicit rule. Tests: state mismatch, expired token, wrong
  audience, unknown domain, tenant isolation, disabled SSO. SAML is a later
  option.

**B. SCIM 2.0 provisioning**
- Per-tenant bearer token (hashed at rest, rotate/revoke), `/scim/v2/Users` and
  `/scim/v2/Groups` with `filter`, `startIndex/count`, `PATCH`, `DELETE` =
  deactivate (never hard-delete history).
- Map to memberships, roles and guardian links; audit every provisioning write;
  return SCIM error schemas. Tests: auth, filtering, pagination, deactivation,
  cross-tenant isolation.

**C. Automated retention and SIEM export**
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
- MFA, backup/restore drills and an external security review before public
  launch.

---

### 7.4 Decisions needed from the product owner

1. Confirm the enterprise sequence after the IP allow-list: OIDC SSO first
   (recommended), then SCIM, then retention/SIEM.
2. Provide the identity provider details (issuer, client id/secret storage,
   allowed email domains, default role) and decide whether unknown-domain users
   are rejected or require admin approval.
3. Decide retention windows per data class (audit logs, notifications, messages,
   attachments, attendance) and whether a legal hold is required.
4. Confirm the production migration window for `023` and whether
   `TRUST_PROXY_HEADERS=true` should be set on the API project now.
5. Confirm the first real providers to configure: AI, email/SMTP, payment
   gateway, malware scanning.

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

- **Production DB at `022`**: the allow-list is inert until migration `023`;
  the compatibility path is intentionally conservative.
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
| `backend/app/core/` | Config, security, authorization, IP access, platform helpers |
| `backend/app/modules/` | Feature modules, upgrade models, notification/attachment/selfhost logic |
| `backend/app/models/models.py` | Core ORM models (tenant settings, users, roles, students, chat) |
| `backend/app/schemas.py` | Pydantic request/response models |
| `backend/app/dependencies.py` | Auth context, tenant membership, IP enforcement |
| `alembic/versions/` | Migrations `001`–`023` (head `023`) |
| `frontend/src/App.jsx` | Main SPA (views, state, API calls) |
| `frontend/src/i18n.js`, `frontend/scripts/check-i18n.mjs` | Urdu dictionary and literal check |
| `frontend/public/` | Manifest, service worker, icons |
| `frontend/nginx.conf`, `vercel.json` | Hosting headers and SPA rewrites |
| `scripts/selfhost/` | Installer/update tooling |
| `docker-compose.selfhost.yml` | Production compose stack |
| `docs/` | All project documentation (this file is the entry point) |

---

## 11. First-day actions for the next maintainer

1. Read this file, `docs/IMPLEMENTATION_STATUS.md` (latest validation records)
   and `docs/ROADMAP.md`.
2. Run the backend suite and the frontend checks locally; confirm 148 tests and
   a clean build.
3. Apply migration `023` in production, set `TRUST_PROXY_HEADERS=true`, verify
   the allow-list end to end, and record the smoke entry.
4. Pick the next enterprise slice (SSO recommended), confirm the sequence with
   the product owner, then implement one slice at a time with the checklist in
   section 8.
