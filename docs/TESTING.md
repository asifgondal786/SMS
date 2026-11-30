# Testing

## Backend

```powershell
cd backend
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
pytest -q
```

The security test module verifies cross-tenant student access denial and database-enforced duplicate suggestion voting.

## Frontend

```powershell
cd frontend
npm install
npm run build
```

Frontend test tooling is not yet included. Role navigation, form accessibility and English/Urdu RTL browser tests remain to be added.
