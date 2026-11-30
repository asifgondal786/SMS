# MASTER IMPLEMENTATION PROMPT — UNIFIED SCHOOL

You are the senior full-stack engineer responsible for upgrading this existing repository. Work in the repository itself. Do not replace the project with a fresh template and do not merely write a plan. First inspect every existing source file, then implement the approved architecture in small, testable increments while preserving existing working functionality and data.

## 0. Product decisions — LOCKED

1. Product: Unified School, a school operating and communication platform.
2. Deployment: BOTH multi-tenant SaaS and self-hosted installations. Use the same application/domain code for both. SaaS adds platform-level tenant and subscription management; self-hosted uses independent deployment configuration, secrets, database, storage and backups.
3. Communication: BOTH parents and teachers may initiate a communication request. A new private parent-teacher conversation is created only after the target teacher approves. School policy may require an additional admin approval. Do not silently enable unrestricted parent-to-teacher DMs.
4. Privacy: Never expose teacher or staff personal phone numbers to parents or other users. Use internal School IDs in the UI and APIs. Do not return phone fields in chat/member serializers.
5. Confidential complaints: Visible to the submitting parent, explicitly assigned complaint officer(s), and school administrators who possess explicit complaint permissions. Other teachers and parents must not see them. Platform operator has no routine access to complaint content.
6. Include these features: Student Life Timeline, Parent-Teacher Meeting Booking, Smart Attendance Alerts, AI Student Progress Assistant.
7. Include complete parent dashboard, complete school admin control center, teacher dashboard, role-based navigation, English/Urdu localization and proper Urdu RTL layout.
8. Existing stack: React + Vite + JavaScript frontend; FastAPI + SQLAlchemy backend; PostgreSQL; Redis; Docker Compose. Keep this stack unless a documented technical blocker requires a change.

## 1. Mandatory engineering rules

- Start by inspecting the whole repository, README, models, routes, dependencies, Docker configuration and existing UI. Record current behavior and compatibility risks.
- Do not delete or overwrite working modules just to simplify the implementation.
- Do not claim a feature is complete unless its backend, frontend, authorization, persistence, tests and documentation are implemented.
- No fake/demo buttons, dead navigation, hard-coded dashboard metrics presented as real data, or placeholder API success responses.
- No secrets, API keys, real credentials or production URLs in source control. Update `.env.example` only with safe placeholders.
- Use database migrations (Alembic). `create_all()` may remain for local development only; it is not a production migration strategy.
- All tenant-owned records must be tenant-scoped. Every endpoint, query, WebSocket and background job must establish tenant context and verify resource scope.
- Deny by default. Frontend hiding is not authorization; enforce every permission on the server.
- Use transactions for multi-row operations. Handle uniqueness conflicts and concurrent updates.
- Use UTC timestamps in storage and render in the school's configured timezone.
- Add structured validation, pagination, consistent error responses and API versioning.
- Use soft deletion/archive for students, parents, teachers and important records. Preserve audit, academic and financial history under a documented retention policy.
- Add tests for every security boundary and critical workflow. Run tests and builds before declaring completion.

## 2. Required first deliverable: repository audit

Before changing code, produce `docs/CURRENT_CODE_AUDIT.md` with:
- Current file/module map.
- Existing database tables and relationships.
- Existing API routes and their authorization behavior.
- Frontend routes/screens and implemented vs placeholder behavior.
- Bugs and risks, especially tenant isolation, chat membership, token storage, CORS, password handling, migration strategy and missing tests.
- Data migration/compatibility plan.

Do not stop after writing the audit; proceed with implementation.

## 3. Identity, tenant and authorization

Implement:
- Global user identity, school-specific tenant memberships and explicit school switching.
- A user may belong to multiple schools and may have different roles in each school.
- Roles, permissions, role-permission assignments, user-role assignments, delegated permissions and scope constraints.
- Permission codes such as `students.read`, `students.create`, `parents.create`, `parents.deactivate`, `groups.create`, `groups.manage_members`, `complaints.read_assigned`, `complaints.assign`, `complaints.resolve`, `attendance.mark`, `meetings.manage_slots`, `school.settings.update`.
- Authorization evaluates: active user, active tenant membership, effective role permissions, delegated permissions, scope match (school/class/department/resource), parent-child relationship and resource visibility.
- Delegation cannot grant a permission the grantor does not possess. It must support expiration, revocation, grantor/grantee, scope, reason and audit event.
- A teacher delegated to manage Class 5 parents cannot manage Class 6 or delete a student record unless separately authorized.
- Create an explicit platform Super Admin boundary separate from School Owner/Principal/School Admin. Platform-level authority must not imply routine access to school confidential content.

