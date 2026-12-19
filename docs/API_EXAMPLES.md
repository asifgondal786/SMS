# API quick reference

## Register first school admin
POST `/api/v1/auth/register`
```json
{
  "email": "admin@example.com",
  "password": "ChangeMe123!",
  "full_name": "School Admin",
  "school_name": "Demo School"
}
```

## Login
POST `/api/v1/auth/login` as form data:
- username: admin@example.com
- password: ChangeMe123!

Use `access_token` in the Authorization header:
`Bearer <access_token>`

## Role dashboard

GET `/api/v1/dashboard`

Returns live, tenant-scoped cards and compact panels for the caller's role. No
metrics are synthetic; every number comes from current tenant rows. Pass the
usual `Authorization` header and, when the user has several memberships,
`X-Tenant-Id`.

```json
{
  "role": "school_admin",
  "generated_at": "2026-12-12T10:30:00+00:00",
  "cards": [
    {"key": "students_total", "value": 2},
    {"key": "teachers_total", "value": 2},
    {"key": "attendance_rate", "value": 0.0, "marked": 0, "expected": 2},
    {"key": "fees_collected", "value": 1000, "currency": "PKR", "invoiced": 3000, "outstanding": 2000},
    {"key": "open_complaints", "value": 4},
    {"key": "unread_notifications", "value": 2}
  ],
  "panels": [
    {"key": "students", "link": "Students", "items": [{"id": "...", "primary": "Ali Khan", "secondary": "QA-001 · Grade 6", "badge": "active"}]},
    {"key": "complaints", "link": "Complaints", "items": []},
    {"key": "meetings", "link": "Meetings", "items": []},
    {"key": "announcements", "link": "Announcements", "items": []}
  ]
}
```

Card keys depend on the role:

- `school_admin`/`principal`: `students_total`, `teachers_total`,
  `attendance_rate`, `fees_collected`, `open_complaints`,
  `unread_notifications`.
- `accountant`: `fees_collected`, `fees_outstanding`, `invoices_total`,
  `overdue_invoices`, `unread_notifications`.
- `teacher`: `assigned_classes`, `students_total`, `attendance_rate`,
  `homework_total`, `pending_corrections`, `open_complaints`.
- `parent`: `children_total`, `attendance_rate`, `fees_outstanding`,
  `unread_notifications`; panels list only verified linked children.
- `student`: `attendance_rate`, `homework_due`, `upcoming_exams`,
  `fees_outstanding`, `unread_notifications`; panels use the student's own
  class records.
- `receptionist`: `students_total`, `available_slots`, `unread_notifications`.
- Any other role receives `unread_notifications` plus the meeting and
  announcement panels.

Panel keys are `students`, `children`, `classes`, `complaints`, `meetings`,
`announcements`, `invoices`, `homework` and `exams`; each item has `id`,
`primary`, optional `secondary` and optional `badge`, and each panel carries a
frontend `link`. The endpoint is read-only, requires authentication, rejects a
mismatched `X-Tenant-Id` with HTTP 403 and never returns another tenant's rows.

## Email verification and password reset

Both hooks are available without an access token and always return a generic
`accepted` response so account existence is not disclosed. Codes are single-use,
stored as SHA-256 hashes, expire, and are emailed through the configured
notification provider. When delivery is disabled, `delivery` is `unavailable`;
in non-production the response may include a `dev_token` for local QA.

- POST `/api/v1/auth/email-verification/request` body `{"email": "..."}`.
  A new request invalidates older unused verification codes.
- POST `/api/v1/auth/email-verification/confirm` body `{"token": "..."}`.
- POST `/api/v1/auth/password-reset/request` body `{"email": "..."}`.
  A new request invalidates older unused reset codes.
- POST `/api/v1/auth/password-reset/confirm` body
  `{"token": "...", "new_password": "..."}`. The password must meet the normal
  strength rules; success increments the user's token version so existing access
  tokens are revoked.
- GET `/api/v1/auth/me` now also returns `email_verified`.

## Create student
POST `/api/v1/students`
```json
{
  "admission_number": "STU-001",
  "full_name": "Ayesha Khan",
  "class_name": "Grade 6"
}
```

## Create conversation
POST `/api/v1/chat/conversations`
```json
{"title": "Grade 6 Parents", "kind": "group"}
```

## Send message
POST `/api/v1/chat/conversations/{id}/messages`
```json
{"content": "Welcome to the class board."}
```

Conversation membership is active-only and lifecycle-tracked:

- GET `/api/v1/chat/conversations` lists only conversations with an active
  membership; removed members disappear immediately.
- GET `/api/v1/chat/conversations/{id}/members` lists active members with
  `role_in_group`, `joined_at` and `is_creator`; only active members can read it.
- POST `/api/v1/chat/conversations/{id}/members` body `{"user_id": "..."}` is
  creator-only; re-adding a removed member reactivates the same row and is
  audited as `chat.member_added`.
- DELETE `/api/v1/chat/conversations/{id}/members/{user_id}` is allowed for the
  creator or a `school_admin`, cannot remove the creator, soft-removes the
  membership, and is audited as `chat.member_removed`.
- Removed members receive 403 for message reads/writes and member listings, and
  no longer see the conversation in their list. Re-adding restores access.

## Realtime chat (WebSocket)

WS `/api/v1/chat/conversations/{id}/ws?token=<access_token>&tenant_id=<tenant_id>`

The browser handshake cannot send an `Authorization` header, so the access token
and tenant travel as query parameters. Non-browser clients may instead send
`Authorization: Bearer <token>` and `X-Tenant-Id`.

Server frames:

```json
{"type": "ready", "conversation_id": "…", "user_id": "…"}
{"type": "message", "message": {"id": "…", "conversation_id": "…", "sender_id": "…", "content": "…", "created_at": "…"}}
{"type": "error", "detail": "content must be between 1 and 10000 characters"}
```

Client frames:

```json
{"content": "Hello from the realtime channel"}
```

Close codes: `4401` invalid/expired/revoked token or missing credentials; `4403`
not a member, removed mid-connection, disallowed origin, or an unavailable
conversation (membership is not disclosed).

REST `POST /api/v1/chat/conversations/{id}/messages` also broadcasts to connected
sockets. Every write and every delivery re-checks the database, so a removed
member's socket is closed with `4403` before the next message reaches it.

## Stage F — attendance corrections

All requests use `Authorization: Bearer <access_token>` and, when a user
belongs to multiple schools, `X-Tenant-Id: <tenant_id>`.

### List parent/student links
GET `/api/v1/parent-links`

- School staff receive all tenant links; a parent receives only their own links.
- Response includes `student_id`, `student_name`, `student_admission_number`,
  `student_class_name`, `parent_user_id`, `parent_name`, `parent_email`,
  `relationship_label` and `verification_status` (`pending`, `verified`,
  `rejected`, `revoked`).
- A parent can read their own links; students cannot access this route.

### Manage guardian links
- GET `/api/v1/users?role=parent` lists active parent accounts for the admin
  picker. Only `school_admin` may list users.
- POST `/api/v1/parent-links` creates a `pending` link from a parent account and
  a student. Repeating the same parent/student pair returns HTTP 409 while it is
  pending or verified; a rejected/revoked pair is reactivated as `pending`.
- POST `/api/v1/parent-links/{id}/approve` verifies a link.
- POST `/api/v1/parent-links/{id}/reject` rejects a pending link (409 otherwise).
- POST `/api/v1/parent-links/{id}/revoke` revokes a verified link (409
  otherwise). Verified parent access to attendance, invoices, homework, exams
  and enrollments follows this status, so revoking a link immediately removes
  the parent's access to that student's records.

### Request an attendance correction
POST `/api/v1/attendance/corrections`
```json
{
  "attendance_record_id": "<attendance record id>",
  "requested_status": "present",
  "reason": "Student was present but marked absent by mistake."
}
```

### List correction requests
GET `/api/v1/attendance/corrections?status=pending`

