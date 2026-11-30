# Unified School — Runnable MVP Foundation

A multi-tenant school management + chatboard starter built with:
- React + Vite (JavaScript)
- FastAPI + SQLAlchemy 2
- PostgreSQL
- Redis (reserved for background jobs / realtime scaling)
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
- English/Urdu language toggle foundation
- Database initialization and Docker deployment

Not yet implemented: production-grade billing, payment gateway, exam/fee workflows, file scanning, push/SMS/WhatsApp delivery, advanced AI action execution, and complete audit/compliance workflows. These should be added incrementally with tests before production use.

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
cd backend
alembic upgrade head
```

`create_all()` remains available for local development only. Use Alembic for every deployed environment.

Frontend:
```bash
cd frontend
npm install
npm run dev
```
Set `VITE_API_URL=http://localhost:8000` if needed.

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
- Use HTTPS in production.
- Configure trusted origins explicitly.
- Add rate limiting, email verification, password reset, MFA, backup/restore drills, file malware scanning, and security review before public launch.
- The starter uses tenant-scoped queries in service functions. Extend this consistently to every new endpoint.
