# Current Code Audit

> **Historical snapshot.** This audit describes the original MVP before the
> upgrade pack was implemented. Many findings below are already resolved (for
> example tenant switching, migrations, audit logging, uploads, tests and the
> placeholder screens). For the current state use `docs/HANDOVER.md` and
> `docs/IMPLEMENTATION_STATUS.md`; keep this file only as the starting-point
> record.

## Repository and runtime

Unified School is a small monolithic MVP:

- `backend/app/main.py`: FastAPI application, startup `create_all()`, CORS and router registration.
- `backend/app/api/routes.py`: authentication, tenant context, students, classes and basic conversation/message endpoints.
- `backend/app/models/models.py`: tenants, global users, memberships, students, classes, conversations, conversation members and messages.
- `backend/app/modules/upgrade_models.py`: additive models for RBAC, parent links, communication requests, complaint/suggestion workflows, attendance, meetings, timeline and audit logs.
- `backend/app/dependencies.py`: bearer-token context resolves the user's first active membership.
- `backend/app/core/security.py`: JWT + bcrypt password handling.
- `frontend/src/App.jsx`: single-page React/Vite UI with overview, students and chatboard screens.
- `frontend/src/style.css`: responsive dashboard styling with a basic Urdu RTL class.
- `docker-compose.yml`: PostgreSQL, Redis, FastAPI and Vite services.

## Existing database schema

| Table | Purpose | Principal relationships |
|---|---|---|
| `tenants` | School tenant | parent of memberships, domain records |
| `users` | Global identity | belongs to tenants through memberships |
| `tenant_memberships` | School membership and legacy role | tenant/user unique pair |
| `students` | Student record | tenant-scoped, unique admission number per tenant |
| `classes` | School class/section | tenant-scoped |
| `conversations` | Legacy conversation/group | tenant-scoped |
| `conversation_members` | Legacy conversation membership | conversation/user |
| `messages` | Conversation message | tenant/conversation/sender |

The additive upgrade module defines roles, permissions, role/user assignments, delegated permissions, parent/student links, communication requests, group policies, complaints/history/assignments, suggestions/votes, attendance, meetings, timeline events and audit logs. It is not yet part of the application metadata or exposed by migration tooling.

## API behavior

The `/api/v1` API currently provides registration, login, current user, tenant-scoped student/class CRUD-lite operations and legacy conversation/message operations.

- Registration creates a tenant and an initial `school_admin` membership.
- Login accepts the first active membership and returns a tenant ID encoded only with the user ID in the JWT.
- Current context always chooses the first active membership, without explicit tenant selection.
- Students and classes include `tenant_id` checks on reads/writes.
- Conversation reads and sends check legacy conversation membership and tenant ID.
- The legacy `create_conversation` endpoint does not add arbitrary target members and does not enforce a group policy or approval workflow.
- No endpoint currently returns or accepts teacher phone numbers in chat/member serializers.

## Frontend

- Implemented: login/logout, overview, real student list, legacy chat list/messages and English/Urdu toggle.
- Placeholder or non-functional: Teachers, Attendance, Homework, Finance, Settings and school assistant navigation use placeholder states.
- Authentication stores a bearer token in `localStorage`, which is not suitable for production browser security.
- The UI has no role-specific routes/dashboards or confirmed parent/admin/teacher flows.

## Critical bugs and risks

1. **Tenant switching:** JWT context does not carry tenant or selected membership. A user in multiple schools cannot switch safely.
2. **Authorization:** Several endpoints rely on legacy role-name checks instead of permissions and scope constraints.
3. **Chat membership:** Legacy membership lacks active status, removal timestamps and joined/removed history. Removed-member behavior is not fully specified.
4. **Chat creation:** Any authenticated user can create a conversation; no group policy, contact-request approval or private-chat creation guard exists.
5. **Cross-tenant IDs:** Existing service calls scope by context, but there is no reusable authorization test suite.
6. **Token storage:** Long-lived bearer tokens are stored in `localStorage`.
7. **Migrations:** No Alembic installation, baseline or migration history. `create_all()` runs at import/startup and is not production-safe.
8. **Password handling:** bcrypt is maintained, but login/rate-limit/revocation/email verification/reset hooks are incomplete.
9. **CORS:** CORS is configurable but Compose uses a single origin; production requires an explicit allowlist.
10. **Uploads:** No upload, private storage, MIME validation or malware-scanning implementation.
11. **Audit/privacy:** Additive audit models exist but the application does not emit audit events or provide read authorization.
12. **Data quality:** No CSV imports, soft deletion or normalized subject/enrollment/teacher assignment tables.
13. **Reliability:** Redis is provisioned but no worker, notification, retry or idempotency implementation exists.
14. **Tests:** No backend or frontend automated tests were provided.

## Data migration and compatibility plan

1. Back up PostgreSQL and freeze destructive schema changes.
2. Add Alembic and commit a baseline migration representing the existing tables and relationships.
3. Import and integrate the additive model foundation, with staged migrations and tenant foreign keys.
4. Backfill a default role and permission set for every existing tenant membership. Preserve the legacy `role` column during the transition.
5. Preserve existing student and class IDs/admission numbers. Add soft-delete columns before removing or deactivating legacy records.
6. Migrate legacy conversations into policy-backed groups and add active membership/joined/removed fields.
7. Keep legacy login and student/class routes available during compatibility, but route authorization through permissions and tenant context.
8. Migrate frontend module-by-module and remove `localStorage` tokens after adding secure cookie or short-lived rotation support.
9. Require a documented backup/restore rehearsal before production cutover.