Reviewers (`school_admin`, `principal`) see all tenant corrections; other roles
see only requests they created. Each row includes `original_status`,
`current_status` and `requested_status` so the original attendance value is
preserved even after approval.

### Review a correction
POST `/api/v1/attendance/corrections/{id}/review`
```json
{"decision": "approved", "review_note": "Verified with the class teacher."}
```

Approving updates the attendance record and creates a parent-visible timeline
event. A record can have only one pending correction at a time.

## Stage F — in-app notifications

### List notifications
GET `/api/v1/notifications?unread_only=false&limit=50`

Returns `unread` count and the current user's notifications. Notification
creation is idempotent through a tenant/user-scoped dedupe key.

### Mark one as read
POST `/api/v1/notifications/{id}/read`

### Mark all as read
POST `/api/v1/notifications/read-all`

## Stage F — parent-teacher meetings

### Create a slot (staff)
POST `/api/v1/meeting-slots`
```json
{
  "starts_at": "2026-12-10T09:00:00+05:00",
  "ends_at": "2026-12-10T09:30:00+05:00"
}
```

### List slots
GET `/api/v1/meeting-slots`

Parents/students see only future `available` slots. Teachers see their own
slots. Administrators see all tenant slots.

### Book a slot (parent)
POST `/api/v1/meeting-bookings`
```json
{
  "slot_id": "<slot id>",
  "student_id": "<verified linked student id>",
  "parent_note": "Please discuss progress."
}
```

### List bookings
GET `/api/v1/meeting-bookings`

Parents see their own bookings; teachers see bookings for their slots;
administrators see all tenant bookings.

### Update booking status
POST `/api/v1/meeting-bookings/{id}/status`
```json
{"status": "confirmed", "teacher_note": "See you then."}
```

Allowed transitions:
- `requested` → `confirmed`, `cancelled` or `rescheduled`
- `confirmed` → `completed`, `cancelled`, `no_show` or `rescheduled`
- Parents may only cancel their own `requested`/`confirmed` booking.
- `cancelled` and `rescheduled` release the slot; `completed` and `no_show`
  close it.

### Cancel an available slot
POST `/api/v1/meeting-slots/{id}/cancel`

## Stage F — student timeline

### Read a timeline
GET `/api/v1/students/{id}/timeline`

Staff see parent-visible and staff-only events. Verified parents see only
`parent_visible` events. Students see their own parent-visible events.

### Add or upsert an event (staff)
POST `/api/v1/students/{id}/timeline`
```json
{
  "event_type": "note",
  "title": "Parent meeting scheduled",
  "description": "Discussed progress and attendance.",
  "visibility": "parent_visible"
}
```

Providing `source_type` and `source_id` updates the existing event with the same
source instead of creating a duplicate.

## Stage H — health, security headers and tokens

### Liveness
GET `/api/v1/health` returns `{"status":"ok","service":"unified-school-api"}`.

### Readiness
GET `/api/v1/health/ready` runs `SELECT 1` and returns HTTP 503 with
`{"status":"unavailable","database":"unavailable"}` when the database is not
reachable.

