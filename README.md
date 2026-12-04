# Support Desk Pilot

Support Desk Pilot is a synthetic-data prototype for evaluating employee support routing. It is built in milestones; only the foundation and authentication flow are implemented so far.

## Architecture

```mermaid
flowchart LR
  Browser[React + TypeScript + Tailwind] -->|JWT API| API[FastAPI]
  API --> ORM[SQLAlchemy]
  ORM --> DB[(SQLite / Postgres-ready)]
  Seed[Deterministic synthetic seed] --> ORM
  API -. future routing service .-> ML[TF-IDF + logistic regression]
```

## Run locally

Requirements: Python 3.11+ and Node.js 20+.

1. Copy `.env.example` to `.env`, then set `SUPPORT_DESK_JWT_SECRET` to a long random value and `SUPPORT_DESK_DEMO_PASSWORD` to a local demo password.
2. In PowerShell, from the repository root:

   ```powershell
   $env:SUPPORT_DESK_JWT_SECRET = "your-local-random-secret"
   $env:SUPPORT_DESK_DEMO_PASSWORD = "your-local-demo-password"
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r backend\requirements.txt
   $env:PYTHONPATH = "backend"
   python -m app.seed
   uvicorn app.main:app --app-dir backend --reload
   ```

3. In a second terminal, install and start the frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

4. Sign in with `demo_employee`, `demo_triage_agent`, `demo_approver`, `demo_resolver`, `demo_analyst`, or `demo_admin`, using the demo password configured above. Team resolvers are named `resolver_<team_name_with_underscores>`.

Run checks from the repository root with `pytest`, and from `frontend` with `npm test` and `npm run build`.

## Milestones

1. Project skeleton, JWT auth, database models, and synthetic seed: implemented.
2. Ticket creation, experiment assignment, routing rules and classifier: pending.
3. Human approval lane and privileged-action safety tests: pending.
4. Resolver and triage queues, stuck-ticket alarms: pending.
5. Analyst dashboard and shadow-mode report: pending.
6. Impact calculator, audit log workflow, Docker, deployment instructions: pending.

## Limitations

All generated ticket text, users, and outcomes are synthetic. No real accuracy or production impact is claimed; any model evaluation must be labeled **shadow-mode estimate on synthetic data**. This milestone is a prototype foundation, not a production-ready identity or access-management system.