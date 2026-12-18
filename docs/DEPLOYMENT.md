# Vercel and Supabase deployment

The project deploys as one Vercel project: Vite serves the frontend, and a
FastAPI serverless function handles `/api/*`. PostgreSQL is hosted by Supabase.
The API connects to Postgres with a Supabase connection string. Supabase
publishable and secret API keys are not required by this application and must
not be added to the frontend.

## Function region near the database

`vercel.json` sets `"regions": ["syd1"]` so the Vercel Functions run in Sydney
(`syd1`), close to the Supabase project in `ap-southeast-2`. Every function
response carries `X-Vercel-Id` (for example `sin1::syd1::...`); confirm the
function region is `syd1` after a deploy and check API latency from the target
users. The region is project configuration, not an environment variable. If the
Supabase project is moved to another region, update the `regions` array to the
matching Vercel region and redeploy. Vercel's default for new projects is
`iad1` (Washington, D.C.), which adds unnecessary round-trip time to an
Australia-hosted database.

## Python dependency compatibility

Keep `bcrypt==4.0.1` pinned in both `backend/requirements.txt` and
`pyproject.toml` while `passlib[bcrypt]==1.7.4` is used. passlib reads
`bcrypt.__about__.__version__` for diagnostics; newer bcrypt 4.x wheels removed
that attribute and log `error reading bcrypt version` on every password
hash/verify. `4.0.1` is API-compatible and hashes/verifies without that warning
or any change to stored hashes.

## Production environment variables

Configure these names in Vercel Project Settings for Production (and Preview
if desired):

- `APP_ENV`
- `DATABASE_URL`
- `JWT_SECRET`
- `ACCESS_TOKEN_MINUTES`
- `CORS_ORIGINS`
- `AI_PROVIDER` (optional; default `disabled`)
- `AI_API_KEY` (optional; only for a real provider)
- `AI_MODEL`, `AI_BASE_URL`, `AI_TIMEOUT_SECONDS`, `AI_MAX_INPUT_CHARS`, `AI_PROMPT_VERSION` (optional)
- `NOTIFICATION_PROVIDER` (optional; default `disabled`; one of `mock`, `smtp`, `webhook`)
- `NOTIFICATION_CHANNELS` (optional; comma-separated, default `email`)
- `NOTIFICATION_FROM_EMAIL`, `NOTIFICATION_SMTP_HOST`, `NOTIFICATION_SMTP_PORT`, `NOTIFICATION_SMTP_USERNAME`, `NOTIFICATION_SMTP_PASSWORD`, `NOTIFICATION_SMTP_STARTTLS` (optional; SMTP only)
- `NOTIFICATION_WEBHOOK_URL`, `NOTIFICATION_WEBHOOK_TOKEN` (optional; webhook only)
- `NOTIFICATION_MAX_ATTEMPTS`, `NOTIFICATION_RETRY_BASE_SECONDS`, `NOTIFICATION_RETRY_MAX_SECONDS`, `NOTIFICATION_LOCK_SECONDS` (optional; retry tuning)
- `NOTIFICATION_WORKER_TOKEN` (optional; enables the internal dispatch endpoint only when set)
- `NOTIFICATION_WORKER_INTERVAL_SECONDS`, `NOTIFICATION_DISPATCH_LIMIT` (optional; worker CLI tuning)
- `ATTACHMENT_MAX_BYTES`, `ATTACHMENT_MAX_PER_COMPLAINT`, `ATTACHMENT_URL_TTL_SECONDS` (optional; attachment limits)
- `ATTACHMENT_SCAN_PROVIDER` (optional; default `disabled`; one of `mock`, `clamav`)
- `ATTACHMENT_SCAN_HOST`, `ATTACHMENT_SCAN_PORT`, `ATTACHMENT_SCAN_TIMEOUT_SECONDS` (optional; clamd connection)
- `ATTACHMENT_SCAN_FAIL_CLOSED` (optional; default `true`; rejects uploads with `503` when the scanner is unreachable)
- `REDIS_URL` (optional; enables the shared chat pub/sub backplane for multi-instance API deployments; omit on Vercel serverless)
- `BILLING_ENFORCEMENT` (optional; default `true`; plan student/staff limit checks)
- `BILLING_PROVIDER` (optional; default `disabled`; `mock` only for tests/local QA)
- `BILLING_CURRENCY` (optional; default `USD`)
- `PLATFORM_ADMIN_EMAILS` (optional; comma-separated cross-tenant platform administrators; leave blank to keep the Platform control plane unavailable)
- `TRUST_PROXY_HEADERS` (optional; default `false`; set `true` only behind a trusted proxy or managed edge so the IP allow-list sees the real client address)
- `SSO_FRONTEND_URL` (optional; frontend origin where the OIDC callback redirects with `?sso_code`; defaults to the first `CORS_ORIGINS` entry)
- `SSO_CALLBACK_BASE_URL` (optional; public API base URL used to build the OIDC `redirect_uri`; defaults to the request base URL)
- `SSO_STATE_TTL_MINUTES` (optional; default `10`) and `SSO_EXCHANGE_TTL_SECONDS` (optional; default `120`; minimum 30)
- `SSO_HTTP_TIMEOUT_SECONDS` (optional; default `10`; timeout for discovery, JWKS and token requests)
- `SCIM_BASE_URL` (optional; public API base URL used to build SCIM resource `meta.location` and `$ref` links; defaults to the request base URL)

