# Unified School — Upgrade Package

This package extends the original MVP with the approved architecture specification and an additive SQLAlchemy model foundation.

## Start the original MVP
1. Copy `.env.example` to `.env` and set strong local secrets.
2. Run `docker compose up --build`.
3. Frontend: `http://localhost:5173`.
4. API docs: `http://localhost:8000/docs`.

## Give the coding agent the task
Open the repository root in your coding agent and provide the contents of `docs/CODING_AGENT_MASTER_PROMPT.md` (also included separately as `Unified_School_Coding_Agent_Prompt.md`). Tell the agent to work in this repository, audit first, then implement all stages and acceptance tests.

## New architecture files
- `docs/UPGRADE_BLUEPRINT.md` — locked decisions and target architecture.
- `docs/CODING_AGENT_MASTER_PROMPT.md` — complete implementation instructions.
- `docs/IMPLEMENTATION_STATUS.md` — honest scope and remaining work.
- `backend/app/modules/upgrade_models.py` — additive SQLAlchemy model foundation.

## Important
The new model foundation is not yet wired into application metadata or APIs. The coding agent must create Alembic migrations, integrate services/routes/UI, and run the security and acceptance tests before production use. Do not treat this archive as a production-ready school system.
