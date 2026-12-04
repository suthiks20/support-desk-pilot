# Support Desk Pilot

Support Desk Pilot is a local synthetic-data pilot for exercising employee intake and the support workflow across employee, triage, resolver, approver, analyst, and admin roles.

## Architecture

```mermaid
flowchart LR
  Browser[React + TypeScript + Tailwind] -->|JWT API| API[FastAPI]
  API --> ORM[SQLAlchemy]
  ORM --> DB[(SQLite / Postgres-ready)]
  Seed[Deterministic synthetic seed] --> ORM
   API --> Routing[Rules + confidence gate]
   Routing --> ML[TF-IDF + logistic regression]
```

## Run locally

Requirements: Python 3.11+ and Node.js 20+.

1. Copy `.env.example` to `.env`, then replace the example JWT secret and demo password with local values. `SUPPORT_DESK_AUTO_SEED=true` seeds an empty database during startup; leave it off if you prefer to seed manually.
2. In PowerShell, from the repository root:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r backend\requirements.txt
   $env:PYTHONPATH = "backend"
   uvicorn app.main:app --app-dir backend --reload
   ```

   On Linux/macOS, the equivalent backend setup is:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r backend/requirements.txt
   export PYTHONPATH=backend
   uvicorn app.main:app --app-dir backend --reload
   ```

3. In a second terminal, install and start the frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

   On Linux/macOS, use the same commands in a Bash shell.

4. Sign in with any seeded role below. All demo accounts use the `SUPPORT_DESK_DEMO_PASSWORD` configured above. Team resolvers are named `resolver_<team_name_with_underscores>`. Set `frontend/.env` from `frontend/.env.example` and configure `VITE_API_BASE` only when the API is on a different origin; it defaults to relative URLs.

Startup creates missing tables and applies the small SQLite migration for stuck-ticket overrides and employee-reopen history. Back up any local database before upgrading. PostgreSQL uses `create_all` for new tables; use a fresh database for the demo deployment.

| Role | Username |
|---|---|
| Employee | `demo_employee` |
| Triage agent | `demo_triage_agent` |
| Approver | `demo_approver` |
| General resolver | `demo_resolver` |
| Analyst | `demo_analyst` |
| Admin | `demo_admin` |
| Team resolver | `resolver_network_access`, `resolver_identity_and_access`, `resolver_endpoint_support`, `resolver_software_packaging`, `resolver_security_operations`, `resolver_hr_systems`, `resolver_finance_apps` |

Run checks from the repository root with `pytest`, and from `frontend` with `npm test` and `npm run build`.

## Deploy the demo

- **Render API:** `render.yaml` provisions the FastAPI service, generated JWT/demo-password secrets, startup seeding, and a SQLite demo database. SQLite on a hosted free instance is ephemeral; use a managed database for data that must persist.
- **Vercel frontend:** `vercel.json` builds `frontend/` and rewrites `/auth`, `/tickets`, `/staff`, `/approvals`, `/analytics`, `/admin`, `/calculator`, `/intake`, and `/health` to `https://support-desk-api.onrender.com`. If the Render service hostname changes, update the rewrite destinations.
- **Persistent PostgreSQL:** set `SUPPORT_DESK_DATABASE_URL` to a Neon connection string in SQLAlchemy format, for example `postgresql+psycopg://user:password@host/dbname?sslmode=require`. Keep `SUPPORT_DESK_AUTO_SEED=true` for a new demo database; startup seeds only when it contains no users.
- **Direct cross-origin API:** if `VITE_API_BASE` points directly to the API instead of using Vercel rewrites, set `SUPPORT_DESK_CORS_ORIGINS` to the exact comma-separated frontend origins, such as `https://your-demo.vercel.app`. Do not use `*` for a deployed demo.

`GET /health` returns `status`, `data` (`synthetic`), and `seeded` (whether synthetic baseline tickets are present). Startup trains the classifier from database examples when available and uses generated synthetic examples only when there are no trainable database rows.

## Raise and track a ticket