### Response headers
API responses include `X-Request-ID`, `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive
`Content-Security-Policy` and a `Permissions-Policy`. HSTS is enabled in
production. Clients may send their own `X-Request-ID`; invalid values are
replaced with a generated id.

### Access tokens
New tokens include `sub`, `iat`, `nbf`, `exp`, `jti`, `typ=access`, `iss` and
`aud` claims. Send them as `Authorization: Bearer <token>`. Legacy tokens
without the Stage H claims remain valid until they expire.

### Password policy
New registration and school-user passwords must be 10–128 characters and
contain at least one letter and one digit. Weak passwords return HTTP 422.

## Stage G — AI student progress assistant

AI is advisory only. A generated report is stored as a `draft` and is never
visible to parents or students until an authorised reviewer approves it. The
approved snapshot is stored separately in `parent_visible_version`, so later
edits cannot silently change what a parent saw.

### Provider status
GET `/api/v1/ai/status`

Returns `provider`, `available`, `model` and `prompt_version`. With the default
`AI_PROVIDER=disabled` (or an OpenAI-compatible provider without a key) it
returns `available: false`. The rest of the app remains functional.

### Generate a draft report (staff)
POST `/api/v1/students/{student_id}/ai-progress-reports`

- Allowed for `school_admin`, `principal` and `teacher` in the active tenant.
- Uses only recent attendance aggregates/trend, parent-visible timeline
  observations and the student's class label.
- Stores provider, model, prompt version, input references, structured content
  and safety flags.
- Returns HTTP 503 when no provider is configured and HTTP 502 when a configured
  provider fails or returns invalid output. It never returns a fabricated report.

Structured content:
```json
{
  "summary": "…",
  "strengths": ["…"],
  "areas_to_review": ["…"],
  "attendance_trend": "…",
  "subject_trends": [],
  "suggested_learning_support": ["…"],
  "evidence_references": ["attendance:2026-12", "teacher_observations:2"]
}
```

### List reports for a student
GET `/api/v1/students/{student_id}/ai-progress-reports`

Staff see drafts and reviewed reports. Verified parents and the linked student
see only `approved` reports, and receive the approved snapshot without provider
or draft metadata.

### Read one report
GET `/api/v1/ai-progress-reports/{report_id}`

Parents/students receive HTTP 404 for non-approved reports.

### Review a draft (admin/principal)
POST `/api/v1/ai-progress-reports/{report_id}/review`
```json
{
  "decision": "approved",
  "review_note": "Reviewed with the class teacher.",
  "content": {
    "summary": "Edited parent-facing summary.",
    "strengths": ["Consistent participation."],
    "areas_to_review": ["Attendance follow-up."],
    "attendance_trend": "Attendance is 92% across 25 recorded days.",
    "subject_trends": [],
    "suggested_learning_support": ["Short daily reading practice."],
    "evidence_references": ["attendance:2026-12"]
  }
}
```

- Only `school_admin` and `principal` may review.
- Only `draft` reports can be reviewed; a second review returns HTTP 409.
- `content` is optional on approval; when omitted the stored draft content is
  used.
- Approval re-runs the safety-language check. Medical, punitive, ranking or
  demeaning language returns HTTP 422 with `safety_flags`.
- Rejection stores `status: rejected` and a review note; the report stays hidden.
- Approval creates idempotent in-app `ai_progress` notifications for verified
  parents and the linked student account.

### Safety and privacy
- Student names, class labels and timeline observations are sanitised and
  treated as untrusted input.
- Prompt-injection patterns in observations add a
  `prompt_injection_suspected` flag for the reviewer.
- Providers are adapter-based (`disabled`, `mock`, OpenAI-compatible); no
  provider is hard-coded into the domain routes.
- AI output cannot diagnose conditions, rank/fail students, or recommend
  admission, retention, expulsion or discipline.

## Homework and exams

All academic routes require a tenant header (`X-Tenant-Id`) and a bearer token.
`school_admin`, `principal` and `teacher` manage records; verified parents and
linked students read their own child/student data.

### Create a subject (admin/principal)
POST `/api/v1/subjects`
```json
{
  "class_id": "<class-id>",
  "name": "Mathematics",
  "code": "MATH"
}
```
`GET /api/v1/subjects?class_id=<class-id>` lists subjects. Names are unique per
class and duplicates return HTTP 409.

### Assign homework (staff)
POST `/api/v1/homework`
```json
{
  "class_id": "<class-id>",
  "subject_id": "<subject-id>",
  "title": "Fractions worksheet",
  "description": "Complete exercises 1 to 10.",
  "due_date": "2026-12-10"
}
```
`GET /api/v1/homework?class_id=<class-id>` lists homework with submission
counts. Assignment creates idempotent in-app notifications for verified parents
and linked student accounts.

### Parent/student homework view
GET `/api/v1/students/{student_id}/homework`

Returns the class homework with the student's own `submission` object, including
status, grade and feedback. Access requires a verified parent link, the linked
student account or staff permission.

### Submit or resubmit homework
POST `/api/v1/homework/{homework_id}/submissions`
```json
{
  "student_id": "<student-id>",
  "content": "Completed all exercises."
}
```
Resubmitting updates the existing submission and clears any previous grade.
Staff can list submissions with `GET /api/v1/homework/{homework_id}/submissions`.

### Grade a submission (staff)
POST `/api/v1/homework-submissions/{submission_id}/grade`
```json
{
  "grade": "A",
  "feedback": "Nice work"
}
```

### Create an exam (staff)
POST `/api/v1/exams`
```json
{
  "class_id": "<class-id>",
  "subject_id": "<subject-id>",
  "title": "Midterm",
  "exam_date": "2026-12-15",
  "total_marks": 100
}
```
`GET /api/v1/exams?class_id=<class-id>` lists exams with result counts and
`scheduled`/`published` status.

### Record results (staff)
POST `/api/v1/exams/{exam_id}/results`
```json
{
  "records": [
    {
      "student_id": "<student-id>",
      "marks_obtained": 85,
      "grade": "A",
      "remarks": "Strong performance"
    }
  ]
}
```
Marks cannot exceed the exam total (HTTP 422), students must belong to the exam
class (HTTP 400) and duplicate students in one payload are rejected. Staff can
read saved results with `GET /api/v1/exams/{exam_id}/results`.

### Publish results (staff)
POST `/api/v1/exams/{exam_id}/publish`

Publishing is one-way; a second publish returns HTTP 409. It creates
idempotent in-app notifications for verified parents and linked students.
Parents/students only see published exams via
`GET /api/v1/students/{student_id}/exams`, and only their own result row.

## Announcements and notification delivery

### Create an announcement (staff)
POST `/api/v1/announcements`
```json
{
  "title": "School reopens on Monday",
  "body": "Please arrive by 8:00 AM.",
  "audience": "school",
  "priority": "normal",
  "expires_on": "2026-12-20",
  "publish": false
}
```
- `school_admin`/`principal` may create `audience: "school"` or `"class"`.
  Teachers may create class announcements only.
- `publish: false` stores a draft; `publish: true` publishes immediately.
- `expires_on` is optional and hides the announcement from parents/students
  after that date.

`GET /api/v1/announcements` returns staff-visible drafts/published/archived
items, while parents and students see only published, unexpired school or
class announcements for their own class. Each row includes a per-user `read`
flag.

### Publish, archive and read
- POST `/api/v1/announcements/{id}/publish` — publishes a draft and creates
  idempotent in-app notifications for the audience. A second publish returns
  HTTP 409.
- POST `/api/v1/announcements/{id}/archive` — hides the announcement from
  parents/students; archived items cannot be published again.
- POST `/api/v1/announcements/{id}/read` — marks the linked notification read.

### Delivery status and dispatch (admin/principal)
GET `/api/v1/notifications/delivery/status`
```json
{"provider": "disabled", "available": false, "channels": [], "max_attempts": 3}
```

GET `/api/v1/notifications/deliveries?status=pending` lists queued external
deliveries with masked recipients. POST
`/api/v1/notifications/deliveries/dispatch` processes up to 50 due rows for the
current school and returns `processed`/`sent`/`failed`/`deferred`/`recovered`
counts plus `max_attempts`.

Each row is claimed with a conditional update before any provider call, so a
row is never sent twice. A failed send stays `failed` with `next_attempt_at` set
to an exponentially backed-off time (`NOTIFICATION_RETRY_BASE_SECONDS` doubling
up to `NOTIFICATION_RETRY_MAX_SECONDS`) and is skipped until that time. Rows
stop being retried at `NOTIFICATION_MAX_ATTEMPTS`. A `processing` row left
behind by a crashed worker is reset to `failed` after
`NOTIFICATION_LOCK_SECONDS` and retried. `GET
/api/v1/notifications/deliveries` exposes `next_attempt_at` per row.

### Internal retry worker endpoint

`POST /api/v1/internal/notifications/dispatch` (header `X-Internal-Token:
<NOTIFICATION_WORKER_TOKEN>`) drains due deliveries across every tenant. It is
for a scheduled cron job on serverless deployments and has no user session:

- `404` when `NOTIFICATION_WORKER_TOKEN` is unset (the route is not exposed).
- `401` for a missing or wrong token.
- `409` when the delivery provider is `disabled`.
- `200` with `provider` and the same result counts when it runs.

```json
{"processed": 2, "sent": 2, "failed": 0, "deferred": 0, "recovered": 0, "max_attempts": 3, "provider": "smtp"}
```

External delivery is disabled by default and creates no delivery rows, so the
in-app notification centre keeps working with no provider configured. Set
`NOTIFICATION_PROVIDER` to `mock`, `smtp` or `webhook` and the corresponding
settings to enable it. `mock` never touches the network and is intended for
tests. Only the email channel has a stored recipient (the user email) today;
SMS/WhatsApp/push channels remain queued only after a recipient directory is
added.

## Finance and fee ledger

All finance endpoints require a staff token with role `school_admin`,
`principal` or `accountant`. Teachers, parents and students cannot manage fee
records. Amounts are whole currency units (for example PKR rupees), and the MVP
uses a single currency per invoice.

### Create a fee structure
POST `/api/v1/fee-structures`
```json
{
  "title": "Monthly tuition",
  "amount": 1500,
  "class_id": "<class-id>",
  "currency": "PKR",
  "frequency": "monthly"
}
```
Omit `class_id` for a school-wide template. Active structures with the same
title and class scope are rejected with HTTP 409.

`GET /api/v1/fee-structures?class_id=<class-id>` lists active structures for a
class plus school-wide templates. Add `include_archived=true` for history.
POST `/api/v1/fee-structures/{id}/archive` archives a structure.

### Generate invoices for a class
POST `/api/v1/fee-structures/{id}/invoices`
```json
{"period_label": "2026-12", "due_date": "2026-12-10"}
```
Creates one invoice per active student in the structure's class and returns
`created`/`skipped` counts. Generation is idempotent: the unique
`(tenant, student, fee_structure, period)` constraint means a repeated run
skips existing invoices instead of duplicating them.

### Create a single invoice
POST `/api/v1/invoices`
```json
{
  "student_id": "<student-id>",
  "title": "Lab fee",
  "amount": 300,
  "due_date": "2026-11-01",
  "period_label": "2026-11"
}
```
`status` is stored as `unpaid`, `partial`, `paid` or `void`; overdue is derived
when `due_date` is in the past and the invoice is not paid or void.

### List and read invoices
- `GET /api/v1/invoices` lists staff-visible invoices. Optional filters:
  `student_id`, `class_id` and `status` (`unpaid`, `partial`, `paid`, `void` or
  `overdue`).
- `GET /api/v1/invoices/{id}` returns one invoice with its payments.
- `GET /api/v1/invoices/{id}/payments` lists receipts for an invoice.
- `GET /api/v1/finance/summary?class_id=<class-id>` returns invoiced, collected,
  outstanding, status counts and overdue totals.
- `GET /api/v1/students/{id}/invoices` is the parent/student view. Parents see
  only verified linked children and students only their own record.

### Record a payment
POST `/api/v1/invoices/{id}/payments`
```json
{"amount": 500, "method": "bank", "reference": "TXN-1042", "note": ""}
```
Overpayment returns HTTP 422, and paid or void invoices reject further payments
with HTTP 409. Each payment receives a unique `RCPT-...` receipt number and
updates the invoice status. Payments create idempotent in-app notifications for
the student and verified guardians under `category: "finance"`.

### Void an invoice
POST `/api/v1/invoices/{id}/void`
Only invoices with no recorded payments can be voided; otherwise the API
returns HTTP 409. Void invoices are excluded from the finance summary and the
parent/student invoice list.

## Campuses, academic sessions and enrollments

Structure management is limited to `school_admin` and `principal`; staff with
the `teacher` role can list campuses, sessions, classes and enrollments.
Parents and students only see their own enrollment history through
`/students/{id}/enrollments`.

### Create a campus
POST `/api/v1/campuses`
```json
{"name": "Main campus", "code": "MAIN", "address": "1 School Road"}
```
`GET /api/v1/campuses` lists active campuses (add `include_archived=true` for
history). Duplicate names return HTTP 409. POST `/api/v1/campuses/{id}/archive`
archives a campus and returns HTTP 409 while classes are still assigned to it.

### Create an academic session
POST `/api/v1/academic-sessions`
```json
{"name": "2026-2027", "start_date": "2026-04-01", "end_date": "2027-03-31"}
```
The end date cannot precede the start date (HTTP 422), and only one active
session may exist per tenant at a time (HTTP 409). POST
`/api/v1/academic-sessions/{id}/archive` archives the active session so the next
one can be created.

### Bind a class to a campus and session
POST `/api/v1/classes`
```json
{
  "name": "Grade 6",
  "section": "A",
  "campus_id": "<campus-id>",
  "academic_session_id": "<session-id>"
}
```
Both links are optional for backward compatibility. `GET /api/v1/classes`
returns `campus_id`/`campus_name` and `academic_session_id`/
`academic_session_name` alongside the class name and section.

### Enroll one student
POST `/api/v1/enrollments`
```json
{
  "student_id": "<student-id>",
  "class_id": "<class-id>",
  "academic_session_id": "<session-id>"
}
```
Enrollment updates the student's current `class_id` and `class_name`. Archived
sessions reject new enrollments with HTTP 409. A student has one enrollment row
per session: an active row returns HTTP 409, while a previously withdrawn row is
reactivated for the new class.

### Bulk enroll a class
POST `/api/v1/enrollments/bulk`
```json
{
  "class_id": "<class-id>",
  "academic_session_id": "<session-id>",
  "student_ids": ["<student-id>", "<student-id>"]
}
```
Returns `created`, `skipped`, per-student `errors` and the enrolled rows.
Re-running the same request skips already-enrolled students, keeping the call
idempotent.

### List and withdraw enrollments
- `GET /api/v1/enrollments` supports `class_id`, `academic_session_id`,
  `student_id` and `status` (`active`, `completed`, `withdrawn`) filters and
  returns student name, admission number, class label and session name.
- POST `/api/v1/enrollments/{id}/withdraw` marks an active enrollment
  `withdrawn` and clears the student's current class when it still matches that
  class. Non-active enrollments return HTTP 409.
- GET `/api/v1/students/{id}/enrollments` is the parent/student view; parents see
  only verified linked children and students only their own record.

## Teacher assignments and workspace

Only `school_admin` may create or archive teacher assignments. `school_admin`,
`principal` and `teacher` may list assignments; a teacher only sees their own.
Parents and students receive HTTP 403.

### Assign a teacher to a class
POST `/api/v1/teacher-assignments`
```json
{
  "teacher_user_id": "<teacher-user-id>",
  "class_id": "<class-id>",
  "subject_id": "<subject-id>"
}
```
`subject_id` is optional; omitting it assigns the teacher to the class as a
whole. A subject must belong to the same class or the API returns HTTP 422.
Repeating an active teacher/class/subject combination returns HTTP 409. An
archived assignment row is reactivated instead of duplicated. The response
includes `teacher_name`, `teacher_email`, `class_label`, `subject_name` and
`status`.

### List and archive assignments
- GET `/api/v1/teacher-assignments` supports `teacher_user_id`, `class_id` and
  `include_archived=true` filters. Principals and administrators can filter by
  teacher; teachers are scoped to their own rows.
- POST `/api/v1/teacher-assignments/{id}/archive` archives an active
  assignment; archiving twice returns HTTP 409.

### Teacher workspace
GET `/api/v1/teacher-workspace`
Returns the caller's own workspace when the caller is a teacher. Staff with
`school_admin` or `principal` roles must pass `teacher_user_id` (HTTP 422
otherwise). The response contains the teacher profile, active assigned classes
with their subject names and student rosters, and workload counts
(`assigned_classes`, `students`, `homework`, `exams`, `pending_corrections`).

## Complaints and suggestions

Complaint managers are `school_admin` and `principal`. Assigned officers (any
active staff member) can add notes and move their assigned complaint forward;
only managers can assign or reject. Submitters see their own complaints, staff
see non-confidential complaints plus anything assigned to them, and managers
see all complaints in the school.

### Submit and read complaints
- POST `/api/v1/complaints` with `category`, `title`, `description`, optional
  `priority` and `confidential` (default `true`). The response includes a
  non-guessable `tracking_code` and the initial `submitted` status.
- GET `/api/v1/complaints` supports `status`, `category` and manager-only
  `assigned_to` filters.
- GET `/api/v1/complaints/{id}` returns the complaint plus `history`. Internal
  notes (`action: internal_note`) are hidden from the submitter unless the
  caller is a manager; parent-visible replies use `action: reply`.

### Manage complaints
- POST `/api/v1/complaints/{id}/status` accepts a target status. Transitions are
  enforced on the server: `submitted → under_review/assigned/rejected`,
  `under_review → assigned/action_taken/resolved/rejected`,
  `assigned → under_review/action_taken/resolved`,
  `action_taken → resolved/reopened`, `resolved → reopened`,
  `reopened → under_review/assigned/resolved`. `assigned` and `rejected` are
  manager-only; other transitions are allowed for managers or the assigned
  officer.
- POST `/api/v1/complaints/{id}/assign` with `assigned_to` (active staff user).
- POST `/api/v1/complaints/{id}/notes` with `note` and `visibility`
  (`internal` or `parent`).
- POST `/api/v1/complaints/{id}/reopen` with `reason`; only the submitter can
  reopen a complaint in `action_taken`, `resolved` or `rejected`.

### Complaint attachments

Attachments are private and access-checked on every request.

- POST `/api/v1/complaints/{id}/attachments` accepts one multipart `file` from
  the submitter, the assigned officer or a complaint manager. Allowed types are
  PDF, PNG, JPEG and WebP, validated by magic bytes and matching file extension;
  the default maximum is 2,000,000 bytes and at most 10 attachments per
  complaint.
- GET `/api/v1/complaints/{id}/attachments` returns metadata, the applicable
  limits and a short-lived signed `download_url` (default 5 minutes).
- GET `/api/v1/complaints/{id}/attachments/{attachment_id}/download?expires=…&signature=…`
  verifies the tenant, complaint visibility, expiry and HMAC signature before
  returning the bytes with `Content-Disposition: attachment`,
  `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
  Quarantined (`infected`) and uncleared (`error` while fail-closed) rows return
  `409` instead of the file.
