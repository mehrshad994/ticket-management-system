
# NovaStore - Ticket Management System

A RESTful customer support ticket management system built with Python, FastAPI, and SQLite.

## Features

- User authentication with JWT
- Secure password hashing using Argon2id
- Role-Based Access Control (Admin, Agent, Customer)
- Ownership-based authorization
- Ticket creation and management
- Ticket status and priority management
- Pagination, filtering, and sorting
- Answer-state tabs (New / In progress / Answered / Closed)
  with live per-bucket counts scoped to the current user
- In-ticket conversation thread: customers answer inside
  the same ticket (no new ticket needed) and an answered
  ticket moves back to New until the team replies
- Newest-first ticket list ordered by creation time
- SQLite persistence
- JSON to SQLite data migration
- Automated tests with pytest

## Tech Stack

- Python
- FastAPI
- SQLite
- SQL
- JWT
- Argon2id
- Pytest

## Project Structure

```text
api/             REST API and authentication endpoints
config/          Application configuration
data/            Sample data
models/          Domain models
repositories/    Repository interfaces
scripts/         Utility scripts
services/        Business logic
storage/         Data persistence
tests/           Automated tests
utils/           Validators, exceptions, and logging
```

## Installation

Clone the repository:

```bash
git clone <YOUR_REPOSITORY_URL>
cd ticket_management_system
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Environment Configuration

Copy the template and fill in your own values:

```powershell
copy .env.example .env
```

The real `.env` is gitignored - it is never committed or
uploaded. At minimum set the JWT secret key:

```powershell
$env:JWT_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`GEMINI_API_KEY` (or `OPENROUTER_API_KEY`) is only needed
for the AI features - triage, drafts and the assistant.
The API, the UI and the full test suite run without any
key.

## Run the Application

Create an administrator:

```bash
python -m scripts.create_admin
```

Start the API:

```bash
uvicorn api.main:app --reload
```

API documentation:

http://127.0.0.1:8000/docs

## Run Tests

```bash
pytest -q
```

## Demo accounts

`python -m scripts.seed_demo` creates the demo workspace used
by the walkthrough. The credentials it seeds (documented in
`DEMO.md` and defined in `scripts/seed_demo.py`) are
**demo-only placeholders for local use** - change them before
deploying the app anywhere real.

## Security

- Passwords are hashed using Argon2id.
- Authentication uses JWT.
- Access is controlled through role-based and ownership-based authorization.
- Database files and environment secrets are excluded from Git.

## AI Features

- Structured triage suggestions, a tool-calling assistant and RAG-based reply drafts, all behind human approval.
- Event-driven layer: new tickets are triaged **and get a grounded first-reply draft** in the background (`state: pending → ready`), and a follow-up watcher drafts replies for open tickets without recent activity. Everything is a suggestion/draft; delivery to the customer always goes through an explicit human click (`POST /tickets/{id}/replies`).
- LLM provider is swappable through `.env` (`GEMINI_API_KEY` / `OPENROUTER_API_KEY`, `LLM_MODEL`).
- Every AI call (manual and automatic) is logged to the `ai_runs` table and exposed to admins at `GET /ai/runs`; watcher drafts at `GET /ai/follow-ups`.
- Safety design, guardrails and evaluation discipline: [docs/AI_SAFETY.md](docs/AI_SAFETY.md).

## Project Status

Core backend and authentication implementation completed.

## License

Released under the [MIT License](LICENSE).
