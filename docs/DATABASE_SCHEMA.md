# Database schema — MVP, Stage F/G and P1 academic and finance operations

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
- complaint_attachments
- suggestions, suggestion_votes
- attendance_records
- attendance_corrections
- notifications
- meeting_slots, meeting_bookings
- student_timeline_events
- audit_logs

Stage G table (Alembic `006`):
- ai_progress_reports

P1 academic tables (Alembic `007`):
- subjects
- homework
- homework_submissions
- exams
- exam_results

P1 announcements and delivery tables (Alembic `008`):
- announcements
- notification_deliveries

P1 finance and fee ledger tables (Alembic `009`):
- fee_structures
- invoices
- payments

P1 academic structure tables (Alembic `010`):
- campuses
- academic_sessions
- enrollments

P1 teacher workspace table (Alembic `011`):
- teacher_assignments

P1 parent feedback tables (Alembic `015`):
- feedback_surveys
- feedback_responses

P1 complaint attachment table (Alembic `016`):
- complaint_attachments

Auth token table (Alembic `017`):
- auth_tokens

Conversation membership lifecycle (Alembic `018`):
- `conversation_members.role_in_group`, `added_by`, `joined_at`, `status`
  (`active`/`removed`), `removed_at`, `removed_by`

Notification delivery retry scheduling (Alembic `019`):
- `notification_deliveries.next_attempt_at` (indexed) — next eligible retry
  time; null means immediately eligible.

Attachment malware scanning metadata (Alembic `020`):
- `complaint_attachments.scan_engine` — scanner that produced the verdict.
- `complaint_attachments.scan_detail` — signature/name or error summary.
- `complaint_attachments.scanned_at` — timestamp of the last scan.

Permission-controlled assistant action table (Alembic `021`):
- assistant_action_proposals

SaaS plans and billing tables (Alembic `022`):
- subscription_plans
- tenant_subscriptions
- billing_invoices
- billing_events

Core relationships:
- Tenant has many memberships, students, classes and conversations.
- User has many tenant memberships.
- `users.email_verified` records whether the email was confirmed. `users.token_version`
  is incremented on password reset, and access tokens carrying an older version
  are rejected.
- `auth_tokens` stores single-use email-verification and password-reset codes as
  SHA-256 hashes with a purpose, expiry and `used_at`; raw codes are only sent by
  email and are never stored.
- `conversation_members` keeps the membership lifecycle. Removed rows stay for
  audit but are excluded from conversation lists and every read/write. Re-adding
  reactivates the same row and resets `joined_at`; creators cannot be removed.
- Conversation has many members and messages.
- Message belongs to a sender and conversation.
- `attendance_records` is unique per tenant/student/date.
- `parent_student_links` is unique per tenant/parent/student and moves through
  `pending` → `verified` → `revoked` or `pending` → `rejected`. Re-adding a
  rejected or revoked pair reactivates the same row as `pending`; portal access
  is granted only while the link is `verified`.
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
- `subjects` is unique per tenant/class/name and links homework and exams to an
  optional subject.
- `homework` belongs to one class, optionally one subject, and stores title,
  description, due date, status and the creating staff user.
- `homework_submissions` is unique per tenant/homework/student, stores content,
  status, grade, feedback and grading metadata; a parent/student may resubmit
  and a staff member may grade.
- `exams` belongs to one class, optionally one subject, and stores exam date,
  total marks and a `scheduled`/`published` status.
- `exam_results` is unique per tenant/exam/student and stores marks, grade,
  remarks and the recording staff user. Only published exams are visible to
  parents/students.
- `announcements` stores school-wide or class-scoped notices with priority,
  draft/published/archived status, optional expiry and the creating staff user.
  Publishing fans out idempotent in-app notifications to the target members.
- `notification_deliveries` queues external-channel delivery for a notification
  per channel, with provider, masked recipient, attempts, status, last error and
  a `next_attempt_at` retry timestamp. `(notification_id, channel)` is unique, so
  retries cannot duplicate a channel, and a conditional `pending`/`failed` →
  `processing` claim prevents two workers from sending the same row. Rows are
  created only when an external provider is configured.
- `fee_structures` defines a reusable fee template, optionally scoped to one
  class, with amount, currency, frequency and active/archived status.
- `invoices` records one student charge with a title, period label, amount,
  currency, due date and stored `unpaid`/`partial`/`paid`/`void` status.
  Overdue is derived from `due_date`, not stored. The unique
  `(tenant_id, student_id, fee_structure_id, period_label)` constraint makes
  bulk generation idempotent.