- Files are stored privately in the database and identified by SHA-256.
- GET `/api/v1/attachments/scanning-status` reports the configured scanner
  (`provider`, `available`, `fail_closed`) and the attachment size limit.
- Malware scanning is opt-in via `ATTACHMENT_SCAN_PROVIDER` (`disabled` by
  default, or `mock`/`clamav`). When a scanner is enabled, uploads are scanned
  before storage: clean files are marked `clean`, infected files get `422` and
  are never stored (audited as `complaint.attachment_rejected`), and scanner
  failures return `503` while `ATTACHMENT_SCAN_FAIL_CLOSED=true` (the default).
- POST `/api/v1/complaints/{id}/attachments/{attachment_id}/scan` re-scans a
  stored file (submitter, assignee or manager). It returns the updated metadata
  and audits `complaint.attachment_scanned`, plus
  `complaint.attachment_quarantined` when the verdict is `infected`.
- Attachments expose `scan_status`, `scan_engine`, `scan_detail` and
  `scanned_at`. With scanning disabled, `scan_status` remains `not_scanned`;
  uploads are still content-type, extension and size checked.
- Successful uploads are audited as `complaint.attachment_added` without logging
  the file body or name.

### Submit and moderate suggestions
- POST `/api/v1/suggestions` with `category`, `title`, `description` and the
  `anonymous` display flag. New suggestions start unpublished and
  `under_review`.
