# Security checklist

## Implemented

- Tenant-scoped queries and explicit `X-Tenant-Id` membership verification.
- Role/permission and delegated-permission evaluation for protected workflows.
- JWT access tokens with `sub`, `iat`, `nbf`, `exp`, `jti`, `typ`, `iss` and
  `aud` claims. Legacy tokens without the Stage H claims remain valid until they
  expire; new tokens are validated strictly.
- Password hashing with bcrypt, a 10-character minimum, and a letter+digit
  strength requirement for new passwords. `passlib[bcrypt]==1.7.4` is pinned to
  `bcrypt==4.0.1` in `backend/requirements.txt` and `pyproject.toml` to avoid
  the passlib version-reading warning without changing stored hashes.
- Login timing equalisation for unknown emails, and database-backed rate limits
  for registration and login.
- API security headers: `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, `Permissions-Policy`, COOP/CORP, a restrictive API CSP and
  production HSTS.
- CORS method/header allow-lists instead of wildcard methods and headers.
- `X-Request-ID` propagation for support and incident correlation.
- `/api/v1/health` liveness and `/api/v1/health/ready` database readiness checks.
- Production API documentation endpoints disabled.
- Frontend security headers and CSP configured in `vercel.json`; bearer tokens
  are kept in `sessionStorage` rather than `localStorage`. On page refresh only
  an explicit `401` or `403` from `/api/v1/auth/me` for the still-current token
  ends the session; network/5xx errors, auxiliary endpoint failures and stale
  responses from a superseded token never force a sign-out. An explicit `403`
  (suspended/inactive membership or blocked network) clears the unusable local
  token and shows a clear suspended/blocked message instead of a broken
  signed-in shell, so token revocation remains authoritative without
  denial-of-session races.
- Accessible sign-in dialog, skip link, keyboard focus styles and labelled
  icon-only controls.
- AI progress assistant safeguards: provider-independent adapter, disabled by
  default with no fabricated output, tenant-scoped inputs, human review before
  parent visibility, immutable approved snapshots, sanitised untrusted text,
  prompt-injection flags, and blocking of medical, punitive, ranking or
  demeaning language before publication.
- Private complaint attachments: access checked against complaint visibility on
  every request, content/extension/size validation, database storage, SHA-256
  metadata, short-lived HMAC-signed download URLs, `private, no-store` responses
  and `nosniff`. No malware scanner is configured, so `scan_status` is reported
  as `not_scanned`.
- Email verification and password reset: single-use SHA-256-hashed codes with
  expiry, generic responses that do not disclose account existence, rate limits,
  provider-backed email delivery with an honest `unavailable` status when
  delivery is disabled, development-only code exposure, and access-token
  revocation through `users.token_version` after a password reset. (MFA recovery
  is deliberately not self-service by email; a lost device requires another
  administrator to reset it.)
- Conversation membership lifecycle: active/removed status checked on every
  conversation read/write, creator-only member additions, creator/admin
  removals, creator protection, immediate access revocation for removed members,
  audit events and tenant-scoped lookups.
- Realtime chat WebSocket: token/tenant-authenticated handshake with origin
  allow-listing, token-version (revocation) checks on connect, and a fresh
  database re-check before every message write and every delivery. Removed
  members are closed with `4403` before broadcast, so a stale socket cannot keep
  receiving messages. Frames are size-limited, JSON-validated and capped at
  10,000 characters. Query-string tokens can appear in reverse-proxy access logs;
  self-hosted operators must redact query strings or terminate TLS/access logging
  accordingly, and browsers cannot send an Authorization header on a WebSocket
  handshake.
- Notification delivery retry worker: rows are claimed with a conditional
  `UPDATE` (`pending`/`failed` → `processing`) before the provider call, so a
  duplicate worker run cannot send the same row twice. Failures back off
  exponentially and stop at `NOTIFICATION_MAX_ATTEMPTS`; a crashed worker's
  `processing` row is recovered after `NOTIFICATION_LOCK_SECONDS`. The internal
  dispatch endpoint is token-guarded (`X-Internal-Token`), returns `404` when no
  worker token is configured and `401` for a missing or wrong token. No recipient
  is ever written to logs.
- Tenant IP allow-list (off by default): administrator-managed IPv4/IPv6/CIDR
  entries, enforced after authentication on every tenant HTTP route and on the
  chat WebSocket handshake. Enabling requires the caller's own address, a blocked
  caller cannot read or change the policy, and changes are audited. The client
  address is the socket peer unless `TRUST_PROXY_HEADERS=true` is set behind a
  trusted proxy/edge, because those headers are spoofable when clients connect
  directly.
- Tenant OIDC single sign-on (off by default): authorization-code + PKCE flow
  with a single-use hashed state row and nonce; ID tokens are verified against
  the provider JWKS using asymmetric algorithms only (`iss`, `aud`, `exp`,
  `nonce`, `sub`). Allowed email domains are mandatory, unknown users and
  memberships are rejected unless JIT provisioning is explicitly enabled, and
  JIT can never assign `school_admin`. The client secret is encrypted with
  Fernet using a key derived from `JWT_SECRET` and is never returned or audited;
  rotating `JWT_SECRET` requires re-entering stored SSO secrets. The callback
  issues a short-lived single-use exchange code that the frontend trades for the
  normal JWT. Failures redirect with safe codes; sign-ins and JIT provisioning
  are audited. `mock://local` is accepted only outside production, and a
  pre-migration database reports `available: false` without affecting other
  routes. SAML is not implemented.
