# Database schema — MVP

Tables:
- tenants
- users
- tenant_memberships
- students
- classes
- conversations
- conversation_members
- messages

Core relationships:
- Tenant has many memberships, students, classes and conversations.
- User has many tenant memberships.
- Conversation has many members and messages.
- Message belongs to a sender and conversation.

Tenant-scoped tables carry tenant_id. Production expansion should add:
campuses, academic_sessions, sections, subjects, teacher_assignments,
guardian_links, enrollments, attendance_sessions, attendance_records,
homework, homework_submissions, examinations, exam_results,
fee_structures, invoices, invoice_items, payments, payment_allocations,
announcements, notification_events, notification_deliveries,
files, audit_logs, consent_records, subscriptions and AI action records.

Use UUID primary keys, NUMERIC for money, timezone-aware timestamps,
foreign keys, unique constraints and indexes. Do not store file binaries in
PostgreSQL. Keep financial ledger and audit history immutable to normal users.
