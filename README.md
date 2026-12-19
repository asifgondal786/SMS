# Unified School — Runnable MVP Foundation

A multi-tenant school management + chatboard starter built with:
- React + Vite (JavaScript)
- FastAPI + SQLAlchemy 2
- PostgreSQL
- Redis (optional chat pub/sub backplane for multi-instance WebSocket fan-out; otherwise reserved for background jobs)
- Docker Compose

## Important scope
This ZIP contains a runnable MVP foundation, not every feature in the full PRD. It implements:
- Tenant/school creation
- User registration and login with JWT
- Tenant-scoped student records
- Basic class records
- Conversations, messages, and creator-managed membership
- School-admin user onboarding for school roles
- Class-based attendance with teacher/admin marking and parent/student read-only views
- Role/tenant-aware API structure
- Responsive dashboard/chat UI
- Installable PWA shell with cached assets and an offline shell fallback (production builds)
- Tenant-scoped IP allow-list for school access (IPv4/IPv6/CIDR, off by default)
- Tenant OIDC single sign-on with PKCE, JWKS validation, allowed domains and optional JIT provisioning (off by default)
- Tenant SCIM 2.0 provisioning with a hashed per-school bearer token, Users/Groups endpoints, role/guardian mapping and audit logging (off until a token is generated)
- English/Urdu language toggle with RTL layout
- Opt-in attachment malware scanning (`disabled`/`mock`/`clamav`)
- Database initialization and Docker deployment

Not yet implemented: a real payment gateway, provider-configured AI/notifications, a production malware-scanning engine, SAML/enterprise retention, push/SMS/WhatsApp delivery and full browser E2E automation. These should be added incrementally with tests before production use. See `docs/HANDOVER.md` for the complete pending list and the operating runbook.

## Quick start (Docker)
1. Install Docker Desktop.
2. Copy `.env.example` to `.env`.
3. Run:
   ```bash
   docker compose up --build
   ```
4. Frontend: http://localhost:5173
5. Backend docs: http://localhost:8000/docs
6. Health: http://localhost:8000/health

The first user can register through the API docs:
`POST /api/v1/auth/register`
```json
{
  "email": "admin@example.com",
  "password": "ChangeMe123!",
  "full_name": "School Admin",
  "school_name": "Demo School"
}
```
This creates a tenant and an administrator membership.

## Self-hosted production install

The development compose above runs Vite and exposes the API directly. For a
production-style single-school installation use the self-hosted stack and
installer:

```bash
python scripts/selfhost/install.py --dry-run
python scripts/selfhost/install.py
```

It generates `.env` secrets, builds `docker-compose.selfhost.yml` (nginx
frontend proxy, API, PostgreSQL, Redis), applies Alembic migrations and runs the
doctor report. The site is served on port `80` (`HTTP_PORT`), while
`/api/v1/system/doctor` and `/api/v1/system/updates` expose diagnostics to a
school or platform administrator. Updates are checked against an optional
read-only manifest (`UPDATE_MANIFEST_URL`) and applied explicitly with
`python scripts/selfhost/update.py --yes`, which backs up the database first.
See `docs/DEPLOYMENT.md` for backup, restore and update details.

Then login using `POST /api/v1/auth/login` with form fields `username` (email) and `password`. Use the returned access token as `Authorization: Bearer <token>`.

## Local development
Backend:
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Set `DATABASE_URL` and `JWT_SECRET` in the environment.

## Database migrations

```powershell
$env:PYTHONPATH = "$PWD\backend"
.\backend\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
```

`create_all()` remains available for local development only. Use Alembic for every deployed environment. The current migration head is `026` (multi-factor authentication).

Frontend:
```bash
cd frontend
npm install
npm run dev
```
Set `VITE_API_URL=http://localhost:8000` if needed.

## Documentation

Start with [docs/HANDOVER.md](docs/HANDOVER.md) — it summarises what is built,
what is deployed, what is pending and the per-change checklist. Then:

- [docs/ROADMAP.md](docs/ROADMAP.md) — roadmap status by phase
- [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) — feature
  inventory and dated validation/production records
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components and boundaries
- [docs/API_EXAMPLES.md](docs/API_EXAMPLES.md) — endpoint examples
- [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — tables and migrations
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Supabase, Vercel, migrations, smoke
  tests
- [docs/TESTING.md](docs/TESTING.md) — automated and manual QA
- [docs/SECURITY.md](docs/SECURITY.md) — security model and headers

Documentation is part of the definition of done: every completed change updates
these files in the same commit (see the table in `docs/HANDOVER.md`).

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for Supabase pooler setup,
migrations, Vercel deployment, smoke testing, and GitHub Actions CI details.
The CI workflow runs backend tests and the frontend production build for
changes targeting `main`.

The production API disables interactive documentation and applies
database-backed per-IP rate limits to registration and login.

Attendance is managed from the dashboard's Attendance page. Assign students to
a class using `class_id` when creating a student, and create/approve
parent-student links before a parent account can see that student's attendance.
Teachers and administrators can mark and review class attendance; parents and
students can only read linked-child or self attendance.

## Security notes
- Change `JWT_SECRET` before any shared deployment.
- Use HTTPS in production; HSTS and browser security headers are enabled in production.
- Configure trusted origins explicitly with `CORS_ORIGINS`.
- Registration and login are rate limited; new passwords require at least one letter and one digit.
- Use `/api/v1/health` for liveness and `/api/v1/health/ready` for database readiness.
- The tenant IP allow-list is off by default; when enabling it, set
  `TRUST_PROXY_HEADERS=true` only behind a trusted proxy/edge and include your
  current address first (the API rejects an enable that would lock you out).
  If a school is locked out, an operator can disable its allow-list without
  deleting entries with `python -m app.cli.selfhost disable-ip-allowlist
  --tenant-id <id>` (or `--tenant-name "<school>"`); the action is audited.
- Multi-factor authentication (TOTP) is implemented with optional/required
  school policy; `school_admin`, `principal` and `accountant` must enrol when a
  school requires it. Recovery codes are shown once, lost devices are reset by
  another administrator, and there is no email self-reset. See
  `docs/API_EXAMPLES.md` and `docs/DEPLOYMENT.md`.
- Production has no managed Supabase backups on the free plan: the daily
  `.github/workflows/scheduled-backup.yml` job dumps the public schema and
  encrypts it with `age` before uploading an artifact. The private age identity
  is kept outside the repository. Test restores with
  `scripts/ops/restore_drill.ps1` or `scripts/ops/restore_drill.sh`; see
  `docs/DEPLOYMENT.md`.
- Still required before public launch: an external security review, a configured
  clamd endpoint for malware scanning (the adapter and fail-closed flow are
  implemented but default to `disabled`), and the remaining provider/retention
  work listed in `docs/ROADMAP.md`.
- The starter uses tenant-scoped queries in service functions. Extend this consistently to every new endpoint.
