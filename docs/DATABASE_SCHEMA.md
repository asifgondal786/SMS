# Database schema — MVP plus Stage F and Stage G

Core MVP tables:
- tenants
- users
- tenant_memberships
- students
- classes
- conversations
- conversation_members
- messages
- auth_rate_limit_buckets

Upgrade/Stage F tables (Alembic `001`–`005`):
- roles, permissions, role_permissions, user_roles, delegated_permissions
- parent_student_links
- communication_requests
- group_policies
- complaints, complaint_history
- suggestions, suggestion_votes
- attendance_records
- attendance_corrections
- notifications
- meeting_slots, meeting_bookings
- student_timeline_events
- audit_logs

Stage G table (Alembic `006`):
- ai_progress_reports

Core relationships:
- Tenant has many memberships, students, classes and conversations.
- User has many tenant memberships.
- Conversation has many members and messages.
- Message belongs to a sender and conversation.
- `attendance_records` is unique per tenant/student/date.
- `attendance_corrections` references one attendance record, stores the original
  and requested status, and has `pending`/`approved`/`rejected` status; only one
  pending correction per record is enforced by the API.
- `notifications` is unique per tenant/user/dedupe key, giving idempotent
  notification creation.
- `meeting_bookings` references a slot, parent and student; status transitions
  are validated by the API and a partial unique index allows only one active
  (`requested`/`confirmed`) booking per slot.
- `student_timeline_events` supports parent-visible and staff-only visibility and
  can be upserted by `source_type` + `source_id`.
- `ai_progress_reports` stores advisory report content, provider/model, prompt
  version, input references, safety flags, reviewer and review status. Drafts
  are never parent-visible. On approval, `parent_visible_version` stores the
  exact approved JSON snapshot and `published_at` records publication. Indexes
  cover tenant/student and tenant/status lookups.

Tenant-scoped tables carry tenant_id. Production expansion should add:
campuses, academic_sessions, sections, subjects, teacher_assignments,
enrollments, attendance_sessions, homework, homework_submissions, examinations,
exam_results, fee_structures, invoices, invoice_items, payments,
payment_allocations, announcements, notification_deliveries, files,
consent_records, subscriptions and AI action records.

Use UUID primary keys, NUMERIC for money, timezone-aware timestamps,
foreign keys, unique constraints and indexes. Do not store file binaries in
PostgreSQL. Keep financial ledger and audit history immutable to normal users.