- GET `/api/v1/suggestions` lists published suggestions with vote counts and the
  caller's `has_voted` state. Managers may pass `include_unpublished=true`.
- POST `/api/v1/suggestions/{id}/vote` records one vote per authenticated user;
  duplicates return HTTP 409. Anonymous suggestions return `author_name: null`.
- POST `/api/v1/suggestions/{id}/moderate` (managers only) accepts `status`
  (`under_review`, `planned`, `in_progress`, `implemented`, `declined`),
  `published` and `response`. Setting a response records `responded_at`.

## Parent feedback surveys

Feedback surveys are managed by `school_admin` and `principal`; responses are
submitted by members with the `parent` role. Surveys are `draft`, `open` or
`closed`, and parents only see open surveys. Each parent may respond once per
survey.

- GET `/api/v1/feedback/surveys` returns the caller's visible surveys. Managers
  see every survey with `response_count` and `average_rating`; parents see open
  surveys with `has_responded` and their own `my_response`.
- POST `/api/v1/feedback/surveys` (managers) accepts `title`, `description`,
  `anonymous` (default `true`) and `status` (`draft` or `open`).
- PATCH `/api/v1/feedback/surveys/{id}` (managers) updates the title,
  description, status (`draft`, `open`, `closed`) or anonymity. Anonymity cannot
  change once responses exist (HTTP 422).
- DELETE `/api/v1/feedback/surveys/{id}` (managers) deletes a survey only when it
  has no responses; use `closed` to retire a survey with responses (HTTP 409
  otherwise).
- POST `/api/v1/feedback/surveys/{id}/responses` (parents) accepts `rating`
  (1–5) and an optional `comment` (1000 characters). Duplicate responses return
  HTTP 409 and non-open surveys return HTTP 422.
- GET `/api/v1/feedback/surveys/{id}/results` (managers) returns the response
  count, average, 1–5 distribution and comments. Identified surveys include the
  respondent name and email; anonymous surveys return `respondent: null` and
  never store the respondent's user id.
- Anonymous responses use a keyed one-way deduplication key so repeat responses
  are rejected without retaining a link to the parent account. Identified
  responses are audited as `feedback.response_submitted`; anonymous responses are
  deliberately not audited to preserve anonymity. Survey changes are audited as
  `feedback.survey_created`, `feedback.survey_updated` and
  `feedback.survey_deleted`.

## User lifecycle and CSV import

Only `school_admin` can manage school accounts. Membership status controls
access: `active` keeps the account usable, while `suspended` and `archived`
memberships receive HTTP 403 on every authenticated request. A school admin
cannot change their own role or membership status.

- GET `/api/v1/users` supports `role`, `status` and `include_inactive=true`
  filters. Without `status`/`include_inactive` only active memberships return.
- PATCH `/api/v1/users/{id}` accepts optional `full_name`, `role`
  (`teacher`, `parent`, `student`, `accountant`, `receptionist`) and `status`
  (`active`, `suspended`, `archived`). Successful changes are written to
  `audit_logs`.
- POST `/api/v1/users/import` accepts `rows` with up to 500 entries, each with
  `email`, `full_name`, `role` and `password`. The response reports `created`,
  `failed` and a per-row `results` list; duplicate emails (within the import or
  already registered) fail only that row, and successful rows are audited as
  `users.imported`.

## Audit log

Only `school_admin` can read or export audit logs, and every query is scoped to
the caller's tenant.

- GET `/api/v1/audit-logs` accepts `action`, `resource_type`, `actor_id`, `q`
  (matches action, resource type/id, actor name or actor email), `date_from`,
  `date_to`, `limit` (maximum 200, default 50) and `offset`. It returns `total`,
  `limit`, `offset` and newest-first `items` with the actor summary, resource,
  IP address and metadata.
- GET `/api/v1/audit-logs/export` accepts the same filters and returns a
  UTF-8 CSV attachment (maximum 5,000 rows) with the same fields. Keys containing
  `password`, `token`, `secret`, `authorization`, `api_key`, `apikey`,
  `credential` or `private_key` are replaced with `[redacted]` in both the
  listing and the CSV.
- Each export writes an `audit.exported` event with the applied action filter
  and exported row count.

## Delegation center

Only `school_admin` can grant, list or revoke school delegations. A delegation
grants one permission code to one active tenant member at school scope, with an
optional future expiry and a mandatory reason.

- GET `/api/v1/access/permissions` returns the permission codes available in the
  school.
- GET `/api/v1/delegations` lists the tenant's delegations with grantor, grantee,
  reason, expiry and `active`/`expired`/`revoked` status.
- GET `/api/v1/delegations/me` lets any authenticated member see their own
  delegations and currently active permission codes.
- POST `/api/v1/delegations` accepts `grantee_id`, `permission_code`,
  `scope_type` (`school` only), optional `expires_at` and `reason`. Unknown
  permission codes, self-grants, past expiries and grantees outside the school
  are rejected; a second active delegation for the same grantee and permission
  returns 409. Grants are audited as `delegation.granted`.
- POST `/api/v1/delegations/{id}/revoke` sets `revoked_at` immediately and audits
  `delegation.revoked`; repeated revocation returns 409.
- Delegated permissions take effect on the next request. Class/resource scope is
  not yet enforced, so only school scope is accepted.

## Roles and permission matrix

Only `school_admin` can manage roles and user-role assignments. Every school is
seeded with system roles (`school_admin`, `teacher`, `parent`, `student`,
`accountant`, `receptionist`); custom roles can add focused permission sets.

- GET `/api/v1/roles` returns the tenant's roles with `name`, `is_system`,
  `permissions`, `user_count` and the full `permission_codes` catalogue.
- POST `/api/v1/roles` accepts a `name` and a `permissions` list drawn from the
  catalogue. Names are normalised to lowercase with `_`/`-`; duplicates return
  409 and unknown permission codes return 422.
- PATCH `/api/v1/roles/{id}` renames a custom role and/or replaces its
  permission set. The system `school_admin` role always keeps every permission
  and cannot be edited.
- DELETE `/api/v1/roles/{id}` removes a custom role, but only after all user
  assignments are removed (409 otherwise); system roles cannot be deleted.
- GET `/api/v1/users/{id}/roles` lists a member's assignments.
- POST `/api/v1/users/{id}/roles` accepts `role_id` and assigns it to an active
  member; duplicate assignments return 409, self-assignment and assigning the
  system `school_admin` role return 422.
- DELETE `/api/v1/users/{id}/roles/{role_id}` removes an assignment; self
  changes return 422.
- Effective permissions are the union of the member's legacy role, assigned
  roles and active delegated permissions. Legacy role checks on classic screens
  still apply, so a custom role adds permission-gated actions rather than
  replacing those checks. Role and assignment changes are audited as
  `role.created`, `role.updated`, `role.deleted`, `role.assigned` and
  `role.unassigned`.

## School settings

School settings are tenant-scoped and readable by any authenticated member.
Updates require the `school.settings.update` permission, which school
administrators hold by default and can also delegate.

- GET `/api/v1/settings` returns `timezone`, `default_language`,
  `attendance_allow_future`, `complaint_sla_hours`,
  `complaint_rejection_enabled`, `updated_by` and `updated_at`. A missing row is
  created with the defaults: `UTC`, `en`, future attendance blocked, 48-hour
  complaint SLA and complaint rejection enabled.
- PATCH `/api/v1/settings` accepts any subset of `timezone` (a valid IANA zone),
  `default_language` (`en`/`ur`), `attendance_allow_future` (boolean),
  `complaint_sla_hours` (1-720) and `complaint_rejection_enabled` (boolean).
  Unknown timezones and out-of-range values return 422; changes are audited as
  `settings.updated`.
- Future-dated attendance is rejected with 422 unless
  `attendance_allow_future` is enabled. The attendance day is evaluated in the
  school timezone.
- Complaint detail/list responses include `sla_hours` and an `overdue` flag when
  a non-resolved, non-rejected complaint has passed the SLA window. Rejecting a
  complaint returns 422 when `complaint_rejection_enabled` is false.