Open `http://127.0.0.1:5173` and sign in with `demo_employee` and the configured demo password. The assigned experiment arm is stable for that employee ID. Treatment users see the three support questions plus an access/permission confirmation; control users see category-based intake only. Select `Other / unclear` or `VPN access`, enter a short title and description, and submit. Intake start/submission timestamps measure form time and abandonment after 30 minutes. Employees can link an owned ticket as a follow-up, rate closed tickets from 1-5, or reopen a closed ticket. The ticket appears in **Your tickets**, with a plain-language status and assigned team. Status refreshes every 15 seconds; use the refresh button to check immediately. Employee ticket data is visible only to its owner.

For API exploration, open `http://127.0.0.1:8000/docs`. `POST /auth/login` returns a bearer token; authorize with it to try `GET /tickets` or create a ticket with `POST /tickets`.

## Baseline seed

`python -m app.seed` refuses to overwrite a non-empty database. On a fresh database it creates 3,500 synthetic baseline tickets, records assignment/intake/approval history, and prints counts, means, and misroutes by arm/category. Targets: Other / unclear 1,900 tickets at 26h and 46% misroute; VPN access 1,600 at 20h and 32%; overall 23.26h and 39.6% misroute. Treatment and control have the same baseline outcomes by design; this seed is not pilot-effect evidence.

## Staff workflows

- `triage_agent`: review low-confidence/sensitive tickets, record first touch, and assign a resolving team.
- `resolver`: work the assigned team queue, re-route medium-confidence tickets, hand off wrong-team tickets with a reason, and close tickets with a resolution code. The team that closes is stored as `fixed_by_team` ground truth.
- `approver`: approve or reject pending privileged/ambiguous requests. Treatment requests open approval at ticket creation; control requests open only after a resolver accepts the ticket. Approval is only a human decision; the app has no access-provisioning operation.
- `analyst`: compare synthetic treatment/control counts, resolution time, misroute rate, routing/override shares, and the calibrated model hold-out shadow report.
- `admin`: view the analyst summary, hold-out report, and audit events; change confidence gates and toggle shadow mode for new treatment tickets. Shadow mode defaults on: model suggestions are recorded but sent to human triage; explicit rules still route normally.

Role-specific APIs live under `/staff`, `/approvals`, `/analytics`, and `/admin`. All protected routes require a JWT and enforce roles server-side. Control maps `VPN access` to `Network Access` and `Other / unclear` to `SUPPORT_DESK_LEGACY_OTHER_TEAM` (default `Endpoint Support`). Assignment history records each team transition; triage itself is not counted as a resolver team.

Analyst endpoints include `/analytics/summary` for per-arm percentiles, TTFCA, the five exclusive time buckets, approval/CSAT/reopen/repeat/intake measures, and triage/stuck counts; `/analytics/decision` for the seeded 2,000-resample employee-cluster intervals and SCALE/ITERATE/STOP rules; and `/analytics/shadow-report` for classifier hold-out precision by band. These outputs are synthetic diagnostics, not evidence of treatment impact. The public `/calculator` endpoint and the sign-in page's impact calculator use the slide-deck scenario assumptions; the desk-wide planning expansion is calibrated to 13.4h and is explicitly not a measured effect.

## Five-minute demo

1. Confirm `http://127.0.0.1:8000/health` reports `"seeded": true`. The seeded employee `employee_0001` is in control and `employee_0003` is in treatment; all seeded accounts use `SUPPORT_DESK_DEMO_PASSWORD`.
2. Sign in as `employee_0001`, submit a VPN access request, then repeat with `employee_0003`. The treatment intake asks the extra questions and immediately opens a human approval request; control uses the category-only intake.
3. Use `demo_triage_agent` to review `/staff/triage/queue` and route any low-confidence item. Use the assigned team's `resolver_<team_name_with_underscores>` account to start work. Control privileged requests reach approval after the resolver accepts them.
4. Sign in as `demo_approver` and decide the pending items. This records a human decision only; no access is granted. Close the tickets as the resolver, then return to the employee account to submit CSAT or reopen.
5. Sign in as `demo_analyst` to compare `/analytics/summary` and `/analytics/shadow-report`; use `demo_admin` for stuck thresholds and the audit log. Open the calculator for scenario estimates.