Use `APP_ENV=production`, a unique random `JWT_SECRET` of at least 32
characters, and the deployed frontend origin(s) for `CORS_ORIGINS`. List every
production hostname that may call the API from a browser, separated by commas
(for example, both the canonical Vercel alias and any custom domain). Keep
localhost origins in local development configuration only. `VITE_API_URL` is
intentionally unset in production so the browser uses the same-origin API.

`VITE_WS_URL` is optional and only for a self-hosted API process that can keep a
long-lived WebSocket open (for example `wss://api.example.com`). Leave it unset
on Vercel: serverless functions cannot host long-lived sockets, so the frontend
falls back to REST polling. When enabling it, add the same `ws://`/`wss://`
origin to the frontend `connect-src` CSP and allow the frontend origin in
`CORS_ORIGINS`.

When the API runs as more than one instance behind a load balancer, set
`REDIS_URL` on every instance to the same Redis database. Each instance
subscribes to a per-conversation channel and message frames are published once,
so sockets attached to different instances all receive the event. With
`REDIS_URL` unset the hub stays in-process (the correct choice for a single
instance and for tests). A publish failure falls back to local delivery rather
than failing the request; frames missed during a subscriber reconnect are
recovered through REST polling and conversation history rather than replayed.

Do not commit `.env` or paste secret values into source files. Keep
`DATABASE_URL` and `JWT_SECRET` sensitive in Vercel, and never expose a Supabase
secret/service-role key to Vite.

## Public API hardening

The production FastAPI app disables `/api/docs`, `/api/redoc`, and
`/api/openapi.json`. The registration endpoint is limited to five requests per
client IP per hour, and login is limited to ten requests per client IP per
15-minute window. Counters are stored in the shared PostgreSQL database so
limits apply across serverless instances. Apply Alembic migrations before
deploying code that uses this limiter.

## HTTP security headers and readiness

Every API response carries `X-Content-Type-Options`, `X-Frame-Options`,
`Referrer-Policy`, `Permissions-Policy`, COOP/CORP, a restrictive API CSP and a
validated or generated `X-Request-ID`. HSTS is added when `APP_ENV=production`.
`vercel.json` applies equivalent static headers and the frontend CSP to the Vite
application.

- `GET /api/v1/health` is the lightweight liveness probe.
- `GET /api/v1/health/ready` runs `SELECT 1` and returns HTTP 503 when the
  database is unavailable. Use it for deployment readiness checks.

The frontend CSP allows same-origin API calls and the existing Google Fonts
import. Keep `VITE_API_URL` unset (same-origin) in production; a cross-origin API
URL would be blocked by `connect-src 'self'` until the CSP is updated.

## PWA assets and service-worker headers

`frontend/public/manifest.webmanifest`, `frontend/public/sw.js` and
`frontend/public/icons/*` are copied verbatim into `frontend/dist` by Vite.