- `payments` records receipts against one invoice with amount, method,
  reference, note, receiving user and unique tenant receipt number. Payment
  totals drive the invoice status and are summed for the finance summary.
- `campuses` stores a tenant's physical locations with a unique tenant/name,
  optional code/address and active/archived status.
- `academic_sessions` stores a named date range with active/archived status. The
  API allows only one active session per tenant at a time.
- `enrollments` places one student in one class for one academic session.
  `(tenant_id, student_id, academic_session_id)` is unique, so a student has a
  single enrollment record per session; withdrawing marks it `withdrawn` and
  re-enrolling reactivates the same row. `classes` gained nullable
  `campus_id` and `academic_session_id` links, and enrollment updates the
  student's current `class_id`/`class_name`.
- `teacher_assignments` links one teacher user to one class and, optionally, one
  subject of that class. `(tenant_id, teacher_user_id, class_id, subject_id)` is
  unique; archived rows are reactivated on re-assignment. It drives the teacher
  workspace rosters and workload counts.
- `complaints` carries a globally unique, non-guessable `tracking_code`,
  submitter, category, priority, confidentiality and assignment. Visibility is
  role- and assignment-scoped: managers see all, officers see assigned rows,
  submitters see their own, and other staff see only non-confidential rows.
- `complaint_history` is the immutable status/assignment/action log. Rows with
  `action = internal_note` are manager-only; `action = reply` is parent-visible.
  The status transition graph is enforced by the API.
- `complaint_attachments` (migration `016`, extended by `020`) stores private
  file bytes with the tenant, complaint, uploader, sanitised filename, detected
  content type, size, SHA-256 digest, `scan_status`, `scan_engine`,
  `scan_detail`, `scanned_at` and timestamp. Access is re-checked against the
  complaint's visibility on every download; signed URLs expire after the
  configured TTL. With scanning disabled (the default) `scan_status` stays
  `not_scanned`; enabled scanners persist `clean`, `infected` or `error`.
- `suggestions` stores category, title, body, anonymous display, moderation
  status, `published`, and the official `response`/`responded_at` fields added
  in migration `012`. Unpublished suggestions are manager-only.
- `suggestion_votes` has a database-level unique constraint on
  `(tenant_id, suggestion_id, user_id)` so one authenticated user votes once.
- `feedback_surveys` stores the title, description, `anonymous` flag and
  `draft`/`open`/`closed` status. `feedback_responses` stores a 1–5 `rating`, an
  optional comment and a unique `(survey_id, respondent_key)` pair so each parent
  responds once. For anonymous surveys, `respondent_user_id` is `NULL` and the
  `respondent_key` is a keyed one-way digest used only for duplicate prevention;
  identified surveys store the user id and audit the submission.
- `tenant_settings` (migration `014`) stores one row per tenant with `timezone`,
  `default_language`, `attendance_allow_future`, `complaint_sla_hours` (1-720),
  `complaint_rejection_enabled`, `updated_by` and `updated_at`. Defaults are UTC,
  English, future attendance blocked, a 48-hour complaint SLA and rejection
  enabled. Migration `023` adds `ip_allowlist_enabled` (default false) and
  `ip_allowlist_json` (a JSON array of canonical IP addresses/CIDR ranges,
  default `[]`); the allow-list is empty and inactive until an administrator
  enables it. Both columns are ORM-deferred with server defaults, so an
  installation at revision `022` still inserts and reads settings rows.
- `tenant_sso_configs` (migration `024`) stores one row per tenant: `enabled`
  (default false), `provider_label`, `issuer`, `client_id`,
  `client_secret_encrypted` (Fernet ciphertext derived from `JWT_SECRET`),
  `scopes` (default `openid email profile`), `allowed_domains_json` (JSON array,
  default `[]`), `default_role` (default `student`, never `school_admin`),
  `jit_provisioning` (default false), `updated_by` and `updated_at`.
- `sso_login_states` (migration `024`) holds single-use sign-in requests:
  hashed `state_hash` (unique), `nonce`, encrypted PKCE `code_verifier`,
  `redirect_uri`, optional development-only `mock_email`, `expires_at` and
  `used_at`.
- `sso_exchange_codes` (migration `024`) holds hashed single-use codes that the
  frontend exchanges for the API JWT: `tenant_id`, `user_id`, `code_hash`
  (unique), `expires_at` and `used_at`.
- `tenant_scim_configs` (migration `025`) stores one SCIM configuration per
  tenant: `enabled` (default false), `token_hash` (unique SHA-256 digest of the
  bearer token, NULL when no token is configured), `token_prefix` (short
  non-secret display prefix), `created_by`, `token_created_at`, `updated_by`,
  `updated_at` and `created_at`. Plaintext tokens are never stored.
