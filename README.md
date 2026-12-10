# AKIF HR

Uzbek-first HR administration and Telegram employee self-service. White/green dashboard with restrained AKIF red branding. No AI functionality, model SDKs, or OpenAI integration.

## Run the local demo

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export APP_ENV=demo
python -m app.seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8042
```

Open http://127.0.0.1:8042. Demo accounts use `AkifDemo2026!`:

- `owner@demo.akif.local`
- `accountant@demo.akif.local`
- `hr@demo.akif.local`
- `manager@demo.akif.local`
- `employee@demo.akif.local`

Demo accounts and records are created only by the explicit seed command. Production rejects demo seeding, requires PostgreSQL and a private encryption key, and requires MFA for administrative login. Never reuse the demo database for real employee records.

## Implemented

- Database-backed dashboard: six summary cards, salary composition, six-month payroll chart, department expenses, actual payment records, approvals, attendance, KPI performance, upcoming shifts.
- Employee and department creation/editing; archiving and employment status; search/filtering; CSV export.
- Owner, director, HR, accountant, department manager, employee roles. Employee salary access is restricted to the authenticated employee. Managers see their own departments. Payroll operations are checked server-side.
- Session cookies, CSRF tokens, scrypt password hashes, persistent login-attempt limits, TOTP verification, encrypted contact/profile fields and document bodies, audit trail, immediate employee access revocation.
- Check-in/out with duplicate prevention and overnight checkout, shift creation with overlap detection.
- Fixed, hourly, daily, shift, commission and hybrid calculation. Money uses integer tiyin and deterministic rounding. Versioned configurable tax basis points; no assumed Uzbekistan tax rate. Evidence note required for calculation.
- Draft → review → approval → recorded partial payments → lock. Overpayments and duplicate references are rejected. Reopening requires owner authorization and an audit reason. This app records confirmed external payments; it does not transfer money.
- HR request approval workflow, tasks, KPI targets/results, quality records and approvals, recruitment stage workflow, encrypted document upload/download, announcements.
- Uzbek/Russian interface and responsive Mini App at `/mini`.
- Telegram webhook, 16 Uzbek/Russian private-chat commands, one-time account linking, signed and time-limited Mini App authentication. Administrator accounts use the web login with MFA.
- Scheduled daily report records and shift/task/document reminders; persistent notification outbox and bounded retries. Notification delivery is disabled by default.
- Encrypted backup and empty-database recovery commands; automated tests; Dockerfile; validated Render Blueprint.

## Architecture

FastAPI serves both the JSON API and a buildless HTML/CSS/JavaScript frontend from one origin. SQLAlchemy supports SQLite for local demonstrations and PostgreSQL for deployment. This avoids a second frontend service for the initial version. The API boundary allows a future TypeScript/Next.js frontend without replacing business rules. The Telegram webhook shares the web service and uses Telegram's HTTP API directly; optional polling is available for development. No AI or Redis dependency is included.

## Validation

```sh
python -m pytest -q
node --check app/static/app.js
```

Sixteen tests cover bot commands, webhook authentication, update deduplication, linked-user attendance, money rounding, compensation calculations, authentication, CSRF, salary/department isolation, request approvals, payroll partial payments/locking, duplicate attendance, overnight checkout, shift conflicts, Telegram signatures and single-use links, employee revocation, private documents, encrypted backup/recovery, scheduler deduplication, and persistent employee registration. Tests default to a temporary SQLite database; `TEST_DATABASE_URL` selects a disposable PostgreSQL database.

## Deployment

See [Vercel setup](docs/vercel.md) for the current deployment target and [Render setup](docs/render.md) for the alternative. Vercel project and database are provisioned; application deployment is pending secret configuration. The Blueprint contains a web service and PostgreSQL database. Telegram commands share the web service; scheduled jobs require separate provisioning. Importing it provisions billable resources; review plans in Render before importing. It does not contain production secrets or employee data.

## Remaining production work

This is a functional initial implementation, not a certification that the full enterprise scope is production-ready. See [delivery status](docs/status.md) for what is implemented, what is simplified, and what requires clinic configuration or further development. Do not activate live payroll until authorized payroll policies and acceptance tests have been completed.