Add tests proving cross-tenant access is denied even when IDs are guessed or supplied directly.

## 4. School and parent identity relationships

Implement:
- Parent/guardian accounts and verified `parent_student_links`.
- One parent account can be linked to multiple children; a student may have multiple authorized guardians.
- Parent sees only linked children and only fields permitted by school policy.
- Linking requires a verification/approval workflow. Never trust a client-supplied student ID as proof of guardianship.
- Student, class, subject, class enrollment, teacher assignment and academic session relationships should be normalized.
- Provide CSV import with validation and row-level error reporting, but do not silently accept malformed records.

## 5. Group-first communication

Implement real group messaging, not just a conversation table:
- Class Parents Group, Teachers Group, School Announcements, Subject Group, approved parent-teacher conversation and school management groups.
- Group membership records include role in group, added_by, joined_at, removed_at/status and tenant_id.
- Group policies: who can create groups, add/remove members, post announcements, reply, attach files and moderate.
- Parents and teachers can both initiate a contact request. Request has requester, target teacher, relevant student, purpose, status, timestamps and reviewer.
- Teacher approval is required before private parent-teacher conversation creation. Support optional additional admin approval via tenant settings.
- A teacher may manage only groups/classes in their authorized scope. A teacher can add/remove parents only when `groups.manage_members` is granted for that class/group.
- Parent cannot enumerate staff personal contact information. Teacher phone number must never be serialized or rendered in the parent-facing UI.
- Add message pagination, read receipts, edit/delete policy, pinned announcements, attachment validation and moderation/report flow.
- Enforce membership for every REST and WebSocket read/write. A removed member cannot fetch messages sent after removal. Define and test whether historic messages remain visible according to school policy.
- WebSocket authentication must verify tenant, group membership and permissions. Do not trust group IDs from the client.
- Add rate limits and abuse controls for contact requests and messaging.

## 6. Parent portal

Build a complete parent dashboard with:
- Child switcher for multiple linked children.
- Student overview: attendance, homework if available, results, fee status if implemented, teacher remarks, announcements and upcoming events.
- Complaint portal: category, title, description, priority, confidential flag, attachments, tracking code, status history and permitted parent-facing responses.
- Suggestion portal: categories, anonymous option, status tracking, published suggestions and one-vote-per-parent voting.
- Parent feedback/satisfaction surveys with configurable anonymity.
- Contact request interface and approved communication list.
- Meeting booking and attendance notification preferences.
- Student timeline filtered by parent-visible events only.
- English/Urdu toggle, accessible forms, responsive mobile-first design and RTL correctness.

## 7. Complaint and suggestion workflows

Complaint states: `submitted`, `under_review`, `assigned`, `action_taken`, `resolved`, `reopened`, `rejected` (if school policy enables rejection). Enforce valid state transitions on the server.

Complaint requirements:
- Generate a unique, non-guessable tracking code.
- Confidential visibility rules described in locked decisions.
- Assign/reassign to authorized officers; an officer sees only assigned complaints.
- Internal notes must be distinct from parent-visible replies.
- Attachment access must be checked on every download; use private storage and short-lived signed URLs.
- Full status/assignment/action history and audit log.
- Escalation/overdue tracking and parent satisfaction after resolution.
- Parent can request reopening with a reason.

Suggestion requirements:
- Category, title, body, anonymous display option, moderation, publish/unpublish, status roadmap (`under_review`, `planned`, `in_progress`, `implemented`, `declined`).
- One vote per authenticated eligible parent per suggestion; prevent duplicate votes at database level.
- Admin response/reason and duplicate suggestion detection as an optional AI assist (human confirmation required).
- Anonymous display must not mean anonymous abuse is untraceable to authorized safety controls; explain privacy policy clearly.