- `vercel.json` serves `/sw.js` with `Cache-Control: public, max-age=0,
  must-revalidate` and `Service-Worker-Allowed: /`, and serves
  `/manifest.webmanifest` as `application/manifest+json` with a one-hour cache.
- `frontend/nginx.conf` (self-hosted frontend image) sets the same behaviour with
  exact-match locations, using `expires` so the inherited security headers from
  the shared server block are not replaced.

Deploy order matters: a new build changes the hashed `/assets/` names, so the
browser downloads the new shell HTML first and the new worker precaches the new
assets on its next install. The worker cache is currently
`unified-school-shell-v3`; navigation fetches use `cache: 'no-store'` so a
stale HTTP-cached HTML shell cannot survive a deploy. The worker calls
`skipWaiting()` and `clients.claim()`, and deletes `/assets/` entries that the
current shell does not reference, so the cache does not grow with each release.
`frontend/src/main.jsx` registers `/sw.js` with `updateViaCache: 'none'`,
requests `registration.update()` when the tab becomes visible, and reloads the
page once on `controllerchange` only when an existing controller was replaced
(first installs do not reload). API, health and worker requests are never
cached; a navigation that cannot reach the network, or that receives a 5xx from
a proxy or edge layer, is answered with the cached shell.

## School IP allow-list and proxy headers

The school IP allow-list is off until an administrator enables it under
Settings. Enforcement uses the direct socket peer unless `TRUST_PROXY_HEADERS` is
set:

- On Vercel (or any managed edge) the app only sees the proxy address, so set
  `TRUST_PROXY_HEADERS=true` in the API project so the first valid
  `X-Forwarded-For` address is used. Vercel overwrites that header, so it is not
  client-spoofable there.
- On a self-hosted nginx/TLS proxy, set `TRUST_PROXY_HEADERS=true` as well, but
  make sure nginx overwrites `X-Forwarded-For` (`proxy_set_header
  X-Forwarded-For $proxy_add_x_forwarded_for;` is already present in
  `frontend/nginx.conf`) and that the API is not reachable directly.
- Never enable it when clients can connect to the API without a proxy; the
  header would then be attacker-controlled.

Enabling requires the administrator's current address to be in the list, and a
blocked address cannot read or change the policy. Recovery from a bad policy is a
database change (`tenant_settings.ip_allowlist_enabled = false`) or a request
from an allowed address.

Deploy code before running migration `023`: the API is compatible with a
database still at revision `022`. Until the migration runs, the feature reports
`available: false` and `PUT` returns `503`; every other tenant route keeps
working because the columns are ORM-deferred with server defaults and the
settings insert only writes base columns.

## School single sign-on (OIDC)

Each school can configure one OIDC identity provider under Settings → Single
sign-on (OIDC). The configuration stores the issuer, client ID, encrypted client
secret, scopes, allowed email domains, default role and JIT toggle (off by
default). Deploy code before running migration `024`: without the SSO tables the
config endpoint reports `available: false`, `PUT` and start return `503` naming
migration `024`, and every other route keeps working.

- Register the API callback URL shown in the Settings panel
  (`<API_BASE>/api/v1/auth/sso/callback`) with the identity provider. Set
  `SSO_CALLBACK_BASE_URL` when the public API origin differs from the internal
  request URL, and `SSO_FRONTEND_URL` when the frontend origin is not the first
  `CORS_ORIGINS` entry.
- The client secret is stored encrypted with a key derived from `JWT_SECRET`.
  Rotating `JWT_SECRET` invalidates stored SSO client secrets; the administrator
  must re-enter the secret after a rotation.
- `mock://local` is accepted as the issuer only when `APP_ENV` is not
  `production`; production rejects it so a test provider can never be enabled
  there.
- Sign-in itself is not blocked by the tenant IP allow-list (the flow is
  pre-authentication); the issued JWT is still subject to the allow-list on
  subsequent tenant requests.
- Unknown email domains are always rejected. Users without a school membership
  are rejected unless JIT provisioning is enabled, and JIT never assigns
  `school_admin`.

## School SCIM 2.0 provisioning

