# Security checklist before production

- Replace all example secrets; use a secrets manager.
- Enforce HTTPS and secure cookie/token storage strategy.
- Add email verification, password reset, MFA and rate limiting.
- Add PostgreSQL RLS and tenant-aware composite foreign keys.
- Add explicit tenant selection for multi-school users.
- Add fine-grained permission checks to every route.
- Restrict conversation membership changes to authorized users.
- Add audit logs for sensitive actions.
- Validate and malware-scan uploads.
- Add CSRF protections if cookie-based auth is introduced.
- Add dependency scanning, SAST and penetration testing.
- Implement backup encryption, retention and restore drills.
- Establish student-data retention, guardian consent and deletion workflows.
- Do not allow LLMs direct database access; execute typed tools through authorized services.