## 8. Admin control center

Create a separate admin experience with:
- Overview metrics sourced from real API data.
- User lifecycle: add/edit/suspend/archive/restore users; bulk CSV import; invite/verify accounts; manage parent-child links.
- Academic structure: classes, sections, subjects, academic years, teacher assignments and enrollments.
- Custom roles and permission matrix.
- Delegation center with scope, expiry, revocation and grantor limits.
- Group and announcement management.
- Complaint center with assignment, priority, escalation and resolution.
- Suggestion moderation and voting results.
- Attendance oversight and correction approvals.
- Meeting calendar and scheduling.
- Audit log search/filter/export with sensitive fields redacted.
- School settings: timezone, languages, attendance rules, complaint SLA, communication policy, privacy and notification settings.
- Destructive actions require confirmation and produce audit events.
- Admin must not bypass tenant scope; school admin is not platform super admin.

## 9. Teacher experience

Create a teacher dashboard scoped to assigned classes/subjects:
- Class roster and student details permitted by role.
- Attendance marking and correction handling.
- Class parent groups and group announcement controls.
- Parent contact request inbox with approve/reject and reason.
- Meeting slot management and booking list.
- Student timeline events/teacher remarks with visibility settings.
- Assigned complaints only when explicitly delegated; do not expose confidential complaints by default.
- Teacher's personal phone number must not be displayed to parents.

## 10. Student timeline

Create a unified chronological event feed with event type, title, description, source reference, actor, timestamp and visibility. Include admission, attendance, assessments/results, achievements, approved teacher remarks, events and meetings where appropriate. Restrict sensitive disciplinary or internal events from parent/student views unless explicitly approved. Avoid duplicating source records: timeline events should reference source records and be generated transactionally or through idempotent background jobs.

## 11. Attendance and notifications

- Attendance statuses: present, absent, late, excused (configurable).
- Unique constraint per tenant/student/date/session.
- Only assigned/authorized staff can mark attendance.
- Parent can submit correction request; teacher/admin reviews it. Preserve original record and correction history.
- Generate parent notifications according to tenant timezone and preferences.
- Use background jobs, retries and idempotency keys to prevent duplicate notifications.
- Provide in-app notification center; email/SMS/WhatsApp should be provider adapters and disabled until configured.

## 12. Parent-teacher meetings

- Teachers/admin create availability slots with timezone-aware start/end and capacity.
- Parent can book only for a linked child.
- Prevent overlapping bookings and double booking using transaction/constraint/locking.
- Support requested, confirmed, rescheduled, cancelled, completed, no_show statuses.
- Both sides receive notifications; expose only necessary meeting details.
- Post-meeting notes have visibility settings and audit history.

## 13. AI Student Progress Assistant

Implement a provider-independent AI adapter. Do not hard-code a single provider.
- Input only the minimum required data and respect tenant/parent/teacher access.
- Produce structured output: summary, strengths, areas to review, attendance trend, subject trends, suggested learning support and evidence references.
- Store provider/model, prompt version, input data references, generated_at, reviewer, review status and parent-visible version.
- Human teacher/admin review required before parent-facing publication.
- AI must not diagnose conditions, assign punitive labels, autonomously fail/rank students, make admissions decisions or trigger disciplinary action.
- If no API key is configured, app remains functional and clearly reports AI unavailable; never fake AI results.
- Add prompt-injection/data-exfiltration safeguards; treat student text/uploads as untrusted input.

## 14. Security and privacy

- Replace insecure long-lived localStorage token handling for production with secure HttpOnly cookies + CSRF protections, or a documented short-lived access/refresh rotation design.
- Password hashing with a currently maintained secure algorithm and parameters; add password reset/email verification hooks.
- Rate limit auth, contact requests, complaint submissions and uploads.
- Strict CORS allowlist; HTTPS in production; secure headers.
- Validate upload MIME by content, file extension, size and malware scan status; store files privately.
- Audit sensitive reads where appropriate, and all sensitive mutations.
- Redact PII/secrets from logs.
- Implement account/session revocation when a user is suspended or membership removed.
- Add backup/restore documentation and test a restore.
- Never log complaint bodies, student private notes, passwords, tokens or uploaded file contents.

## 15. Frontend UX and accessibility

