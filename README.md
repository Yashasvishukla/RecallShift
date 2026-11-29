# RecallShift

Phase one takes a learner from a private note to a completed recall session and the next FSRS due date. Each note has one manually authored question and a reference excerpt. Learners approve the question before it enters the queue. The practice budget limits each session using a one-minute estimate per question.

## Run locally

Use PostgreSQL 16 with the pgvector extension available, Python 3.11 or newer, and Node.js 22. From this repository, create the virtual environment.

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
```

Start the API with a connection URL for the restricted `recallshift_app` role. `COOKIE_SECURE=false` enables cookies for localhost HTTP. The API defaults to secure cookies for HTTPS.

```sh
export DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift'
COOKIE_SECURE=false .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8147
```

For source imports, start the worker in a second terminal using the worker role:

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

The original sample screens are available in [the standalone wireframe](design/technical_knowledge_wireframes.html). Rebuild this artifact and verify types with `npm run wireframe` and `npm run check` in the frontend directory.

## Verify the practice contracts

Create a separate PostgreSQL database and apply both migrations as administrator. Use the restricted application role in the test connection URL.

```sh
.venv/bin/python -m pip install -r backend/requirements-test.txt
TEST_DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift_test' \
  .venv/bin/python -m pytest backend/tests
```

The tests cover approval and rejection, cross-device draft recovery, exact first-review FSRS intervals, request replay, concurrent ratings, owner isolation, append-only history, and account recovery. This phase is verified against local PostgreSQL. Hosted deployment and load testing are later release work.

With the app running against the test database, run the browser journey from the repository root. It creates a fresh test account, exercises reload and pause, drops the first rating response after it commits, and checks the replay on desktop and narrow layouts with reduced motion.

```sh
.venv/bin/python -m pip install playwright==1.57.0
.venv/bin/python backend/tests/browser_journey.py
```

The browser check uses installed Google Chrome. Set `RECALLSHIFT_TEST_URL` if the app listens on a port other than 3000.
