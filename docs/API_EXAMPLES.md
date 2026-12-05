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

## Stage F — attendance corrections

All requests use `Authorization: Bearer <access_token>` and, when a user
belongs to multiple schools, `X-Tenant-Id: <tenant_id>`.

### List parent/student links
GET `/api/v1/parent-links`

- School staff receive all links in the tenant.
- A parent receives only their own verified/pending links.
- Response includes `student_id`, `student_name`, `parent_user_id`,
  `parent_name`, `relationship_label` and `verification_status`.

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