Each school can generate one SCIM bearer token under Settings → SCIM 2.0
provisioning. The token is shown once, stored only as a SHA-256 digest in
`tenant_scim_configs`, and can be rotated or revoked from the same panel. The
base URL shown in the panel is `<API_BASE>/scim/v2`; set `SCIM_BASE_URL` when
the public API origin differs from the request base URL so resource links point
at the right host. Deploy code before running migration `025`: without the
table, the config endpoint reports `available: false`, admin token writes and
SCIM calls return `503` naming migration `025`, and every other route keeps
working.

- Identity providers call `/scim/v2/ServiceProviderConfig`, `/scim/v2/Users`
  and `/scim/v2/Groups` with `Authorization: Bearer <token>` and
  `application/scim+json`. SCIM requests are also subject to the school IP
  allow-list when it is enabled.
- On Vercel, `vercel.json` rewrites `/scim/v2/*` to the Python function
  (`/api/index.py?path=/scim/v2/*`); in the self-hosted stack, nginx
  (`frontend/nginx.conf`) proxies `/scim/` to the backend service. Any other
  reverse proxy must forward `/scim/` to the API as well, otherwise the SPA
  fallback answers instead.
- SCIM users map to school memberships with allowed roles `student`, `teacher`,
  `parent`, `accountant` and `receptionist` (default `student`); `school_admin`
  can never be assigned through SCIM. Deactivation (`active: false` or
  `DELETE`) sets the membership status to `inactive` and never hard-deletes
  users or history. Parent accounts can link students through the guardian
  extension; removed links are revoked.
- SCIM groups map to school roles and role assignments. System roles cannot be
  renamed or deleted, the `school_admin` group is read-only, and a custom group
  can only be deleted after its members are removed.
- Rotating or revoking the token takes effect immediately; update the identity
  provider with the new token after rotation.

## Runtime database pooler

Use the Supabase **Transaction pooler** for the Vercel runtime to avoid
exhausting database connections in serverless functions. In the Supabase
dashboard, open **Connect** and copy the transaction-pooler host and username
shown for the project; do not guess the region or hostname. The runtime
`DATABASE_URL` uses port `6543` and the pooler-provided username, in this form:

```text
postgresql+psycopg://<pooler-username>:<URL-encoded-db-password>@<pooler-host>:6543/postgres?sslmode=require
```

The production SQLAlchemy engine uses `NullPool` and disables psycopg prepared
statements for pooler compatibility. Keep the Supabase database password in
Vercel's sensitive `DATABASE_URL` value only.

## Schema migrations

Apply Alembic migrations against the Supabase **direct** database connection,
not the transaction pooler. Use the direct host and port `5432` from the
Supabase dashboard; do not put this migration URL in Vercel's runtime
`DATABASE_URL`. Production startup does not call `create_all()`.

```powershell
# Point DATABASE_URL at the direct Supabase connection before running either form
$env:DATABASE_URL = "<direct Supabase SQLAlchemy URL>"

# Self-hosted API container (WORKDIR /app already holds app/, alembic/ and alembic.ini)
docker compose -f docker-compose.selfhost.yml run --rm api alembic upgrade head

# From the repository checkout (alembic.ini lives at the repository root)
$env:PYTHONPATH = "$PWD\backend"
python -m alembic -c alembic.ini upgrade head
python -m alembic -c alembic.ini heads
```

