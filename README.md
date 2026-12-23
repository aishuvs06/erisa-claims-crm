# Claims CRM

[![CI](https://github.com/aishuvs06/erisa-claims-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/aishuvs06/erisa-claims-crm/actions/workflows/ci.yml)

A web app for analysts who appeal denied hospital claims: what to work on today, what happened on each claim, and how much money has come back. Built with React, FastAPI and SQLite for the [ERISA Recovery developer challenge](https://github.com/ERISA-Recovery/erisa-dev-challenge). All data in this repository is fictional.

## The problem

Hospitals send denied claims, payments and call notes as CSV files that don't always agree with each other. Claim numbers are written several ways, payments repeat, dates are missing, and a claim can be marked "Paid" with no money behind it. Meanwhile each unfiled appeal has a deadline. An analyst needs one trustworthy list of what to do next.

## Key features

- **Today's work list**, ordered by appeal deadline and then money still owed.
- **Claim page** with history, payments, activity logging, corrections and status changes.
- **CSV import** that cleans the data, reports what it did, and is safe to repeat.
- **Recovery dashboard** by month, hospital and payer.
- **AI claim summaries and dashboard narrative** from any OpenAI-compatible model.
- **Sign-in and audit trail.**

## Screenshots

### Sign in
![Sign-in page](screenshots/login.png)

### Today's work list
![Claims to work today, soonest deadline first](screenshots/today.png)

### Claim details
![A paid claim with its two payments and history](screenshots/claim-details.png)

### AI-generated summary
![AI summary of a claim](screenshots/ai-summary.png)

This one was written by `openai/gpt-oss-120b` hosted on Groq.

### Recovery dashboard
![Money recovered by month, hospital and payer](screenshots/financial-dashboard.png)

### CSV import
![Import report after sending the sample files a second time](screenshots/csv-import.png)

## Architecture

```mermaid
flowchart LR
    CSV[Hospital CSV files] -->|upload| API
    UI[React app] <-->|JSON API, session cookie| API[FastAPI]
    API --> IMP[Importer: parse, clean, match]
    API --> RULES[Business rules]
    IMP --> RULES
    IMP --> DB[(SQLite)]
    API --> DB
    API --> FILTER[Remove patient details]
    FILTER --> LLM[OpenAI-compatible model]
    LLM --> CHECK[Check amounts and paid claims]
    CHECK --> API
```

## Technology

| Layer | Tools |
|---|---|
| Frontend | React 19, TypeScript, Vite, React Router, TanStack Query, Recharts |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic |
| Database | SQLite |
| Security | Argon2 password hashes, server-side sessions |
| AI | Any server with the OpenAI Chat Completions API |
| Quality | pytest, Ruff, Oxlint, GitHub Actions |

## Data cleaning and business rules

| Problem | What the app does |
|---|---|
| One claim number written several ways | Trims, upper-cases and drops leading zeros |
| Same number at two hospitals | Treats them as two claims |
| Several versions of a claim | The newest `created_at` wins; all are kept |
| Repeated payment | Counted once |
| Payment with no matching claim | Held aside and not counted |
| Marked Paid with no money | Stays open |
| Missing or placeholder received date | Deadline is estimated and labelled as such |

- **Appeal deadline:** 180 days from the day the denial letter was received.
- **Paid:** only when payments cover the expected amount.
- **Money** is stored in whole cents.
- **Biggest assumption:** New means no appeal filed yet; Appealed and In Review mean filed.

The full list, with examples and reasons, is in [DECISIONS.md](DECISIONS.md).

## AI integration and privacy

The model is set with `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`, so it can run locally (for example with Ollama) or with a hosted provider. A local model keeps claim text on your machine. A hosted one receives the filtered text, so use it only where that is allowed.

- Patient references, birth dates, member IDs, phone numbers, emails and names after "patient" are removed first. The dashboard sends only totals.
- Notes that try to give the AI instructions are left out, and the analyst is told.
- The model has no tools, so it cannot change any record.
- Amounts that aren't in the record, or a false claim of payment, raise a warning.
- A summary is marked out of date when the record changes.

The filters are pattern-based and can miss unusual names or wording.

## Testing

Results on December 23, 2026:

| Check | Result |
|---|---|
| Backend tests (`pytest`): parsing, import, API, AI | 84 passed |
| Backend lint (`ruff check`) | Passed |
| Frontend lint and production build | Passed |

The AI tests use a stand-in model server, so they check the safeguards and not the quality of a real model's writing. There are no automated browser tests. The badge at the top shows the current CI status.

## Known limitations

- Not ready for real patient data: the database isn't encrypted or backed up, and there is no retention policy.
- No roles or single sign-on.
- Large imports run inside the request.
- AI summaries can be wrong or leave things out. The record on the page is what counts.
- The appeal-filed assumption needs checking with real analysts.
- No screen for the audit trail, and no error alerts or metrics.

## Installation

You need Python 3.11+ and Node 22+.

```
python start.py
```

(`python3` on macOS and Linux.) The first run installs everything, builds the frontend, creates an empty database, loads the sample files from `data/`, and **prints a username and password**. Then open http://localhost:8000.

To start over, stop the app, delete `claims.db`, and run it again.

### AI settings

The first run copies `.env.example` to `.env`. Edit these and restart:

```
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=llama3.1
LLM_API_KEY=not-needed-for-local
```

Any server that speaks the OpenAI Chat Completions API works. With Ollama: `ollama pull llama3.1`. Without a model server, everything except the two AI buttons still works.

Other settings (time zone, session length, upload limit, `COOKIE_SECURE=true` behind HTTPS) are in `backend/app/config.py`.

## Project layout

| Path | What is there |
|---|---|
| `backend/app/rules.py` | Business rules: deadline, statuses, what counts as paid |
| `backend/app/importer/` | Reading, cleaning and loading hospital files |
| `backend/app/services/` | Work list and its order, dashboard totals, AI |
| `backend/app/routers/` | The API |
| `frontend/src/pages/` | One file per screen |
| `DECISIONS.md` | Problems in the data, and why things work the way they do |

## Development

Run `python start.py` once, then activate the virtual environment in `backend/.venv`.

```
cd backend
pytest                                              # tests
ruff check .                                        # lint
uvicorn app.main:app --reload                       # API on port 8000
python -m app.cli create-user jordan "Jordan Lee"   # add a user, or reset a password
alembic revision --autogenerate -m "what changed"   # after editing models.py
```

```
cd frontend
npm run dev          # http://localhost:5173, passes /api to port 8000
npm run api-types    # after changing the API: regenerate src/schema.d.ts
```
