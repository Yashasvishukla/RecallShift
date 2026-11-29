# RecallShift

RecallShift takes a learner from private source material to an approved recall question and the next FSRS due date. Phase 2 adds background imports, passage search, and optional Grok suggestions with human review. A manually written note can still go straight to question approval. The practice budget estimates one minute per question.

Approve questions from two sources, then choose **Connections** to keep a relationship and practice it. Add a contrast to practice applying the comparison to new scenarios.

## Run locally with Docker

From the RecallShift directory, start Docker Desktop or a Docker Engine with Compose v2. Copy the example environment file on first setup and choose three local database passwords.

```sh
cp -n .env.example .env
```

Start the mode you want.

```sh
# Phase 1 · notes, approval, and FSRS practice
docker compose up -d --build web

# Phase 2 · add the import worker and keyword search
docker compose up -d --build

# Phase 2 with local Qwen embeddings
docker compose -f compose.yaml -f compose.semantic.yaml up -d --build
```

Open [RecallShift](http://localhost:3000). Set `RECALLSHIFT_PORT` in `.env` if that port is busy. The API and worker use separate restricted PostgreSQL logins. A one-shot service applies pending migrations before either starts. Both modes share the same PostgreSQL volume, so you can add the worker to an existing Phase 1 stack.

Qwen downloads its pinned model (about 1.2 GB) on first startup and reuses the named cache volume. Enable it before importing material you want to index semantically. To enable optional Grok suggestions, set `XAI_API_KEY` and `GROK_MODEL` in `.env` and rerun your startup command. Learners opt in under **Settings** and on each import.

Use `docker compose ps` to check status or `docker compose logs -f worker` to watch imports. Stop the stack with `docker compose down` and reuse the same `-f` arguments if Qwen was enabled. Named volumes preserve the database and model cache across shutdowns.

## Run locally without Docker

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
```

On an existing Phase 1 database, create the worker login and apply only `002_source_grounding.sql`.

Start the API with a connection URL for the restricted `recallshift_app` role. `COOKIE_SECURE=false` enables cookies for localhost HTTP. The API defaults to secure cookies for HTTPS.

```sh
export DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift'
COOKIE_SECURE=false .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8147 --no-access-log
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

## Configure local embeddings and Grok

Keyword search and manual approval work with only PostgreSQL and the import worker. To enable semantic indexing, install the additional runtime and cache the model before launching the service.

```sh
.venv/bin/python -m pip install -r backend/requirements-embeddings.txt
.venv/bin/python -c 'from huggingface_hub import snapshot_download; from backend.embeddings import MODEL, REVISION; snapshot_download(MODEL, revision=REVISION)'
HF_HUB_OFFLINE=1 .venv/bin/python -m uvicorn backend.embeddings:app --host 127.0.0.1 --port 8148 --no-access-log
```

Start the API and import worker with `QWEN_EMBEDDINGS_URL=http://127.0.0.1:8148`. The loopback service loads the pinned snapshot offline. Enable it before importing material that should have vectors. Phase 1 notes and imports captured in keyword-only mode are searchable by text.

For Grok suggestions, set `XAI_API_KEY` and `GROK_MODEL` to a model available to the worker's xAI account. Learners enable suggestions in **Settings** and opt in on individual imports. The worker sends up to eight passages per import and allows up to 20 provider calls per learner per UTC day. Revoking permission invalidates pending requests and discards uncommitted suggestions. Already transmitted requests can finish at the provider.

## Phase 2 decisions

| Subtopic | Implementation and rationale |
| --- | --- |
| Durable imports | `POST /sources` returns a durable job for pasted text, public URLs, and text-based PDFs. PostgreSQL commits the job with the original material and owner-scoped receipt. A separate worker login claims jobs with expiring leases and resumes from the last committed stage. The importer caps PDFs at 5 MiB and 60 pages. |
| Stage progress | The same transaction updates the job and appends a progress event. The source screen replays events after reconnect and polls status as a fallback. After cancellation or failure, retry starts at the last committed stage. Learners can create a question from any passage already extracted. |
| Qwen embeddings | Qwen3-Embedding-0.6B runs locally and stores normalized 1,024-dimensional vectors tagged with the model and query instruction version. Each embedded batch commits to PostgreSQL, so a retry can resume at the next unfinished passage. Keeping inference in a separate process isolates model memory from the API and FSRS. |
| Hybrid search | PostgreSQL full-text search retrieves identifiers and pgvector retrieves related passages. Reciprocal rank fusion favors sources found by both. Results link to their evidence and can be filtered by source type. Exact cosine search is the initial baseline for private libraries. |
| Extraction and approval | LangGraph runs structured Grok extraction and verifies the quoted evidence. PostgreSQL checkpoints the provider result so a restart after that commit can continue verification without another request. The learner can edit, approve, or reject each candidate. Approval creates one FSRS item and retains the source version and location. |

This implementation keeps the queue and extraction checkpoint in the same PostgreSQL schema as source data. Private PDFs and bounded web snapshots are stored in PostgreSQL. The current importer captures a single immutable snapshot per fingerprint.

## Verify practice and source grounding

Create a separate PostgreSQL database and apply both migrations as administrator. Use the restricted API and worker logins in their respective test connection URLs.

```sh
.venv/bin/python -m pip install -r backend/requirements-test.txt
TEST_DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift_test' \
TEST_WORKER_DATABASE_URL='postgresql://recallshift_worker:<password>@127.0.0.1:5432/recallshift_test' \
  .venv/bin/python -m pytest backend/tests
```

The tests cover both the Phase 1 practice contracts and Phase 2 import deduplication, worker recovery, event replay, PDF anchors, keyword fallback, extraction checkpoint reuse, consent revocation, and candidate approval. The generation tests use a synthetic provider response to exercise evidence validation and recovery.

With the app running against the test database, run the browser journey from the repository root. It creates a fresh test account, exercises reload and pause, drops the first rating response after it commits, and checks the replay on desktop and narrow layouts with reduced motion.

```sh
.venv/bin/python -m pip install playwright==1.57.0
.venv/bin/python backend/tests/browser_journey.py
```

The browser check uses installed Google Chrome. Set `RECALLSHIFT_TEST_URL` if the app listens on a port other than 3000.