The current head is `025`. Migration `004` adds `attendance_corrections` and
`notifications`; migration `005` adds the original attendance status on
corrections and a partial unique index that allows only one active
(`requested`/`confirmed`) booking per meeting slot; migration `006` adds
`ai_progress_reports` with its tenant/student and tenant/status indexes;
migration `007` adds `subjects`, `homework`, `homework_submissions`, `exams`
and `exam_results` with their unique constraints and tenant/class indexes;
migration `008` adds `announcements` and `notification_deliveries` with their
tenant/status, tenant/class and per-notification/channel unique constraints;
migration `009` adds `fee_structures`, `invoices` and `payments` with their
tenant/class, tenant/status, tenant/student, tenant/due-date and receipt
uniqueness indexes; migration `010` adds `campuses`, `academic_sessions` and
`enrollments` plus nullable `campus_id`/`academic_session_id` links on
`classes`, with tenant/name uniqueness and tenant/class, tenant/session and
tenant/status indexes; migration `011` adds `teacher_assignments` with a
teacher/class/subject uniqueness constraint plus teacher, class and status
indexes; migration `012` adds `suggestions.response`/`responded_at` and the
tenant/published index used by the published-suggestion listing; migration `013`
adds the required `delegated_permissions.reason` column used by the delegation
center; migration `014` adds the tenant-scoped `tenant_settings` table used by
school settings; migration `015` adds `feedback_surveys` and
`feedback_responses` with their tenant/status and survey/respondent uniqueness
indexes; migration `016` adds private `complaint_attachments` with tenant,
complaint and uploader indexes; migration `017` adds `users.email_verified`,
`users.token_version` and single-use `auth_tokens` for email verification and
password reset; migration `018` adds the active/removed conversation-membership
lifecycle (`role_in_group`, `added_by`, `joined_at`, `status`, `removed_at`,
`removed_by`); migration `019` adds `notification_deliveries.next_attempt_at`
and its index for the retry scheduler; migration `020` adds
`complaint_attachments.scan_engine`, `scan_detail` and `scanned_at` for the
attachment malware scanner; migration `021` adds `assistant_action_proposals`
for the human-approved chat-to-action queue; migration `022` adds
`subscription_plans`, `tenant_subscriptions`, `billing_invoices` and
`billing_events`; migration `023` adds `tenant_settings.ip_allowlist_enabled` and
`ip_allowlist_json` for the school IP allow-list; migration `024` adds
`tenant_sso_configs`, `sso_login_states` and `sso_exchange_codes` for tenant
OIDC single sign-on; migration `025` adds `tenant_scim_configs` for tenant SCIM
2.0 provisioning tokens.
All migrations are idempotent and safe to run against a database where
`create_all()` already created the same structures in development.

If the direct `db.<project-ref>.supabase.co` host is not resolvable (some
projects have direct IPv4 disabled), use the Supabase **session-mode** pooler
on port `5432` for migrations. Do not use the transaction pooler on port `6543`
for schema changes.

## Notification delivery worker

External delivery is opt-in. When `NOTIFICATION_PROVIDER` is left at the default
`disabled`, no delivery rows are created and the in-app notification centre is
unaffected. Once a provider is configured, queued `notification_deliveries`
rows are sent by a retry scheduler:

- **Self-hosted (recommended for SMTP/webhook):** run
  `python -m app.modules.notification_worker` as a long-lived process next to
  the API. It polls every `NOTIFICATION_WORKER_INTERVAL_SECONDS` (default 30),
  sends up to `NOTIFICATION_DISPATCH_LIMIT` due rows per pass, and can be
  smoke-tested with `python -m app.modules.notification_worker --once`.
- **Vercel (serverless):** there is no long-lived loop, so schedule
  `POST /api/v1/internal/notifications/dispatch` (for example from Vercel Cron
  or any external scheduler). The endpoint only exists when
  `NOTIFICATION_WORKER_TOKEN` is set; requests must send it in the
  `X-Internal-Token` header. With the variable unset the route returns `404`; a
  missing or wrong token returns `401`; a disabled provider returns `409`.

The scheduler is idempotent. Each row is claimed with a conditional
`UPDATE` (`pending`/`failed` → `processing`) before the provider call, so two
workers cannot send the same row twice. Failures retry with exponential backoff
(`NOTIFICATION_RETRY_BASE_SECONDS` doubled per attempt, capped by
`NOTIFICATION_RETRY_MAX_SECONDS`) until `NOTIFICATION_MAX_ATTEMPTS`; a
`processing` row left by a crashed worker is recovered to `failed` after
`NOTIFICATION_LOCK_SECONDS` (minimum 30) and becomes eligible again.

## Attachment malware scanning

Upload scanning is also opt-in. With `ATTACHMENT_SCAN_PROVIDER=disabled` (the
default), uploads keep `scan_status = not_scanned` and no network call is made.
To enable it:

- `ATTACHMENT_SCAN_PROVIDER=clamav` with `ATTACHMENT_SCAN_HOST` and
  `ATTACHMENT_SCAN_PORT` pointing at a clamd daemon (the API speaks the clamd
  `zINSTREAM` protocol over TCP; run clamd on a private network, not the public
  internet).