- `user_mfa_settings` (migration `026`) stores one row per user (`user_id`
  unique): `enabled` (default false), `secret_encrypted` and
  `pending_secret_encrypted` (Fernet ciphertext encrypted with the SSO helper
  key derived from `JWT_SECRET`), `last_used_step` (highest accepted RFC 6238
  time step for replay protection), `confirmed_at`, `updated_at` and
  `created_at`. Setup stores only a pending secret until a valid code confirms
  it.
- `user_mfa_recovery_codes` (migration `026`) stores ten single-use recovery
  codes per enrolled user as unique SHA-256 `code_hash` digests with optional
  `used_at`; plaintext codes are returned once and never stored.
- `mfa_challenges` (migration `026`) backs short-lived `mfa_challenge` tokens
  with their JWT `jti`: `user_id`, `tenant_id`, `purpose`
  (`verify`/`enroll`), unique SHA-256 `token_hash`, `expires_at`, `used_at` and
  `created_at`. A challenge token has `typ="mfa_challenge"` and is rejected by
  normal access-token validation.
- `mfa_attempt_lockouts` (migration `026`) tracks per-user `failed_attempts`,
  `locked_until` and `updated_at`; code failures lock verification after the
  configured threshold and return `429` with `Retry-After`.
- `tenant_mfa_settings` (migration `026`) stores one row per tenant with
  `policy` (`optional`/`required`, default `optional`), `trust_idp_mfa` (default
  false), `updated_by`, `updated_at` and `created_at`. When required, active
  `school_admin`, `principal` and `accountant` memberships without enrolment
  are forced to enrol; SSO exchange applies local MFA unless
  `trust_idp_mfa` is enabled.
- `roles` holds the tenant's seeded system roles plus custom roles; `permissions`
  is the global permission-code catalogue, `role_permissions` maps codes to
  roles and `user_roles` assigns roles to tenant members (unique per
  tenant/user/role). Effective permissions union the membership's legacy role,
  assigned roles and active delegated permissions. The system `school_admin`
  role is protected from edits/deletion and cannot be assigned.
- `delegated_permissions` stores grantor, grantee, permission code, scope,
  `reason` (migration `013`), `expires_at` and `revoked_at`. Effective
  permissions include only active, unexpired, unrevoked rows; naive SQLite
  timestamps are treated as UTC.
- `audit_logs` records admin user-lifecycle changes (`user.updated`,
  `users.imported`), audit exports (`audit.exported`) and other admin actions
  with actor, tenant, resource and changed-field metadata. Reads are tenant-scoped
  and admin-only; credential/secret metadata keys are redacted in listings and
  CSV exports. Membership status (`active`/`suspended`/`archived`) is the access
  gate used by the authentication dependency, so status changes take effect on
  the next request.
- `subscription_plans` is the global plan catalogue (not tenant-scoped): code,
  name, price/currency/interval, optional `max_students`/`max_staff` limits,
  feature list, active flag and sort order. Migration `022` seeds `free`,
  `starter` and `growth`, and the API also seeds them lazily.
- `tenant_subscriptions` stores at most one current subscription per tenant
  (`uq_subscription_tenant`) with plan, status
  (`trial`/`active`/`past_due`/`cancelled`), provider, external reference,
  period/trial dates, `cancel_at_period_end`, creating operator and timestamps.
  A missing subscription, or a `cancelled` one, falls back to the `free` plan.
- `billing_invoices` stores manual platform invoices with a unique
  `(tenant_id, number)` pair, amount/currency, `open`/`paid`/`void` status,
  period/due/paid timestamps and the creating operator. Only open invoices can
  be marked paid or voided.
- `billing_events` is the append-only billing audit trail
  (`subscription.created`/`updated`, `invoice.created`/`paid`/`voided`,
  `checkout.session_created`) with tenant, subscription, provider, JSON payload
  and timestamp. Tenant usage counts come from active students and active staff
  memberships; enforcement is opt-in via `BILLING_ENFORCEMENT`.

Tenant-scoped tables carry tenant_id. Production expansion should add:
sections as first-class records, attendance_sessions,
invoice_items, payment_allocations, multi-currency ledger settlement,
notification_deliveries history retention, files, consent_records,
provider payment/renewal synchronisation, proration and dunning records and
AI action records.

Use UUID primary keys, whole currency units stored as integers for the MVP fee
ledger (documented multi-currency limitation), timezone-aware timestamps,
foreign keys, unique constraints and indexes. Do not store file binaries in
PostgreSQL. Keep financial ledger and audit history immutable to normal users.
