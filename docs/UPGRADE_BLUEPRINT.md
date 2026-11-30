# Unified School — Architecture Upgrade Blueprint

## Locked product decisions
- Deployment: both multi-tenant SaaS and self-hosted, using the same application code.
- Parent-teacher communication: both sides can initiate a request; a private conversation is established only after the target teacher approves (school policy may add admin approval).
- Personal phone numbers are never exposed in the application UI or APIs. Use internal school IDs.
- Confidential complaints are visible to the submitting parent, authorized school administrators, and explicitly assigned complaint handlers only.
- Include Student Life Timeline, Parent-Teacher Meetings, Smart Attendance Alerts, and AI Student Progress Assistant.
- UI languages: English and Urdu; use RTL layout for Urdu.

## Architecture principles
1. Modular monolith first. Keep one FastAPI deployment but isolate domains into modules; split services only when operational evidence justifies it.
2. Every tenant-owned row has `tenant_id`. Every query must scope by the active tenant and authorization scope.
3. Global `users` are separate from school-specific memberships and roles.
4. RBAC is action + resource + scope, not role-name checks alone.
5. Delegation cannot exceed the grantor's own effective permissions. Delegations are revocable and may expire.
6. Group-first chat. A group member must be explicitly authorized; removed members cannot fetch subsequent messages.
7. Soft-delete or archive operational records. Preserve financial/academic/audit history according to retention policy.
8. Use Alembic migrations; do not use `Base.metadata.create_all()` as the production migration strategy.
9. AI is advisory. Human staff approve parent-facing reports and all consequential decisions.
10. All sensitive access and mutations produce audit events.

## Domain modules
- Identity: users, tenant memberships, school switching, sessions.
- Access: roles, permissions, role_permissions, user_roles, delegated_permissions, scopes.
- School core: students, classes, subjects, class enrollments, teacher assignments, parent_student_links.
- Communication: groups/conversations, memberships, policies, messages, read receipts, contact requests, moderation.
- Parent services: complaints, assignments, attachments, history, suggestions, votes, feedback.
- Academic services: attendance, corrections, student timeline, meetings and bookings.
- Platform services: notifications, background jobs, audit logs, file storage, AI provider adapter.

## Permission model
Represent permissions as stable codes, e.g. `students.read`, `students.create`, `parents.create`, `groups.manage_members`, `complaints.assign`, `complaints.resolve`, `attendance.mark`, `meetings.manage_slots`, `school.settings.update`.
Each authorization decision evaluates tenant membership, active role permissions, delegated permissions, scope match, resource ownership/relationship, and resource visibility. Deny by default.

## Complaint visibility
- Submitter can read their own complaint and parent-safe status/history.
- Assigned complaint officer can read only complaints assigned to them.
- School admin/principal access is governed by explicit complaint-management permissions.
- Other teachers and parents have no access.
- Platform operator has no routine access to complaint content; emergency support requires time-limited, approved, audited break-glass access.

## Messaging rules
- Parent and teacher can both create communication requests.
- Teacher approval is required before a new private parent-teacher conversation starts.
- School can configure whether an admin approval step is additionally required.
- Class groups are managed by authorized class teachers/coordinators/admins.
- Parents cannot enumerate staff personal phone numbers; do not store/display phone numbers in chat payloads.
- Enforce group membership on REST and WebSocket connections and on every message read/write.
- Group policies include parent reply toggle, teacher-only announcement mode, allowed attachments, member-management scope, and moderation.

## AI progress assistant
Inputs: attendance aggregates, assessment results, subject-level trends, homework completion (if implemented), and teacher observations. Outputs: cited metrics, trends, strengths, areas to review, and suggested support activities. Store model/provider, prompt version, input data references, generated timestamp, review status, and reviewer. Do not infer diagnoses, use opaque student ranking, or automatically trigger discipline/admission decisions. Parent-facing output requires authorized human review.

## Deployment
- SaaS: one control plane, tenant-scoped school data, subscription/plan limits, per-tenant branding and configuration.
- Self-hosted: same app image and migrations, one school or configured tenant set per installation, independent secrets/database/storage/backups.
- Never hard-code SaaS-only assumptions in domain services.

## Minimum non-functional requirements
- PostgreSQL constraints and indexes for tenant and relationship keys.
- Redis-backed background jobs for notification fanout and AI generation; retry and idempotency keys.
- File upload allowlist, size limits, private object storage, signed short-lived download URLs, malware scanning hook.
- Rate limits for login, contact requests, complaints and uploads.
- Secure cookies or carefully configured short-lived access tokens with refresh rotation; no long-lived bearer token in localStorage for production.
- CSRF protection when using cookies; strict CORS; HTTPS; secret management.
- Structured logs, health/readiness checks, backup/restore drills and monitoring.
- English/Urdu localization and RTL testing.

## Migration strategy
1. Snapshot and back up the current database.
2. Add Alembic and generate a baseline migration matching current schema.
3. Add new tables and nullable columns without breaking old endpoints.
4. Backfill memberships/roles and parent-student relationships where source data exists.
5. Deploy compatibility code and verify tenant isolation.
6. Migrate chat groups and membership policies.
7. Switch frontend module-by-module; remove old endpoints only after usage and data checks.
8. Run rollback rehearsal before production migration.
