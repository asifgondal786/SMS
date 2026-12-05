# Testing

## Backend

```powershell
cd backend
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
pytest -q
```

The current suite contains 26 tests:

- `test_security_boundaries.py` — cross-tenant access denial and
  database-enforced duplicate suggestion voting.
- `test_stage_f.py` — attendance corrections, linked-parent access, tenant
  isolation, notification idempotency, meeting lifecycle and timeline
  visibility.
- `test_stage_h.py` — security headers, request-id handling, CORS allow-list,
  database readiness, development docs CSP compatibility, production
  HSTS/docs disabling, JWT claims and legacy-token compatibility, password
  strength, registration rate limiting, and an end-to-end
  register → class → student → attendance → notification flow.

## Frontend

```powershell
cd frontend
npm install
npm run build
```

The production build must pass before deployment. Browser-level accessibility
and end-to-end automation (keyboard navigation, dialog focus, English/Urdu RTL)
is still outstanding and should be added with Playwright or an equivalent
browser runner.