- The default language is applied when a signed-in user loads the workspace.

## Tenant IP allow-list

The school IP allow-list is tenant-scoped, off by default and managed by
`school.settings.update` (school administrators and explicit delegates). Every
other role receives `403`.

- GET `/api/v1/security/ip-allowlist` returns `available`, `enabled`,
  `entries` (canonical CIDR strings), `client_ip`, `client_ip_allowed`,
  `trust_proxy_headers`, `max_entries` and `updated_by`/`updated_at`.
  `available` is `false` when the database has not applied migration `023`;
  the rule is then treated as disabled and the rest of the API keeps working.
- PUT `/api/v1/security/ip-allowlist` replaces the whole rule:

  ```json
  {"enabled": true, "entries": ["203.0.113.10", "198.51.100.0/24", "2001:db8::/32"]}
  ```

  Entries are validated with `ipaddress`, canonicalised (`/32` and `/128` for
  single addresses), deduplicated and capped at 100. Invalid entries return
  `422`. Enabling requires the caller's resolved IP to be covered by the
  submitted list, otherwise the request returns `422` and names the address;
  submitting an empty list while enabling also returns `422`. Disabling is
  always allowed. Changes are audited as `security.ip_allowlist_updated` and
  the response carries `available: true`.
- When enabled, every authenticated tenant request from an address outside the
  list returns `403` with a message pointing to the school administrator, and
  the chat WebSocket handshake closes with `4403` before the socket is
  accepted. A blocked address cannot read or change the policy.
- Sign-in is not blocked: the policy is tenant data and is enforced after the
  token and active membership resolve.
- Behind Vercel or nginx, set `TRUST_PROXY_HEADERS=true` so
  `X-Forwarded-For`/`X-Real-IP` is used; keep it off when clients can reach the
  API directly.

## Tenant OIDC single sign-on

Single sign-on is tenant-scoped, off by default and managed by
`school.settings.update`. The client secret is stored encrypted and never
returned; responses expose only `has_client_secret`.

- GET `/api/v1/security/sso` returns `available`, `enabled`, `provider_label`,
  `issuer`, `client_id`, `has_client_secret`, `scopes`, `allowed_domains`,
  `default_role`, `jit_provisioning`, `callback_url`, `mock_provider_allowed`,
  `allowed_roles` and `updated_by`/`updated_at`. `available` is `false` when the
  database has not applied migration `024`.
- PUT `/api/v1/security/sso` creates or replaces the configuration:

  ```json
  {
    "enabled": true,
    "provider_label": "School IdP",
    "issuer": "https://idp.example.com",
    "client_id": "school-client",
    "client_secret": "replace-me",
    "scopes": "openid email profile",
    "allowed_domains": ["school.edu.pk"],
    "default_role": "student",
    "jit_provisioning": false
  }
  ```

  Omitting `client_secret` keeps the stored secret; an empty string clears it.
  Enabling requires an issuer, client ID, at least one valid email domain and a
  client secret for non-mock issuers. `default_role` is one of `student`,
  `teacher`, `parent`, `accountant` or `receptionist` (never `school_admin`).
  `mock://local` is accepted only outside production. Changes are audited as
  `security.sso_updated`.
- GET `/api/v1/auth/sso/{slug}` returns `{available, enabled, provider_label}`
  for the sign-in screen (`404` for an unknown school).
- POST `/api/v1/auth/sso/{slug}/start` with an optional
  `{"login_hint": "user@school.edu.pk"}` creates a single-use state row and
  returns `{authorization_url, expires_in}`. It returns `404` when SSO is not
  enabled, `503` before migration `024` or when the mock provider is disabled in
  production, and `403` for an inactive school.
- GET `/api/v1/auth/sso/callback` is the provider redirect target. It consumes
  the state, exchanges the authorization code at the token endpoint, validates
  the ID token (asymmetric signature via JWKS, `iss`, `aud`, `exp`, `nonce`,
  `sub`), requires the email domain to be allowed, resolves or provisions the
  membership, audits `auth.sso_login` (and `auth.sso_jit_provisioned` when a
  new user/membership was created) and redirects to the frontend with
  `?sso_code=<code>` or `?sso_error=<code>`.
- POST `/api/v1/auth/sso/exchange` with `{"code": "<sso_code>"}` returns the
  normal `access_token`, `token_type` and `tenant_id`; the code is single use
  and short-lived. Invalid, expired or reused codes return `400`.
- Errors are reported as stable codes such as `invalid_state`,
  `invalid_id_token`, `invalid_nonce`, `domain_not_allowed`, `not_provisioned`,
  `membership_inactive` and `sso_disabled`.

## Tenant SCIM 2.0 provisioning

SCIM provisioning is tenant-scoped, off until a token is generated, and managed
by `school.settings.update`. Only a SHA-256 digest and a short display prefix are
stored; the plaintext token is returned once.

- GET `/api/v1/security/scim` returns `available`, `enabled`, `has_token`,
  `token_prefix`, `token_created_at`, `scim_base_url` and `updated_at`.
  `available` is `false` when migration `025` is not applied.
- POST `/api/v1/security/scim/token` generates or rotates the tenant token and
  returns the same fields plus the one-time plaintext `token` (prefixed
  `scim_`). Rotation invalidates the previous token immediately. Audited as
  `security.scim_token_rotated`.
- DELETE `/api/v1/security/scim/token` revokes the token (`404` when none is
  configured) and returns the disabled configuration. Audited as
  `security.scim_token_revoked`.
- `/scim/v2/ServiceProviderConfig`, `/scim/v2/Users` and `/scim/v2/Groups`
  require `Authorization: Bearer <scim token>` and return
  `application/scim+json`; failures use the standard SCIM Error schema
  (`schemas: ["urn:ietf:params:scim:api:messages:2.0:Error"]`, `status`,
  `scimType`, `detail`). SCIM requests are also subject to the tenant IP
  allow-list (`403` SCIM error).
- Users map to `users` + `memberships` + `user_roles`. `userName` is the email
  (required, case-insensitive, unique per tenant). The primary role comes from
  the role extension `urn:unified-school:scim:schemas:extension:role:1.0`
  (`{"role": "teacher"}`) or `roles[0].value`; allowed values are `student`,
  `teacher`, `parent`, `accountant` and `receptionist`, defaulting to `student`.
  `school_admin` is rejected (`400 invalidValue`) and the existing school
  administrator cannot be changed through SCIM (`403`). The guardian extension
  `urn:unified-school:scim:schemas:extension:guardian:1.0` with
  `{"students": ["<student id or admission number>"]}` is accepted for parent
  accounts and creates verified `ParentStudentLink` rows; removing entries or
  the extension revokes links without deleting them.
- User list filters support a single simple expression on `userName`,
  `emails.value`, `displayName`, `name.formatted`, `active` and `id` (`eq`,
  `ne`, `co`, `sw`, `ew`, `pr`; `active` only `eq`/`ne`), plus
  `startIndex`/`count` pagination. PATCH requires
  `schemas: ["urn:ietf:params:scim:api:messages:2.0:PatchOp"]` and supports
  `active`, `name.*`, `displayName`, `userName`, `emails`, `roles`, the role
  extension and the guardian extension. PUT replaces provided attributes.
  DELETE deactivates the membership (`204`, idempotent; unknown `404`) and
  never hard-deletes users or history. Writes are audited
  (`scim.user_created`, `scim.user_updated`, `scim.user_deactivated`,
  `scim.user_reactivated`, `scim.guardian_links_updated`).
- Groups map to `roles` and `user_roles`. `displayName` is normalised to
  lowercase underscore names; duplicates return `409 uniqueness`. Members are
  user IDs (users must belong to the same tenant). List filters support
  `displayName` and `id` with `startIndex`/`count`. PATCH supports `displayName`
  and `members` (add/remove/replace, including
  `members[value eq "<user id>"]`), and PUT replaces the group. System roles
  cannot be renamed or deleted (`403`), the `school_admin` group is read-only
  (`403`), and custom groups can only be deleted when empty (`409` otherwise).
  Writes are audited (`scim.group_created`, `scim.group_updated`,
  `scim.group_deleted`).
