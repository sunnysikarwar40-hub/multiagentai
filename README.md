# multiagentai
# MultiAgentAI Task Manager

A self-contained **full-stack single-owner, multi-company MVP**. The existing responsive HTML/CSS/JavaScript interface now talks to a Python/Flask JSON API backed by SQLite. Owner accounts have server-verified login, scrypt password hashes, signed HttpOnly session cookies, CSRF checks on writes, and owner-scoped database access.

> This is a solid local MVP, not a hardened public production service. Password-reset email, email verification, managed backups, HTTPS-only production cookies, and production WSGI hosting still need deployment setup. Do not expose the Flask development server directly to the public internet.

## Quick start in VS Code

1. Install **Python 3.10 or newer**.
2. Unzip/open the `multiagentai-task-manager` folder in VS Code.
3. Start the app:
   - Windows: double-click `run-server.bat`.
   - macOS/Linux: run `./run-server.sh` in a terminal.
   - VS Code: **Terminal → Run Task → Run MultiAgentAI Full-Stack App**.
4. The launcher creates a Python virtual environment and installs Flask from `requirements.txt` on the first run. Then open **http://localhost:4173**.
5. Create an owner account with a valid email and a strong password (at least 12 characters, with a mix of character types). The optional sample-workspace checkbox creates the example companies/tasks/notes.

The demo button creates a **separate temporary demo account** each time; the workspace is not shared with other demo users. It is enabled by default for local evaluation and can be disabled with `ENABLE_DEMO=0`.

## Features backed by the server

- Owner registration, login, sign-out, password hashing, session cookies, and CSRF-protected writes.
- SQLite persistence across server restarts. Data belongs to the authenticated owner; submitted records are checked against that owner and their companies.
- Companies: create/edit, switch workspace, archive/restore, and inspect retained records in the archive view.
- Tasks: create/edit, pin, move within the owner's companies, complete/reopen, filter, and timezone-aware due-date display.
- Notes: create/edit, categorize, pin, and convert to a linked task while keeping the original note.
- Dashboard, global task/note search, timezone settings, database-backed JSON export, sample-data reset, and responsive desktop/mobile UI.
- Server-side validation for IDs, text lengths, dates, times, categories, statuses, priorities, company membership, and note/task links.

## Stack

- **Frontend:** HTML5, CSS3, vanilla JavaScript (no build step or frontend package dependencies).
- **Backend:** Python 3 + Flask 3.1 JSON API.
- **Database:** SQLite via Python's built-in `sqlite3`; schema and ownership constraints are in `schema.sql`.
- **Authentication:** Werkzeug scrypt password hashing; Flask signed session cookie (`HttpOnly`, `SameSite=Lax`); CSRF token required for write requests.
- **Tests:** pytest integration tests in `tests/`.

The API intentionally keeps the first MVP small: `GET /api/bootstrap` loads an owner's workspace, while `PUT /api/workspace` validates and atomically saves its current snapshot. Authentication, health, demo reset, and export have separate endpoints. This snapshot approach is appropriate for the small single-owner MVP; before large datasets, simultaneous multi-tab editing, or collaboration, replace it with resource-level CRUD endpoints and revision/conflict handling.

## Data and configuration

- SQLite database: `instance/multiagentai.sqlite3` by default.
- Development signing key: created in `instance/dev-secret.key`; excluded from the ZIP/source control by `.gitignore`.
- Settings: use environment variables such as `SECRET_KEY`, `DATABASE_PATH`, `PORT`, `COOKIE_SECURE`, and `ENABLE_DEMO`. `.env.example` lists the variables; deployment platforms should inject secrets through their secret manager.
- Production: set a strong secret, run behind HTTPS, set `COOKIE_SECURE=1`, disable demo login, use a production WSGI server (the `wsgi.py` entry point is included), and provision backups/monitoring. `python app.py` runs Flask's development server for local testing only.

The password-reset screen explains that email delivery is not configured; it does not pretend to send a reset message. Add a verified email provider and a time-limited, single-use recovery token flow before production use.

## Run tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Project files

- `index.html` — complete frontend UI and browser-side interactions.
- `app.py` — Flask app, auth, validation, API, and SQLite persistence.
- `schema.sql` — tables, indexes, foreign keys, and checks.
- `tests/test_app.py` — auth, CSRF, persistence, input-validation, and owner-isolation tests.
- `wsgi.py` — WSGI app entry point for production-server integration.
- `run-server.bat`, `run-server.sh` — local setup and launch scripts.
- `ANALYSIS.md` — source-roadmap analysis and release traceability.

### Scope still deferred from the roadmap

Calendar UI, scheduled/email reminders, projects/subtasks, checklists, Kanban, file uploads/private storage, reports/PDF/Excel exports, third-party integrations, AI/voice, team invitations/roles, and collaboration are not implemented in this MVP. The JSON backup is a data backup, not the planned reporting/export feature.