- Tenant SCIM 2.0 provisioning (off until a token is generated): one bearer
  token per school, returned once in plaintext and stored only as a SHA-256
  digest plus a non-secret prefix; rotating or revoking takes effect immediately
  and is audited. SCIM calls require the token, return `application/scim+json`
  with standard Error responses, and are subject to the school IP allow-list.
  SCIM users map to school memberships with allowed roles `student`, `teacher`,
  `parent`, `accountant` and `receptionist`; `school_admin` can never be assigned
  and the existing school administrator cannot be modified through SCIM.
  Deactivation and `DELETE` set the membership to `inactive` and never
  hard-delete users or history; removed guardian links are revoked, not deleted.
  SCIM groups map to roles: system roles cannot be renamed or deleted, the
  `school_admin` group is read-only, and custom groups can only be deleted when
  empty. Before migration `025` the feature reports `available: false` and SCIM
  writes return `503` without affecting other routes.
- Multi-factor authentication (TOTP, migration `026`, optional by default):
  RFC 6238 codes with a small skew window, per-time-step replay protection,
  short-lived single-use `mfa_challenge` tokens (`typ="mfa_challenge"`) that
  never validate as access tokens and are stored only as SHA-256 digests, and
  per-user lockout after repeated invalid codes. TOTP secrets are encrypted at
  rest with the SSO client-secret Fernet helper keyed from `JWT_SECRET`; ten
  single-use recovery codes are shown once and stored only as SHA-256 digests.
  Enrolment requires the current password (or a fresh enrolment challenge from
  successful primary sign-in); enable, disable and recovery-code regeneration
  bump `users.token_version`, invalidating older sessions. Disable and
  regenerate require both the current password and a valid TOTP/recovery code.
  Schools can require MFA for `school_admin`, `principal` and `accountant`
  roles: unenrolled members are forced to enrol (never permanently locked out)
  after password sign-in, and other APIs stay blocked until enrolment. SSO
  applies local MFA unless the tenant explicitly trusts the IdP's MFA. Lost
  devices are reset only by another `school_admin` in the same tenant (or a
  platform administrator), are audited as `mfa.reset_by_admin`, bump the target's
  token version and require re-enrolment; there is no email self-reset. Audit
  records never contain secrets, codes or tokens. Rotating `JWT_SECRET` makes
  stored MFA secrets unreadable until affected users re-enrol (an admin reset is
  available). Before migration `026` MFA reads report `available: false` and
  MFA writes return `503` naming migration `026`.
- Operator IP allow-list recovery: `python -m app.cli.selfhost
  disable-ip-allowlist --tenant-id <id>` (or exact case-insensitive
  `--tenant-name`) turns off only the target tenant's allow-list, preserves its
  entries and writes an audit row `security.ip_allowlist_disabled_by_operator`
  with `actor_id=null` and `source=operator_cli`. Ambiguous names or a missing
  migration `023` return exit code `2` without changes.
- Encrypted backups and restore drills: a daily GitHub Actions workflow runs
  `pg_dump --format=custom --schema=public --no-owner --no-privileges` against
  `BACKUP_DATABASE_URL` (libpq session-pooler URL) inside a pinned `postgres:17`
  container, rejects dumps smaller than 4 KiB or without `TABLE DATA public`,
  encrypts with `age` to `BACKUP_AGE_RECIPIENT` before upload, and stores only
  the `.dump.age` artifact for 30 days. Missing secrets fail the job loudly and
  secrets are never echoed. The age private identity stays outside the
  repository (not in GitHub); restore drills (`scripts/ops/restore_drill.ps1`
  and `.sh`) decrypt/restore only into a throwaway `postgres:17` container that
  is always removed, and print the Alembic revision, user count and public table
  count.

## Remaining before production hardening is complete

- Replace example secrets and store them in a managed secrets service.
- Enforce secure cookie authentication or refresh-token rotation; add CSRF
  protection if cookies are introduced.
- Add PostgreSQL RLS and tenant-aware composite foreign keys.
- Add fine-grained permission checks to every route.
- Run multiple API instances with a shared realtime backplane (Redis/pub-sub) if
  WebSockets are enabled; the current hub is in-process, and Vercel serverless
  deployments use REST polling because they cannot host long-lived sockets.
- Add audit logs for actions that are not yet covered (the append-only audit
  system, filters and CSV export are implemented).
- Configure a real malware-scanning engine (the adapter, fail-closed behaviour,
  rescan flow and signed downloads are implemented; deployments default to
  `ATTACHMENT_SCAN_PROVIDER=disabled`).
- Add dependency scanning, SAST, container scanning, CSP reporting and an
  external penetration test.
- Establish student-data retention, guardian consent and deletion workflows
  (enterprise retention automation is pending).
- Add SAML for enterprise identity management (OIDC single sign-on, SCIM 2.0
  provisioning and TOTP MFA are implemented).
- Do not allow LLMs direct database access; execute typed tools through
  authorized services.