- Before migration `025` the admin config endpoint reports `available: false`,
  admin token writes and SCIM calls return `503` naming migration `025`, and
  every other route keeps working.

## Permission-controlled chat-to-action (assistant)

Every request becomes a stored proposal and nothing runs until an eligible
reviewer approves it. Structured requests do not need an AI provider; the
optional adapter is `disabled` by default and returns `503` rather than faking
an action.

- GET `/api/v1/assistant/actions` returns the provider status (`provider`,
  `available`, `model`), the prompt version and the action catalogue with
  per-role `can_request`/`can_approve` flags. Actions: `announcement_draft`,
  `complaint_assignment`, `meeting_slot`.
- POST `/api/v1/assistant/proposals` with either structured input:
  ```json
  {
    "action_type": "announcement_draft",
    "parameters": {
      "title": "Parent meeting",
      "body": "The parent meeting is on Friday at 10am.",
      "priority": "normal"
    }
  }
  ```
  or an instruction for the configured provider:
  ```json
  {"instruction": "announcement: Sports day | Sports day starts at 9am | urgent"}
  ```
  The response is a proposal with `status=pending_approval`, `provider`
  (`structured`/`mock`/`openai_compatible`), normalized `parameters`, `summary`
  and `safety_flags`. Parameters are validated before storage (announcement
  title/body/priority, complaint tracking code plus active staff email, future
  meeting window).
- GET `/api/v1/assistant/proposals?status=pending_approval` lists proposals;
  administrators/principals see the tenant, other roles see only their own.
- POST `/api/v1/assistant/proposals/{id}/approve` executes the action for an
  eligible reviewer: `announcement_draft` creates a school-wide announcement
  with `status=draft` (never auto-published), `complaint_assignment` assigns the
  complaint, adds history and notifies the assignee, and `meeting_slot`
  requires `meetings.manage_slots` and creates an available slot. The executed
  proposal stores `result`; failures are marked `failed` with `error`.
- POST `/api/v1/assistant/proposals/{id}/reject` requires a non-empty reason,
  sets `status=rejected` and blocks later approval with `409`.
- Approval, rejection and execution are audited as `assistant.proposal_*`
  events; proposals are tenant-scoped and cross-tenant ids return `404`.

### Provider environment

- `AI_PROVIDER=disabled` (default): natural-language instructions return `503`.
- `AI_PROVIDER=mock`: deterministic parsing for tests and local QA.
- `AI_PROVIDER=openai` or `openai_compatible`: uses `AI_API_KEY`, an optional
  `AI_BASE_URL` and `AI_MODEL`; the response is validated and normalized before
  it is stored as a proposal.

## SaaS plans and billing

