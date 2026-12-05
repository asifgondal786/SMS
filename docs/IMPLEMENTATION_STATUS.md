# Implementation Status — Upgrade Pack

This archive is an **upgrade-ready source package and agent handoff**, not a claim that every production feature is already finished.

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

## Still requires implementation/integration
- Production application of Alembic migrations through `005` against the Supabase direct/pooler connection.
- Complete scope-aware permissions and delegated-permission grant validation.
- Add immutable status-transition history for every complaint state.
- Frontend dashboards for remaining modules (homework, exams, finance, complaints/suggestions).
- WebSocket messaging, notification worker and provider integrations (email/SMS/WhatsApp/push).
- File upload scanning/private storage.
- AI provider integration and human review workflow.
- Automated backend/frontend/security tests for the remaining modules and production deployment hardening.

## Important
Do not deploy this upgrade pack as a production school system until the agent has completed the checklist in `CODING_AGENT_MASTER_PROMPT.md`, generated migrations, run tests and completed a security review.

## Validation record — 2026-12-05 (Stage F)

- Backend Python compilation: passed.
- Backend pytest: 13 tests passed, including Stage F attendance corrections, linked-parent access, tenant isolation, notification idempotency, meeting lifecycle and timeline visibility.
- Frontend production build: passed with Vite.
- Alembic head: `005` (`attendance_corrections`, `notifications`, correction originals and active-booking guard).

## Validation record — 2026-11-21

- Backend Python compilation: passed.
- Backend pytest: 2 tests passed (`test_cross_tenant_student_is_denied`, `test_suggestion_vote_is_unique`).
- Frontend production build: passed with Vite.
- Docker Compose configuration and live health checks: not yet run in this implementation pass.

## Honest remaining limitations

The project contains working MVP foundations and first-stage domain APIs, but it is not complete against all acceptance criteria. Remaining work includes:
- complete role dashboards and English/Urdu workflow screens;
- full complaint assignment/status history and attachment private-storage workflows;
- WebSocket messaging and removed-member history enforcement;
- normalized academic models and CSV imports;
- complete attendance corrections and notification idempotency (now implemented for attendance/meetings; provider delivery remains);
- AI adapter, review workflow and safeguards;
- secure HttpOnly cookie authentication or refresh-token rotation;
- upload malware scanning and signed URLs;
- password reset, email verification, rate limits and session revocation;
- comprehensive 16-case backend/frontend test suite;
- Docker live health checks and restore rehearsal.
