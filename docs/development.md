# Development

## Run without Docker

Use PostgreSQL 16 with [pgvector 0.8.1](https://github.com/pgvector/pgvector/tree/v0.8.1) installed, Python 3.11 or newer, and Node.js 22. From this repository, create the virtual environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
```

Connect to PostgreSQL as a database administrator and create a dedicated login and database. Set a password for the login with the psql prompt.

```sql
CREATE ROLE recallshift_app LOGIN;
\password recallshift_app
CREATE ROLE recallshift_worker LOGIN;
\password recallshift_worker
GRANT recallshift_app TO recallshift_worker;
CREATE DATABASE recallshift;
\connect recallshift
\i backend/001_daily_practice.sql
\i backend/002_source_grounding.sql
\i backend/003_connections_and_transfer.sql
\i backend/004_release_readiness.sql
```

On an existing database, apply only pending migrations in order. Create the worker login before applying migration 002.

Start the API with a connection URL for the restricted `recallshift_app` role. `COOKIE_SECURE=false` enables cookies for localhost HTTP. The API defaults to secure cookies for HTTPS.

```sh
export DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift'
COOKIE_SECURE=false .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8147 --no-access-log
```

For source imports, start the worker in a second terminal using its own database role.

```sh
WORKER_DATABASE_URL='postgresql://recallshift_worker:<password>@127.0.0.1:5432/recallshift' \
  .venv/bin/python -m backend.import_worker
```

In another terminal, install and start the frontend.

```sh
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open [the local app](http://127.0.0.1:3000). Choose **Create account**, save the recovery code from the confirmation screen, and set your budget and time zone. Add a note, approve a recall question, and start revision. **Pause and save** syncs your answer to the server. The studio keeps an unsynced draft on this device while you type. Results and review history show your recorded answer, self-rating, and scheduled due date.

Run `npm run wireframe` in the frontend directory to rebuild the [standalone wireframe](../design/technical_knowledge_wireframes.html).

## Configure local embeddings and Grok

Keyword search and manual approval work with only PostgreSQL and the import worker. To enable semantic indexing, install the additional runtime and cache the model before launching the service.

```sh
.venv/bin/python -m pip install -r backend/requirements-embeddings.txt
.venv/bin/python -c 'from huggingface_hub import snapshot_download; from backend.embeddings import MODEL, REVISION; snapshot_download(MODEL, revision=REVISION)'
HF_HUB_OFFLINE=1 .venv/bin/python -m uvicorn backend.embeddings:app --host 127.0.0.1 --port 8148 --no-access-log
```

Start the API and import worker with `QWEN_EMBEDDINGS_URL=http://127.0.0.1:8148`. The loopback service loads the pinned snapshot offline. Enable it before importing material that should have vectors. Notes and imports captured in keyword-only mode are searchable by text.

For Grok suggestions, set `XAI_API_KEY` and `GROK_MODEL` to a model available to the worker's xAI account. Learners enable suggestions in **Settings** and opt in on individual imports. The worker sends up to eight passages per import and allows up to 20 provider calls per learner per UTC day. Revoking permission invalidates pending requests and discards uncommitted suggestions. Already transmitted requests can finish at the provider.

## Verify

Create a separate PostgreSQL database and apply all migrations as administrator. Use the restricted API and worker logins in their respective test connection URLs.

```sh
.venv/bin/python -m pip install -r backend/requirements-test.txt
TEST_DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift_test' \
TEST_WORKER_DATABASE_URL='postgresql://recallshift_worker:<password>@127.0.0.1:5432/recallshift_test' \
  .venv/bin/python -m pytest backend/tests
```

The tests cover practice and replay, import recovery and source grounding, connection dismissal and tenant isolation, and a budget-matched FSRS and graph queue with a fresh application scenario. The generation tests use a synthetic provider response to exercise evidence validation and recovery.

With the app running against the test database, run the browser journey from the repository root. It creates a fresh test account, exercises reload and pause, drops the first rating response after it commits, and checks the replay on desktop and narrow layouts with reduced motion.

```sh
.venv/bin/python -m pip install playwright==1.57.0
.venv/bin/python backend/tests/browser_journey.py
```

The browser check uses an installed Google Chrome. Set `RECALLSHIFT_TEST_URL` if the app listens on a port other than 3000.

## How imports work

PostgreSQL stores the original material and commits it alongside an owner-scoped import job. A separate worker claims jobs with expiring leases and checkpoints extraction, indexing, and suggestion generation so retries can resume. The source screen replays progress events after reconnecting and can fall back to polling. PDF imports support up to 5 MiB and 60 pages.

Search combines PostgreSQL full-text results with optional pgvector matches using reciprocal rank fusion. Grok suggestions are checked against quoted source passages. Learners can edit, approve, or reject each suggestion. Approval creates one FSRS practice item with the source version and passage location.
