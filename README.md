# Claims CRM

A small CRM for analysts who appeal denied hospital claims. React frontend, FastAPI backend, SQLite.

## Run it

You need Python 3.11+ and Node 22+.

```
python start.py
```

(`python3` on macOS and Linux.) The first run installs everything, builds the frontend, creates an empty database, loads the sample files from `data/`, and **prints a username and password**. Then open http://localhost:8000.

To start over, stop the app, delete `claims.db`, and run it again.

## AI settings

The first run copies `.env.example` to `.env`. Edit these and restart:

```
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=llama3.1
LLM_API_KEY=not-needed-for-local
```

Any server that speaks the OpenAI Chat Completions API works. With Ollama: `ollama pull llama3.1`. Without a model server, everything except the two AI buttons still works.

Other settings (time zone, session length, upload limit, `COOKIE_SECURE=true` behind HTTPS) are in `backend/app/config.py`.

## Find your way around

| Path | What is there |
|---|---|
| `backend/app/rules.py` | Business rules: deadline, statuses, what counts as paid |
| `backend/app/importer/` | Reading, cleaning and loading hospital files |
| `backend/app/services/` | Work list and its order, dashboard totals, AI |
| `backend/app/routers/` | The API |
| `frontend/src/pages/` | One file per screen |
| `DECISIONS.md` | Problems in the data, and why things work the way they do |

## Work on it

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