- `ATTACHMENT_SCAN_PROVIDER=mock` for local workflow checks; files containing the
  EICAR marker are reported as infected and no real engine is contacted.
- `ATTACHMENT_SCAN_FAIL_CLOSED=true` (default) returns `503` and stores nothing
  when the scanner is unreachable. Set it to `false` only if storing
  `error`-status files is acceptable; such rows are blocked from download while
  fail-closed is enabled.

Infected uploads are rejected with `422` and audited as
`complaint.attachment_rejected`. Existing `not_scanned` rows remain
downloadable until an authorised user re-scans them with
`POST /api/v1/complaints/{id}/attachments/{attachment_id}/scan`; a positive
verdict sets `infected`, audits `complaint.attachment_quarantined` and blocks
the signed download URL with `409`.

## Deployment and automatic CI/CD

The repository includes `.github/workflows/ci.yml`. GitHub Actions runs backend
pytest and the frontend production build for pushes and pull requests targeting
`main`.

To connect GitHub and Vercel:

1. Confirm the GitHub repository and its `main` branch contain the intended
   source. Do not commit `.env`, `.env.local`, `.vercel`, or credentials.
2. In Vercel, open the project settings, choose **Git**, and connect the
   intended GitHub repository. Set `main` as the Production Branch.
3. Configure the production environment variable names listed above in Vercel.
   Keep `DATABASE_URL` and `JWT_SECRET` marked sensitive.
4. After the repository owner approves the initial push/connection, pushes to
   `main` create production deployments; pull requests run CI and can create
   preview deployments.

No repository push or GitHub/Vercel connection is performed by this document.

## Deployment smoke testing

Use `vercel curl` from the linked Vercel CLI account to reach a deployment,
including when Deployment Protection is enabled:

```powershell
vercel curl https://<production-domain>/api/v1/health
vercel curl https://<production-domain>/api/v1/health/ready
vercel curl https://<production-domain>/api/docs
vercel curl https://<production-domain>/api/v1/auth/me -- --header "Authorization: Bearer <JWT>"
```

For JSON POST requests, provide a temporary request-body file rather than
embedding JSON in a PowerShell command line:

```powershell
vercel curl https://<production-domain>/api/v1/auth/register -- `
  --request POST `
  --header "Content-Type: application/json" `
  --data-binary "@register-request.json"
