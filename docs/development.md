# RecallShift development guide

## Docker options

- **Lightweight imports.** Run `QWEN_EMBEDDINGS_URL= docker compose up -d --build web worker` to use article digests, keyword search, and shared-technology connections without a local model.
- **Semantic indexing.** The default stack runs Qwen locally and caches roughly 1.2 GB of weights on first startup. The worker fills missing and outdated embeddings in the background. The previous `compose.semantic.yaml` command remains compatible.
- **Groq for revision.** Set `GROQ_API_KEY` in `.env`. Restart the API and enable **Format revision notes with Groq** in Settings.

Run `docker compose ps` to check service status or `docker compose logs -f worker` to follow imports. Compose runs pending database migrations before the API and worker start.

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
\i backend/004_automatic_revision.sql
\i backend/005_technology_contexts.sql
\i backend/006_revision_presentation.sql
\i backend/007_reading_workspace.sql
\i backend/008_calendar.sql
\i backend/009_graph_retrieval.sql
\i backend/010_formatter_provider.sql
```

On an existing database, apply pending migrations in order. Create the worker login before applying `002_source_grounding.sql`.

Start the API with a connection URL for the restricted `recallshift_app` role. `COOKIE_SECURE=false` enables cookies for localhost HTTP. The API defaults to secure cookies for HTTPS.

```sh
export DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift'
COOKIE_SECURE=false .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8147 --no-access-log
```

For source imports, start the worker in a second terminal using the worker role.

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

Open [the local app](http://127.0.0.1:3000). Create an account and set the review batch size and time zone. Paste a URL in **Add source**, read its digest, and explore connected sources. **Revision** presents the due sources as reading notes.

From the frontend directory, run `npm run check` for TypeScript checks.

## Digests, graph, and revision

- **Digest.** Ingestion stores ranked excerpts with the original source. The app opens a single reading brief with a takeaway, descriptive headings, and short paragraphs or bullets. An enabled provider can format the same brief on the digest and revision screens. Inline emphasis and code render as text elements.
- **Graph.** Qwen embeddings and PostgreSQL full-text search retrieve candidates. A connection uses wording found in both sources. Semantic comparison uses the same passages as the selected evidence, and single-word matches need shared context in both excerpts. The Graph page opens a side-by-side comparison and offers a map of the same links. Each excerpt comes from one continuous section of the source, with more context available on demand. Connections describe shared topics. The saved material may contain different claims about that topic.
- **Calendar.** A ready source receives the first available 15-minute slot in the two-hour window starting at the preferred local review time (6:00 p.m. by default). **Mark reviewed** schedules the next occurrence after 1, 3, 7, 14, then 30 days. Drag a slot in the calendar or open it to choose a date and time to the minute. Overdue reviews remain available in Revision. Time-zone offsets follow the saved IANA zone. Retries after a saved move or completion return the same result, and stale edits prompt a reload.
- **Phase two.** The planned midnight job will group sources by the user's just-ended local day, calculate the same source relationships, and save the results for the next scheduled review. Use a per-owner, local-date processing key for safe retries. Sources still parsing or indexing at midnight should be picked up by a catch-up run.

## Configure embeddings and revision formatting

Article digests, shared-technology connections, keyword search, and local revision notes work with PostgreSQL and the import worker. To enable semantic indexing, install the additional runtime and cache the model before launching the service.

```sh
.venv/bin/python -m pip install -r backend/requirements-embeddings.txt
.venv/bin/python -c 'from huggingface_hub import snapshot_download; from backend.embeddings import MODEL, REVISION; snapshot_download(MODEL, revision=REVISION)'
HF_HUB_OFFLINE=1 .venv/bin/python -m uvicorn backend.embeddings:app --host 127.0.0.1 --port 8148 --no-access-log
```

Start the API and import worker with `QWEN_EMBEDDINGS_URL=http://127.0.0.1:8148`. The service loads the pinned model offline. The worker indexes existing keyword-only sources and older embedding versions as background work. Sources remain searchable by text during indexing.

