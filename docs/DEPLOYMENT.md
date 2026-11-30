# Vercel and Supabase deployment

The project deploys as one Vercel project: Vite serves the frontend, and a
FastAPI serverless function handles `/api/*`. PostgreSQL is hosted by Supabase.
The API connects to Postgres with a Supabase connection string. Supabase
publishable and secret API keys are not required by this application and must
not be added to the frontend.

## Production environment variables

Configure these names in Vercel Project Settings for Production (and Preview
if desired):

- `APP_ENV`
- `DATABASE_URL`
- `JWT_SECRET`
- `ACCESS_TOKEN_MINUTES`
- `CORS_ORIGINS`

Use `APP_ENV=production`, a unique random `JWT_SECRET` of at least 32
characters, and the deployed frontend origin for `CORS_ORIGINS`. Keep localhost
origins in local development configuration only. `VITE_API_URL` is intentionally
unset in production so the browser uses the same-origin API.

Do not commit `.env` or paste secret values into source files. Keep
`DATABASE_URL` and `JWT_SECRET` sensitive in Vercel, and never expose a Supabase
secret/service-role key to Vite.

## Public API hardening

The production FastAPI app disables `/api/docs`, `/api/redoc`, and
`/api/openapi.json`. The registration endpoint is limited to five requests per
client IP per hour, and login is limited to ten requests per client IP per
15-minute window. Counters are stored in the shared PostgreSQL database so
limits apply across serverless instances. Apply Alembic migrations before
deploying code that uses this limiter.

## Runtime database pooler

Use the Supabase **Transaction pooler** for the Vercel runtime to avoid
exhausting database connections in serverless functions. In the Supabase
dashboard, open **Connect** and copy the transaction-pooler host and username
shown for the project; do not guess the region or hostname. The runtime
`DATABASE_URL` uses port `6543` and the pooler-provided username, in this form:

```text
postgresql+psycopg://<pooler-username>:<URL-encoded-db-password>@<pooler-host>:6543/postgres?sslmode=require
```

The production SQLAlchemy engine uses `NullPool` and disables psycopg prepared
statements for pooler compatibility. Keep the Supabase database password in
Vercel's sensitive `DATABASE_URL` value only.

## Schema migrations

Apply Alembic migrations against the Supabase **direct** database connection,
not the transaction pooler. Use the direct host and port `5432` from the
Supabase dashboard; do not put this migration URL in Vercel's runtime
`DATABASE_URL`. Production startup does not call `create_all()`.

```powershell
cd backend
$env:DATABASE_URL = "<direct Supabase SQLAlchemy URL>"
alembic upgrade head
```

## Deployment and automatic CI/CD

The repository includes `.github/workflows/ci.yml`. GitHub Actions runs backend
pytest and the frontend production build for pushes and pull requests targeting
`main`.

To connect GitHub and Vercel:

1. Confirm the GitHub repository and its `main` branch contain the intended
   source. Do not commit `.env`, `.env.local`, `.vercel`, or credentials.
2. In Vercel, open the project settings, choose **Git**, and connect the
   intended GitHub repository. Set `main` as the Production Branch.
3. Configure the production environment variable names listed above in Vercel.
   Keep `DATABASE_URL` and `JWT_SECRET` marked sensitive.
4. After the repository owner approves the initial push/connection, pushes to
   `main` create production deployments; pull requests run CI and can create
   preview deployments.

No repository push or GitHub/Vercel connection is performed by this document.

## Deployment smoke testing

Use `vercel curl` from the linked Vercel CLI account to reach a deployment,
including when Deployment Protection is enabled:

```powershell
vercel curl https://<production-domain>/api/v1/health
vercel curl https://<production-domain>/api/docs
vercel curl https://<production-domain>/api/v1/auth/me -- --header "Authorization: Bearer <JWT>"
```

For JSON POST requests, provide a temporary request-body file rather than
embedding JSON in a PowerShell command line:

```powershell
vercel curl https://<production-domain>/api/v1/auth/register -- `
  --request POST `
  --header "Content-Type: application/json" `
  --data-binary "@register-request.json"
```

Use test identities and non-production data for smoke tests. Do not print or
commit access tokens, passwords, database URLs, or other environment values.

The school administrator endpoint `POST /api/v1/users` creates a teacher,
parent, student, accountant, or receptionist in the administrator's active
school. It accepts `email`, `password`, `full_name`, and `role`; it never accepts
a tenant ID from the request body. Only a school administrator can create these
accounts.

## Build and deploy

Because Vercel bundles Python functions from `pyproject.toml` when it is
present, keep the runtime packages in `[project].dependencies` aligned with
the root `requirements.txt`.

```powershell
vercel link
vercel deploy --prod
```

Do not deploy to production until access to the intended Vercel account and
Supabase project has been confirmed.

Vercel Authentication is currently disabled for this project, so production
and preview deployment URLs are publicly accessible. Re-enable protection in
the Vercel project settings if access should be restricted.