Tenant billing endpoints require `school_admin`, `principal` or `accountant`
(the caller's active tenant is selected as usual).

- GET `/api/v1/billing/plan` returns the effective plan, current subscription
  (or `null`), live `usage` of active students and active staff, plan `limits`,
  computed `remaining` counts, `enforcement` (`enforced`/`not_enforced`) and
  provider status. A tenant without a subscription, or one whose status is
  `cancelled`, falls back to the seeded `free` plan.
- GET `/api/v1/billing/plans` returns the active plan catalogue plus provider
  status (`checkout_enabled` is false unless `BILLING_PROVIDER=mock`).
- GET `/api/v1/billing/invoices?status=open` lists only this tenant's invoices.
- POST `/api/v1/billing/checkout` (`school_admin` only) with
  `{"plan_code": "starter"}` returns `503` while the provider is `disabled`.
  With `mock` it returns a deterministic mock session and explicitly does not
  change the subscription:
  ```json
  {
    "status": "mock",
    "plan_code": "starter",
    "session_id": "<billing event id>",
    "checkout_url": "https://billing.local/mock-checkout/<id>",
    "message": "Mock provider: no real payment is taken and the subscription is not changed automatically."
  }
  ```

Platform control-plane endpoints do not require a tenant membership and
authorize against `PLATFORM_ADMIN_EMAILS` (comma-separated emails); a tenant
administrator without that allow-list entry receives `403`. Usable endpoints:

- GET/POST `/api/v1/platform/plans`, PATCH `/api/v1/platform/plans/{id}`.
- GET `/api/v1/platform/tenants?q=qa` returns each school with plan,
  subscription, usage, limits and remaining counts.
- POST `/api/v1/platform/tenants/{tenant_id}/subscription`:
  ```json
  {
    "plan_code": "starter",
    "status": "active",
    "current_period_end": "2027-01-12T00:00:00Z",
    "cancel_at_period_end": false,
    "note": "Annual upgrade"
  }
  ```
  Creates or updates the single subscription row and appends a
  `subscription.created`/`subscription.updated` billing event.
- GET `/api/v1/platform/invoices?tenant_id=...&status=paid` lists invoices
  across tenants.
- POST `/api/v1/platform/invoices` with
  `{"tenant_id": "...", "amount_cents": 4900, "currency": "USD"}` creates a
  manual invoice numbered `INV-YYYYMM-XXXXXX`.
- POST `/api/v1/platform/invoices/{id}/mark-paid` and
  `/api/v1/platform/invoices/{id}/void` only accept `open` invoices and append
  `invoice.paid`/`invoice.voided` events.

Limit enforcement (`BILLING_ENFORCEMENT=true`, the default) checks active
students and active staff memberships before student creation, staff user
creation and bulk user import; exceeding a plan limit returns `402` with the
plan name and `used/limit` counts. A limit of `null` means unlimited. Set
`BILLING_ENFORCEMENT=false` to disable the checks without deleting billing data.

Environment:
- `BILLING_ENFORCEMENT` (default `true`).
- `BILLING_PROVIDER` (`disabled` default; `mock` for tests/local QA).
- `BILLING_CURRENCY` (default `USD`; display/default currency metadata).
- `PLATFORM_ADMIN_EMAILS` (comma-separated platform administrator emails).

## Self-hosted version, doctor and update channel

- GET `/api/v1/system/version` requires any authenticated user and returns the
  installed version, commit, channel, environment and Alembic revision:
  ```json
  {
    "version": "0.2.0",
    "commit": "",
    "channel": "stable",
    "environment": "production",
    "migration_revision": "022"
  }
  ```
- GET `/api/v1/system/doctor` requires a platform administrator or an active
  `school_admin`. It returns `status` (`ok`/`degraded`), failure and warning
  counts, and checks for `database`, `migration_revision`, `jwt_secret`,
  `environment`, `update_channel` and `database_backend`. Detail strings report
  lengths and labels, never secret values.
- GET `/api/v1/system/updates` (same administrators) reports
  `configured: false` and a detail message while `UPDATE_MANIFEST_URL` is unset.
  When configured it fetches and validates the manifest and returns
  `configured`, `current_version`, `latest_version`, `update_available`,
  `blocked`, `min_supported_version`, notes, migration labels, `download_url`
  and `sha256`. An unreachable or invalid channel returns `configured: true`
  with an `error` string instead of guessing.
- The channel never downloads or executes release code. Operators apply
  updates with `python scripts/selfhost/update.py --yes`, which backs up the
  database, rebuilds the stack and runs
  `python -m app.cli.selfhost upgrade --yes` (Alembic head).

Environment:
- `UPDATE_CHANNEL` (default `stable`).
- `UPDATE_MANIFEST_URL` (blank disables checks honestly).
- `UPDATE_CHANNEL_TOKEN` (optional bearer token for the manifest host).
- `UPDATE_CHECK_TIMEOUT_SECONDS` (default `10`).
- `APP_VERSION` (optional override of the root `VERSION` file).
- `APP_COMMIT` (optional deployed commit label).

## Analytics overview

- GET `/api/v1/analytics/overview?days=30` requires a bearer token and an
  active membership in `school_admin`, `principal` or `accountant`. The optional
  `days` query is an integer from `1` to `365` (default `30`) and is interpreted
  in the school timezone. Example response (values depend on stored rows):
  ```json
  {
    "range": {"days": 30, "since": "2026-11-15", "until": "2026-12-14", "timezone": "Asia/Karachi"},
    "students": {"active": 42, "new": 3, "by_class": [{"class_id": "...", "class_label": "Grade 5 · A", "count": 18}]},
    "attendance": {"recorded": 780, "present": 690, "late": 22, "absent": 58, "excused": 10, "rate": 91.3, "series": [{"date": "2026-11-15", "recorded": 26, "present": 24, "late": 1, "absent": 1, "excused": 0, "rate": 96.2}]},
    "fees": {"by_currency": [{"currency": "PKR", "invoiced": 500000, "collected": 320000, "outstanding": 180000, "invoice_count": 42}]},
    "complaints": {"open": 4, "overdue": 1, "created": 3, "resolved": 5, "sla_hours": 48},
    "homework": {"assigned": 12, "submissions": 210, "graded": 180},
    "messages": {"count": 340},
    "enrollments": {"active": 42, "by_class": [{"class_id": "...", "class_label": "Grade 5 · A", "count": 18}]}
  }
  ```
- `students.active`, `enrollments.*`, `complaints.open` and fee `outstanding` are
  current snapshots; the other counters cover the selected range. Fees are
  grouped by currency and never summed across currencies. `complaints.resolved`
  means the complaint currently has `status=resolved` and its `updated_at` falls
  inside the range (there is no `resolved_at` column). An empty `by_currency` or
  `by_class` list means there are no matching rows, not zero-filled demo data.

## Operational metrics

- GET `/api/v1/system/metrics` requires a platform administrator or an active
  `school_admin`; unauthenticated calls return `401` and other roles `403`. The
  snapshot never includes headers, bodies, query strings, user ids or tenant ids:
  ```json
  {
    "service": "unified-school-api",
    "started_at": "2026-12-14T09:00:00+00:00",
    "uptime_seconds": 4321.2,
    "requests": {"total": 9120, "in_flight": 1, "server_errors": 2},
    "latency_ms": {"samples": 2048, "p50": 14.2, "p95": 48.7, "p99": 121.4},
    "routes": [{"route": "GET /api/v1/students/{student_id}", "count": 210, "server_errors": 0, "avg_ms": 18.4, "status_classes": {"2xx": 205, "3xx": 0, "4xx": 5, "5xx": 0}}],
    "limitations": ["Per-process counters reset when the API instance restarts"]
  }
  ```
- Counters are per process and reset on restart. The latency reservoir holds the
  most recent 2,048 requests. Multi-instance deployments must scrape and
  aggregate each instance's snapshot externally. The scrape endpoint itself is
  excluded from the counters to avoid self-noise.

## Multi-factor authentication (TOTP)

All authenticated MFA routes accept `Authorization: Bearer <access_token>` plus
`X-Tenant-Id` when the user belongs to multiple schools. Migration `026` is
required; before it runs `GET /api/v1/auth/mfa/status` returns
`available: false`, and MFA write routes (plus `PUT /security/mfa`) return `503`
whose detail names migration `026`. Secrets, codes and tokens are never written
to audit records or logs.

- Password sign-in (`POST /api/v1/auth/login`, form `username`/`password`) and
  SSO exchange (`POST /api/v1/auth/sso/exchange`) return the normal access-token
  payload for accounts without MFA. For an MFA-enabled account they return a
  short-lived single-use challenge instead of an access token:
  ```json
  {
    "mfa_required": true,
    "mfa_challenge": "<short-lived JWT, typ=mfa_challenge>",
    "expires_in": 300,
    "token_type": "mfa_challenge",
    "tenant_id": "<tenant id>"
  }
  ```
  A user whose role (`school_admin`, `principal`, `accountant`) must enrol under
  a `required` tenant policy receives an enrolment challenge with
  `{"mfa_enrollment_required": true, "mfa_challenge": "...",
  "expires_in": 300, "token_type": "mfa_challenge", "tenant_id": "..."}`. A
  challenge token is rejected by normal access-token authentication; it is only
  accepted as `mfa_challenge` on `POST /api/v1/auth/mfa/setup`,
  `POST /api/v1/auth/mfa/enable` (enrolment challenge omits `password`) and
  `POST /api/v1/auth/mfa/verify`.
- GET `/api/v1/auth/mfa/status` returns the caller's state:
  ```json
  {
    "available": true,
    "enabled": true,
    "enrollment_required": false,
    "policy": "optional",
    "recovery_codes_remaining": 10,
    "required_roles": ["school_admin", "principal", "accountant"],
    "trust_idp_mfa": false
  }
  ```
- POST `/api/v1/auth/mfa/setup` (authenticated, or an enrolment challenge)
  creates a pending TOTP secret and returns the one-time setup material:
  `secret`, `otpauth_uri` (`otpauth://totp/...`), `issuer`, `account`,
  `digits`, `period_seconds`. The frontend renders the QR locally from the URI
  and also shows the manual key.
- POST `/api/v1/auth/mfa/enable` with
  `{"password": "<current password>", "code": "<6-digit TOTP>"}` (or
  `{"code": "..."}` with an enrolment challenge) verifies the current password
  and a valid code, activates MFA, bumps `users.token_version` and returns a
  fresh `access_token`, `token_type: "bearer"`, `tenant_id` and the ten one-time
  `recovery_codes` (shown once; only SHA-256 digests are stored).
- POST `/api/v1/auth/mfa/verify` with
  `{"mfa_challenge": "<challenge token>", "code": "<TOTP or recovery code>"}`
  completes two-step login and returns `access_token`, `token_type: "bearer"`,
  `tenant_id`, `method` (`totp` or `recovery_code`) and
  `recovery_codes_remaining`. TOTP replay within the accepted time-step window
  is rejected. Repeated invalid codes trigger a per-user lockout: the threshold
  attempt returns `401` and subsequent attempts return `429` with `Retry-After`
  until the lockout expires.
- POST `/api/v1/auth/mfa/disable` and
  `POST /api/v1/auth/mfa/recovery-codes/regenerate` require an access token plus
  `{"password": "<current password>", "code": "<TOTP or recovery code>"}`.
  Disable clears the secret, recovery codes and lockout, bumps
  `token_version` (returning a new access token) and audits `mfa.disabled`;
  regeneration replaces the ten recovery codes and returns them once.
- GET `/api/v1/security/mfa` (any active member) and PUT
  `/api/v1/security/mfa` (`school.settings.update`) read/update the tenant
  policy: `{"policy": "optional" | "required", "trust_idp_mfa": false}`.
  Responses include `available`, `policy`, `trust_idp_mfa`, `required_roles`,
  `enrolled_users`, `updated_by` and `updated_at`. SSO exchange applies local
  MFA unless `trust_idp_mfa` is explicitly enabled for the tenant.
- POST `/api/v1/users/{user_id}/mfa/reset` (same-tenant `school_admin`) and
  POST `/api/v1/platform/users/{user_id}/mfa/reset` (platform administrator)
  reset another user's MFA after a lost device: a self-reset returns `400`,
  the target is cleared and must re-enrol, the target's `token_version` is
  bumped and the action is audited as `mfa.reset_by_admin`. There is no
  email-based self-reset.

### Operator IP allow-list recovery

If a tenant's IP allow-list locks out its administrators, an operator can turn
the rule off without deleting entries (audited as
`security.ip_allowlist_disabled_by_operator`, `actor_id=null`,
`source=operator_cli`):

```powershell
python -m app.cli.selfhost disable-ip-allowlist --tenant-id <tenant-id>
python -m app.cli.selfhost disable-ip-allowlist --tenant-name "Exact School Name"
```

The output JSON reports `disabled`, `changed`, `was_enabled`, `tenant_id`,
`tenant_name`, `entries_preserved` and `audited`. Unknown or ambiguous names
exit `2`; a database missing migration `023` exits `2`.
