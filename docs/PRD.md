# Product Requirements Document — Unified School

## Product
Unified School: multi-tenant school management, communication and workflow platform.

## Platforms
- Managed multi-tenant SaaS
- Independently deployable self-hosted installation
- Responsive web application and installable PWA
- English and Urdu localization

## Personas
Platform administrator, school administrator, principal, teacher, parent/guardian, student, accountant, receptionist.

## Product pillars
1. School administration dashboard
2. Academic operations
3. Parent/student portals
4. Integrated chatboard
5. Notifications and announcements
6. Permission-controlled chat-to-action
7. AI assistant
8. SaaS subscriptions and self-hosting

## MVP scope in this repository
- Tenant bootstrap during administrator registration
- JWT authentication
- Tenant membership and role
- Tenant-scoped student CRUD (create/list)
- Tenant-scoped classes (create/list)
- Conversation creation and membership
- Member-checked message send/list
- React dashboard, student list and chatboard UI
- Docker Compose development deployment

## Out of scope for this MVP
Full attendance, fee ledger, exams, timetable, parent/teacher portals, billing, WhatsApp/SMS, AI tool execution, file uploads, advanced analytics and production compliance.

## Acceptance criteria
- A school admin can bootstrap a school account.
- Authenticated users can access only their active tenant context.
- Student records are filtered by tenant.
- Chat messages are visible only to conversation members.
- Frontend can sign in, display students and create/send messages.
- Services start through Docker Compose.