- Separate dashboards/navigation by effective role; support role switching only when the user actually has that membership/role.
- Do not expose disabled features as if functional. Show clear “not configured” or “coming later” labels only where appropriate.
- English and Urdu translation dictionaries; use CSS logical properties and `dir="rtl"` for Urdu, not manual text reversal.
- Responsive layouts for desktop/tablet/mobile; keyboard accessibility, labels, focus states and readable contrast.
- Loading, empty, error, permission-denied and success states for every data screen.
- Confirm destructive operations and show audit-relevant outcomes.
- Never display staff personal numbers or confidential complaint content to unauthorized roles.

## 16. Database and migration work

- Add Alembic and a baseline migration for the existing schema.
- Add the new domain tables: roles, permissions, role_permissions, user_roles, delegated_permissions, parent_student_links, communication_requests, group_policies, complaints, complaint_history, complaint_assignments (or equivalent), complaint attachments, suggestions, suggestion_votes, parent_feedback, attendance_records, attendance_corrections, meeting_slots, meeting_bookings, student_timeline_events, notifications, audit_logs, and any supporting tables needed.
- Add tenant-aware foreign keys/unique constraints/indexes. Where feasible, enforce tenant consistency with composite constraints rather than relying only on application code.
- Do not destructively rename/drop existing tables without a staged migration and rollback plan.
- Add seed/bootstrap logic for system permissions and initial school roles.

## 17. Testing acceptance criteria

Write unit, integration and frontend tests. At minimum prove:
1. School A cannot read/update School B records.
2. Parent A cannot read Parent B's child, complaint, messages or meetings.
3. Teacher sees only assigned classes unless delegated additional scope.
4. Delegation cannot exceed grantor permissions; expired/revoked delegation fails immediately.
5. Parent contact request does not create a private chat until teacher approval.
6. Personal phone numbers never appear in parent-facing responses or rendered chat UI.
7. Non-members cannot read/send group messages; removed members cannot read future messages.
8. Confidential complaint is visible only to submitter, assigned handler and explicitly authorized admins.
9. Complaint status transitions are validated and history is preserved.
10. Duplicate suggestion votes and duplicate daily attendance are rejected.
11. Parent can book only a linked child's meeting; slot cannot be double-booked.
12. Attendance notification is idempotent.
13. AI report cannot be published to parents without human approval.
14. Suspended user/membership loses access and active sessions are revoked.
15. English and Urdu/RTL screens render correctly.
16. Existing registration/login/student/class functionality remains compatible or has a documented migration path.

Run backend tests, frontend tests, lint/build and Docker Compose health checks. Report exact commands and outcomes. Do not claim tests passed if they were not run.

## 18. Required deliverables

Update/create:
- `docs/CURRENT_CODE_AUDIT.md`
- `docs/UPGRADE_BLUEPRINT.md`
- `docs/ARCHITECTURE.md`
- `docs/DATABASE_SCHEMA.md`
- `docs/API_EXAMPLES.md`
- `docs/SECURITY.md`
- `docs/DEPLOYMENT.md`
- `docs/TESTING.md`
- Alembic migrations
- Backend modules/services/schemas/routes
- Frontend role-based dashboards and module screens
- Automated tests
- Updated `.env.example`, Docker Compose and README
- `docs/IMPLEMENTATION_STATUS.md` listing implemented, partial, not implemented, test results and known limitations

## 19. Execution protocol

Work in these stages and keep the repository runnable after each stage:
A. Audit and test baseline.
B. Database migrations + identity/tenant/RBAC.
C. Parent-child links + admin/teacher user management.
D. Group-first chat + contact request approval.
E. Complaints + suggestions.
F. Attendance + timeline + meetings.
G. AI progress assistant with human review.
H. Security hardening, accessibility, deployment and end-to-end tests.

At each stage:
- Make code changes, not just plans.
- Run relevant tests and build.
- Fix regressions before proceeding.
- Update implementation status and docs.
- Preserve backward compatibility where possible.

At the end, provide a concise completion report with files changed, features actually implemented, migration commands, test/build results, run instructions and honest remaining limitations. If a requirement cannot be completed, explain exactly what remains and why. Do not represent scaffolding as finished functionality.
