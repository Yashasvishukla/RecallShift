# RecallShift development guide

## Docker options

- **Notes and review only.** Run `QWEN_EMBEDDINGS_URL= docker compose up -d --build web` for a lightweight notes-only session. You can add the worker later with the default startup command.
- **Semantic search.** The default stack runs local Qwen inference and caches roughly 1.2 GB of weights on first startup. The API can accept sources during model warm-up. The worker automatically fills missing and outdated embeddings on completed sources. The previous `compose.semantic.yaml` command remains compatible.
- **Grok suggestions.** Set `XAI_API_KEY` and `GROK_MODEL` in `.env` and rerun the startup command. Enable suggestions in **Settings** and opt in on each import.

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

Open [the local app](http://127.0.0.1:3000). Choose **Create account**, save the recovery code from the confirmation screen, and set your budget and time zone. Add a note, approve a recall question, and start revision. **Pause and save** syncs your answer to the server. The studio keeps an unsynced draft on this device while you type. Results and review history show your recorded answer, self-rating, and scheduled due date.

From the frontend directory, run `npm run check` for TypeScript checks or `npm run wireframe` to rebuild the [standalone wireframe](../design/technical_knowledge_wireframes.html).

See the [engineering design and retention benchmark](engineering-recall.md) for the evidence model, formulas, research and evaluation criteria.

## Automatic revision and discovery

- **Spaced retrieval.** Answer from memory, reveal the source-backed reference, and rate the recall. FSRS uses that rating and the item’s prior state to compute its next due date. The target is 95% model-estimated retention. The revision plan reports 30-day delayed recall and self-marked answer points. Learning and relearning follow-ups come first, followed by reviewed concepts ranked by estimated recall probability, then new concepts. Separate candidate pools keep a large new backlog from hiding a due follow-up. The selected budget caps the number of questions using a one-minute estimate. [FSRS documentation](https://open-spaced-repetition.github.io/py-fsrs/) · [Spacing experiment](https://digitalcommons.usf.edu/psy_facpub/1766/) · [Retrieval practice experiment](https://doi.org/10.1111/j.1467-9280.2006.01693.x)
- **Automatic connections.** Every stored passage enters the technology graph during ingestion. The capture form defaults to scheduling locally extracted explanations, and learners can turn this off per source. Creating a practice question also checks its quoted evidence against other approved questions in the same library. A shared technology name creates a graph connection. Strong overlapping terminology produces a suggestion for the learner to verify. Technology matching uses a maintained alias list and supports different passages within one import. Checks run in PostgreSQL and work in the notes-only setup. Existing items are checked in bounded batches when the plan or graph is opened.
- **Cross-context practice.** An automatic connection becomes due 24 hours after both underlying concepts have first been rated Good or Easy. A shared-technology prompt asks how the technology is used in both contexts, reverses the order after successful recall, and repeats the same order after a miss or difficult recall. It has its own FSRS state. In a full mixed queue, graph practice can use up to one fifth of the slots and leaves room for overdue and short-interval recall. [Interleaving experiment](https://doi.org/10.1037/EDU0000367) · [Retrieval and transfer experiment](https://doi.org/10.1037/a0019902)

## Configure embeddings and Grok without Docker

Keyword search and manual approval work with only PostgreSQL and the import worker. To enable semantic indexing, install the additional runtime and cache the model before launching the service.

```sh
.venv/bin/python -m pip install -r backend/requirements-embeddings.txt
.venv/bin/python -c 'from huggingface_hub import snapshot_download; from backend.embeddings import MODEL, REVISION; snapshot_download(MODEL, revision=REVISION)'
HF_HUB_OFFLINE=1 .venv/bin/python -m uvicorn backend.embeddings:app --host 127.0.0.1 --port 8148 --no-access-log
```

Start the API and import worker with `QWEN_EMBEDDINGS_URL=http://127.0.0.1:8148`. The service loads the pinned model offline. The worker indexes existing keyword-only sources and older embedding versions as background work. Sources remain searchable by text during indexing.

For Grok suggestions, set `XAI_API_KEY` and `GROK_MODEL` to a model available to the worker's xAI account. Learners enable suggestions in **Settings** and opt in on individual imports. The worker sends up to eight passages per import and allows up to 20 provider calls per learner per UTC day. Revoking permission invalidates pending requests and discards uncommitted suggestions. Already transmitted requests can finish at the provider.

## How imports and search work

| Subtopic | Implementation and rationale |
| --- | --- |
| Durable imports | `POST /sources` returns a durable job for pasted text, public URLs, and text-based PDFs. PostgreSQL commits the job with the original material and owner-scoped receipt. A separate worker login claims jobs with expiring leases and resumes from the last committed stage. The importer caps PDFs at 5 MiB and 60 pages. |
| Stage progress | The same transaction updates the job and appends a progress event. The source screen replays events after reconnect and polls status as a fallback. After cancellation or failure, retry starts at the last committed stage. Learners can create a question from any passage already extracted. |
| Qwen embeddings | Qwen3-Embedding-0.6B runs locally and stores normalized 1,024-dimensional vectors tagged with the model and query instruction version. Each embedded batch commits to PostgreSQL, so a retry can resume at the next unfinished passage. Keeping inference in a separate process isolates model memory from the API and FSRS. |
| Hybrid search | PostgreSQL full-text search retrieves identifiers and pgvector retrieves related passages. Reciprocal rank fusion favors sources found by both. Results link to their evidence and can be filtered by source type. Exact cosine retrieval covers smaller libraries. Above 2,000 current embedded chunks per learner, a bounded cosine query can use the HNSW index. A short source list falls back to exact ranking. |
| Extraction and approval | LangGraph runs structured Grok extraction and verifies the quoted evidence. PostgreSQL checkpoints the provider result so a restart after that commit can continue verification without another request. The learner can edit, approve, or reject each candidate. Approval creates one FSRS item and retains the source version and location. |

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

With the app running against the test database, run the browser journey from the repository root. It creates a fresh test account, exercises reload and pause, drops the first rating response after it commits, and checks the replay on desktop and narrow layouts with reduced motion.

```sh
.venv/bin/python -m pip install playwright==1.57.0
.venv/bin/python backend/tests/browser_journey.py
```

The browser check uses installed Google Chrome. Set `RECALLSHIFT_TEST_URL` if the app listens on a port other than 3000.