Run the end-to-end API smoke workflow against a running, freshly seeded server. It logs in as every role, creates and resolves one ticket per arm, and exercises approvals, feedback, reopen, analytics, admin, and calculator routes.

PowerShell:

```powershell
$env:SUPPORT_DESK_DEMO_PASSWORD = "your-local-demo-password"
python scripts\smoke.py --base-url http://127.0.0.1:8000
```

Bash:

```bash
export SUPPORT_DESK_DEMO_PASSWORD="your-local-demo-password"
python scripts/smoke.py --base-url http://127.0.0.1:8000
```

### Slide-to-screen and API map

| Pilot/deck concept | Screen or workflow | API |
|---|---|---|
| Employee intake and treatment/control comparison | Employee portal | `POST /intake/start`, `POST /tickets`, `GET /tickets` |
| Human triage, routing, and hand-offs | Triage and resolver queues | `GET /staff/triage/queue`, `POST /staff/triage/tickets/{id}/route`, `GET /staff/resolver/queue`, `POST /staff/resolver/tickets/{id}/handoff` |
| Human approval lane | Approvals queue | `GET /approvals`, `POST /approvals/{id}/decision` |
| Resolution time, first touch, misroutes, CSAT, reopen, repeat contact, and intake timing | Analyst summary and decision report | `GET /analytics/summary`, `GET /analytics/decision` |
| Synthetic classifier hold-out | Shadow report | `GET /analytics/shadow-report` |
| Stuck-ticket P75/P90 flags and overrides | Staff queues and admin settings | `GET /admin/stuck-thresholds`, `PUT /admin/stuck-thresholds` |
| Planning assumptions and sensitivity | Impact calculator | `GET /calculator` |
| Configuration and auditability | Admin settings | `GET /admin/thresholds`, `GET /admin/audit` |
| Deployment liveness and seed state | Health check | `GET /health` |

## Milestones

1. Schema and assignment/intake events: implemented.
2. Category-only control routing and resolver hand-offs: implemented.
3. Arm-specific human approvals: implemented.
4. Shared masked text, deterministic noisy examples, calibrated stratified hold-out, shadow report, and shadow-mode toggle: implemented.
5. 3,500-ticket baseline seed matching the deck with equal treatment/control outcomes, category misroutes, lognormal resolution tails, approval samples, CSAT, reopen and repeat-contact data: implemented.
6. Five-bucket/per-arm analytics, employee-cluster bootstrap intervals, and go/stop rules: implemented and tested; seeded baseline is not treatment-effect evidence.
7. P75/P90 stuck-ticket flags, one-time escalation audit, and admin overrides: implemented.
8. Intake timing, CSAT, reopen, and repeat-contact UI: implemented; abandonment uses the 30-minute threshold.
9. Impact calculator: implemented with deck-calibrated scenario estimates, overlap sensitivity, and sliders.
10. Frontend page/API decomposition, configurable API base, role queues, decision panel, and calculator: implemented.
11. Startup seeding, CORS, SQLite compatibility migration, and Render/Vercel configuration: implemented.
12. Five-minute demo, PowerShell/bash smoke instructions, slide-to-screen/API map, and role/arm end-to-end smoke script: implemented.

## Limitations

All generated ticket text, users, and outcomes are synthetic. Every analyst/admin screen displays: **Synthetic data - no real accuracy or effect is claimed**. The calibrated classifier is evaluated on a stratified hold-out split of this synthetic generator; the resulting accuracy is a property of that generated language, not real-world accuracy. Tickets do not notify a company support desk or connect to its identity systems. Approving a request does not grant access; any later provisioning would require a separate authorized human/team process. The impact calculator is a deck-calibrated planning model, not an observed outcome. Hosted SQLite is ephemeral; choose managed PostgreSQL for persistence. Open tickets are flagged against the closed synthetic baseline's P75/P90 duration thresholds; admins can override either threshold. Use synthetic examples only and never enter live employee data.