```

Use test identities and non-production data for smoke tests. Do not print or
commit access tokens, passwords, database URLs, or other environment values.

For the enterprise IP allow-list slice, the unauthenticated smoke is:

```powershell
vercel curl https://<production-domain>/api/v1/health
vercel curl https://<production-domain>/api/v1/security/ip-allowlist   # expect 401, not 404
vercel curl https://<production-domain>/api/v1/security/sso            # expect 401, not 404
vercel curl https://<production-domain>/api/v1/auth/sso/some-school    # expect 404 (school not found), not 500
```

A `401` proves the route is deployed; a `404` means the API deployment is stale.
Signed-in verification requires migration `023` (see the enterprise access
control section above) and `024` for SSO, and must be recorded as a production
smoke entry in `docs/IMPLEMENTATION_STATUS.md`.

The school administrator endpoint `POST /api/v1/users` creates a teacher,
parent, student, accountant, or receptionist in the administrator's active
school. It accepts `email`, `password`, `full_name`, and `role`; it never accepts
a tenant ID from the request body. Only a school administrator can create these
accounts.

## Attendance

Apply Alembic migrations through `head` before deploying attendance changes.
Revision `003` adds nullable class and student-account links to existing
students, links legacy students to a uniquely named matching class where
possible, and creates the attendance table only if it is absent; ambiguous
class names remain unassigned and existing attendance rows are preserved.
Student class/account links are optional to keep existing student records valid.

- `POST /api/v1/attendance/classes/{class_id}` marks or updates a class roster
  for one date. The payload is `{"attendance_date":"YYYY-MM-DD","records":[{"student_id":"...","status":"present","note":""}]}`.
- `GET /api/v1/attendance/classes/{class_id}?attendance_date=YYYY-MM-DD` returns
  the class roster and statuses for administrators and teachers.
- `GET /api/v1/attendance/students/{student_id}` returns a student's attendance
  history, and `GET /api/v1/attendance/students/{student_id}/summary?month=YYYY-MM`
  returns a monthly summary.
- Parents and students can use `GET /api/v1/attendance/my?month=YYYY-MM` for
  their verified linked children or their own linked student record.

The `Attendance` dashboard supports English and Urdu. Staff attendance APIs
require an active teacher/admin role and the tenant's `attendance.mark`
permission. Parent access requires an approved parent-student link; student
access requires the attendance record's student account link. Every query is
scoped to the active tenant.

## AI student progress assistant

The AI adapter is provider-independent and disabled by default. No AI key is
required to deploy or run the application.

- `AI_PROVIDER=disabled` (default): `/api/v1/ai/status` reports
  `available: false`, and generating a report returns HTTP 503. No report is
  created and no fake content is returned.
- `AI_PROVIDER=mock`: deterministic local/test provider. Do not enable it in
  production; it exists to exercise the review workflow without a vendor.
- `AI_PROVIDER=openai` or `openai_compatible`: requires `AI_API_KEY`. Set
  `AI_BASE_URL` for a compatible gateway and `AI_MODEL` for the model name.
  `AI_MAX_INPUT_CHARS` caps the payload sent to the provider.

Generated reports are always drafts. Only `school_admin`/`principal` reviewers
can approve them, and parents see only the approved snapshot. Provider failures
return HTTP 502; missing configuration returns HTTP 503. Store any real provider
key as a sensitive Vercel environment variable and never commit it.

## Build and deploy

Because Vercel bundles Python functions from `pyproject.toml` when it is
present, keep the runtime packages in `[project].dependencies` aligned with
the root `requirements.txt`.

```powershell
vercel link
vercel deploy --prod
```

Do not deploy to production until access to the intended Vercel account and
Supabase project has been confirmed.

Vercel Authentication is currently disabled for this project, so production
and preview deployment URLs are publicly accessible. Re-enable protection in
the Vercel project settings if access should be restricted.

## Self-hosted Docker installation

The same application code runs as a multi-tenant SaaS or a single-school
self-hosted install. The self-hosted stack is defined by
`docker-compose.selfhost.yml` (PostgreSQL, Redis, API and an nginx-served
frontend) plus `backend/Dockerfile.prod` and `frontend/Dockerfile.prod`.

Prerequisites: Docker Engine with the Compose plugin, a host name / IP, and
ports `80` (or `HTTP_PORT`) open. For the internet, terminate TLS in front of
the stack with a reverse proxy such as Caddy, Traefik or nginx and forward to
this host; set `CORS_ORIGINS` to the public origin.

```powershell
python scripts/selfhost/install.py --dry-run   # show the plan
python scripts/selfhost/install.py             # generate .env, build, migrate, doctor
```

`install.py` uses only the Python standard library. It creates `.env` from
`.env.example` with generated `POSTGRES_PASSWORD` and `JWT_SECRET` (never
overwrites an existing `.env` without `--force-env`), sets `APP_ENV=production`,
starts `docker compose -f docker-compose.selfhost.yml up -d --build`, applies
`alembic upgrade head` through the backend container and prints the doctor
report. The frontend is served at `/` and proxies `/api/*` to the backend, so
`VITE_API_URL` can stay empty for a same-origin install. The production build
reads `SELFHOST_VITE_API_URL` (not the development `VITE_API_URL`), so a copied
development `.env` cannot bake `http://localhost:8000` into the served bundle.
Set it only when the API lives on a different public origin.

After the stack is healthy, open the site, create the first school account and
use that school administrator to configure the school. From then on:

```powershell
docker compose -f docker-compose.selfhost.yml exec backend python -m app.cli.selfhost version
docker compose -f docker-compose.selfhost.yml exec backend python -m app.cli.selfhost doctor
```

`GET /api/v1/system/version` is available to any authenticated user;
`GET /api/v1/system/doctor` and `GET /api/v1/system/updates` require a platform
administrator or an active school administrator. The doctor reports database
connectivity, migration revision, JWT secret length, environment, update
channel and database backend, and never returns secrets.

## Backup and restore

Back up PostgreSQL before every update and on a schedule (for example a daily
`pg_dump` to off-host storage). `scripts/selfhost/update.py` takes a custom
format dump into `backups/` automatically before it changes an installation.

Manual backup:

```powershell
docker compose -f docker-compose.selfhost.yml exec -T db `
  pg_dump -U school_app -d unified_school --format=custom > backups/manual.dump
```

Manual restore (stop writers first):

```powershell
docker compose -f docker-compose.selfhost.yml stop backend frontend
docker compose -f docker-compose.selfhost.yml exec -T db `
  dropdb -U school_app --if-exists unified_school
docker compose -f docker-compose.selfhost.yml exec -T db `
  createdb -U school_app unified_school
docker compose -f docker-compose.selfhost.yml exec -T db `
  pg_restore -U school_app -d unified_school --clean --if-exists < backups/manual.dump
docker compose -f docker-compose.selfhost.yml start backend frontend
docker compose -f docker-compose.selfhost.yml exec backend python -m app.cli.selfhost doctor
```

Test a restore into a scratch database or a staging host at least once before
relying on backups; the doctor must report the expected migration revision and
the sign-in flow must work. Keep dumps private: they contain personal data and
password hashes.

## Update channel

The update channel is **read-only by design**. The API and CLI can fetch a
release manifest from an operator-configured URL and compare versions; they
never download or execute a release archive. Applying an update is always an
explicit operator action.

Configure the installation in `.env`:

```dotenv
UPDATE_CHANNEL=stable
UPDATE_MANIFEST_URL=https://updates.example.com/unified-school/stable.json
UPDATE_CHANNEL_TOKEN=optional-bearer-token
UPDATE_CHECK_TIMEOUT_SECONDS=10
```

The manifest is a JSON object:

```json
{
  "channel": "stable",
  "version": "0.3.0",
  "min_supported_version": "0.2.0",
  "published_at": "2026-12-20T00:00:00Z",
  "notes": ["Security fixes", "New reports"],
  "migrations": ["023"],
  "download_url": "https://updates.example.com/unified-school-0.3.0.tar.gz",
  "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
}
```

`GET /api/v1/system/updates` returns `configured: false` when no URL is set. A
configured channel reports `current_version`, `latest_version`,
`update_available`, `blocked` (installed version older than
`min_supported_version`), notes, migration labels and the archive checksum. The
`download_url` is informational only.

Operator update flow:

```powershell
python scripts/selfhost/update.py                 # check only
python scripts/selfhost/update.py --yes           # back up, rebuild, migrate
python scripts/selfhost/update.py --archive release.tar.gz --yes
```

`update.py` validates the manifest (semantic version, migration labels, http(s)
URLs, sha256), refuses to continue when the installation is below
`min_supported_version`, takes the database backup first, optionally verifies a
release archive against the manifest sha256, runs `git pull --ff-only` in a git
checkout, rebuilds the stack, applies `alembic upgrade head` and finishes with
the doctor. If migration fails, restore the backup printed in the previous step.
The installed version comes from the root `VERSION` file; `APP_VERSION`
overrides it and `APP_COMMIT` records the deployed commit. Roll back by
checking out the previous release, restoring its database backup and rebuilding.

## Analytics and operational metrics

`GET /api/v1/analytics/overview?days=N` is read-only and available to
`school_admin`, `principal` and `accountant`; it computes tenant aggregates from
live rows and needs no extra service or migration. The frontend Analytics screen
uses the same endpoint with a 7/30/90-day selector.

`GET /api/v1/system/metrics` is protected for platform administrators and active
`school_admin` users. It reports per-process request counters, status classes,
in-flight requests and p50/p95/p99 latency for the latest 2,048 requests. The
registry lives in memory: counters reset when the instance restarts, and each
instance only reports its own traffic. For a multi-instance deployment scrape
every instance (for example with a sidecar or load-balancer endpoint list) and
aggregate externally instead of expecting one global snapshot. The endpoint
excludes headers, bodies, query strings and tenant/user identifiers.

```powershell
curl -H "Authorization: Bearer $TOKEN" https://school.example.com/api/v1/system/metrics
```