Set `GROQ_API_KEY` on the API server to enable Groq. `GROQ_MODEL` defaults to `openai/gpt-oss-120b` and can select a Groq model with strict structured output. The API also recognizes an existing Groq key stored in `XAI_API_KEY`. For xAI, set `XAI_API_KEY` and `GROK_MODEL` with a valid xAI credential. On Compose, run `docker compose up -d api` after changing formatter settings in `.env`. The connection check in **Settings** verifies credentials and model availability without sending saved text. [Groq structured outputs](https://console.groq.com/docs/structured-outputs)

Opening a digest or revision sends selected excerpts only after the learner opts in to the configured provider. Switching providers requires separate consent. The API validates evidence IDs and caches the brief. Local formatting remains available during an outage. The allowance is 20 calls per learner per UTC day, shared with legacy generation endpoints.

## How imports and search work

| Subtopic | Implementation and rationale |
| --- | --- |
| Durable imports | `POST /sources` returns a durable job for pasted text, public URLs, and text-based PDFs. PostgreSQL commits the job with the original material and owner-scoped receipt. A separate worker login claims jobs with expiring leases and resumes from the last committed stage. The importer caps PDFs at 5 MiB and 60 pages. |
| Stage progress | The same transaction updates the job and appends a progress event. The source screen refreshes while the import is active. The digest is available as soon as parsing commits. After cancellation or failure, retry starts at the last committed stage. |
| Qwen embeddings | Qwen3-Embedding-0.6B runs locally and stores normalized 1,024-dimensional vectors tagged with the model and query instruction version. Each embedded batch commits to PostgreSQL, so a retry can resume at the next unfinished passage. Keeping inference in a separate process isolates model memory from the API and FSRS. |
| Hybrid search | PostgreSQL full-text search retrieves identifiers and pgvector retrieves related passages. Reciprocal rank fusion favors sources found by both. Results link to their evidence and can be filtered by source type. Exact cosine retrieval covers smaller libraries. Above 2,000 current embedded chunks per learner, a bounded cosine query can use the HNSW index. A short source list falls back to exact ranking. |
| Legacy extraction and approval | LangGraph runs structured Grok extraction and verifies the quoted evidence. PostgreSQL checkpoints the provider result so a restart after that commit can continue verification without another request. The learner can edit, approve, or reject each candidate. Approval creates one FSRS item and retains the source version and location. |

This implementation keeps the queue and extraction checkpoint in the same PostgreSQL schema as source data. Private PDFs and bounded web snapshots are stored in PostgreSQL. The current importer captures a single immutable snapshot per fingerprint.

## Run tests

Create a separate PostgreSQL database and apply all migrations in order as an administrator. Use the restricted API and worker logins in their respective test connection URLs.

```sh
.venv/bin/python -m pip install -r backend/requirements-test.txt
TEST_DATABASE_URL='postgresql://recallshift_app:<password>@127.0.0.1:5432/recallshift_test' \
TEST_WORKER_DATABASE_URL='postgresql://recallshift_worker:<password>@127.0.0.1:5432/recallshift_test' \
  .venv/bin/python -m pytest backend/tests
```

The tests cover review scheduling, connections and transfer, import recovery, search, evidence validation, and learner isolation. The generation tests use a synthetic provider response to exercise evidence validation and recovery.

With the app running against the test database, run the browser journey from the repository root. It imports a public article using only its URL, reads the formatted brief, follows a graph connection, drags a calendar slot, changes the time in the mobile form, and retries a review after a simulated lost response. It checks desktop and narrow layouts with reduced motion.

```sh
.venv/bin/python -m pip install playwright==1.57.0
.venv/bin/python backend/tests/browser_journey.py
```

The browser check uses installed Google Chrome. Set `RECALLSHIFT_TEST_URL` for a different local port and `RECALLSHIFT_TEST_LIVE_FORMATTER=1` to exercise the configured provider with the public test article.
