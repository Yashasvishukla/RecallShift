# RecallShift development guide

## Docker options

- **Lightweight imports.** Run `QWEN_EMBEDDINGS_URL= docker compose up -d --build web worker hourly` to use article digests, keyword search, and shared-technology connections without a local model.
- **Semantic indexing.** The default stack runs Qwen locally and caches roughly 1.2 GB of weights on first startup. The worker fills missing and outdated embeddings in the background. The previous `compose.semantic.yaml` command remains compatible.
- **OpenRouter for generation.** Set `OPENROUTER_API_KEY` locally and follow the [configuration steps](#switch-generation-models).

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
\i backend/011_design_facts.sql
\i backend/012_comparison_evidence.sql
\i backend/013_openrouter.sql
\i backend/014_refresh_design_evidence.sql
\i backend/015_hourly_insights.sql
\i backend/016_comparison_coverage.sql
\i backend/017_contextual_roles.sql
```

On an existing database, apply pending migrations in order. Run migration 017 with the updated services. It clears only the derived facts and inbox contexts, then schedules a rebuild from stored passages. Source chunks, embeddings, schedules, notification IDs and read receipts remain in place. The import worker refreshes local highlights and facts. The hourly service refreshes older contexts silently. Unsupported alerts disappear from the inbox. Local comparisons exclude sources still being rebuilt. Create the worker login before applying migration 002.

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

For the comparison inbox, start the [hourly service](#hourly-comparison-inbox) with the same worker connection URL. In another terminal, install and start the frontend.

```sh
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open [the local app](http://127.0.0.1:3000). Create an account and set the review batch size and time zone. Paste a URL in **Add source**. **Active Recall** opens in **Revision** when parsing finishes. **Read notes** opens the digest. The bell opens your **Comparison inbox**.

From the frontend directory, run `npm run check` for TypeScript checks.

## Digests, graph, and revision

See the [worked example and evidence checks](revision-comparison.md).

- **Digest.** Ingestion stores ranked excerpts with the original source. Notes group the takeaway and bullets by heading. An enabled provider selects excerpt IDs and predefined headings. Additional limits and ordinary details remain available in expandable lists. Each point links to its saved passage.
- **Automatic comparison.** GET /reading/comparison/pair returns one supported difference and up to two more for the same two readings and technology. The optional source query parameter fixes the first reading by UUID. No match returns a null pair. The query uses the local index immediately after parsing, independently of the hourly job, embeddings or model consent.
- **Compare designs.** The **Choose readings manually** button opens the optional picker. It preselects readings added or reviewed today in the learner's time zone. `POST /reading/comparison/summary` takes two to fifteen distinct source IDs and groups indexed choices locally. It requires no formatter and spends no generation allowance. For two to six sources, an additional button can send the text to the enabled formatter for the existing question-by-question review at `POST /reading/comparison`. Only this optional step consumes one entry from the daily formatting allowance. A failed review leaves the local findings visible.
- **Graph.** Parsing saves component uses, operational choices, and their page offsets in `design_facts` alongside the passages. An idle worker backfills existing readings from their saved text. The comparison joins facts by subject and question, requires an unambiguous value in each reading and at least one concrete difference, then ranks the qualifying readings. Equivalent durations compare equal. Each point opens its source quotation. Local rules recognize explicit English usage statements and scoped configuration fields. Implicit uses and ambiguous statements can be missed. The separate `/sources/{id}/graph/topics` endpoint supports lexical and vector topic discovery.
- **Calendar.** A ready source receives the first available 15-minute slot in the two-hour window starting at the preferred local review time (6:00 p.m. by default). **Mark reviewed** schedules the next occurrence after 1, 3, 7, 14, then 30 days. Drag a slot in the calendar or open it to choose a date and time to the minute. Overdue reviews remain available in Revision. Time-zone offsets follow the saved IANA zone. Retries after a saved move or completion return the same result, and stale edits prompt a reload.

## Hourly comparison inbox

Compose starts `hourly` alongside the API and import worker. After an upgrade, run `docker compose up -d --build api worker hourly web`. For a direct installation, apply all migrations through 017 and export `WORKER_DATABASE_URL` for the restricted worker login. Start the following process in its own terminal.

```sh
.venv/bin/python -m backend.hourly
```

The service checks for overdue work on startup and at the start of each UTC hour. If your deployment already runs cron, use this entry in place of the continuous process, with the same environment and your checkout path.

```cron
0 * * * * cd /path/to/RecallShift && .venv/bin/python -m backend.hourly --once
```

- An import schedules analysis at the next hour when it first reaches **ready**. The source is assumed read when saved. A manual review, a duplicate import receipt and an embedding refresh do not schedule new comparisons. Existing ready readings are indexed silently on upgrade. Leave the import worker running to finish any older design evidence backfill.
- The service dispatches only due owners. A transaction takes a per-owner lock, sets the owner for row security, checks saved passages, inserts new contexts and marks the batch complete. A failed transaction stays pending. The continuous process retries failures within a minute. A successful empty run sends nothing. The job makes no external requests and needs no generation credentials.
- Each reading retains its topic membership. The worker combines the representative excerpt signature with all unambiguous indexed choices for that topic. Two identical signatures contribute to coverage separately and share one context excerpt. A change in a later setting can produce a new comparison even when the lead excerpt matches. Two distinct non-null signatures are required to open an alert. A reading with only conflicting choices has a null signature. It can affect the denominator without triggering an alert. Older open tabs cannot acknowledge a newer alert.
- `GET /reading/insights` pages through comparisons in groups of ten topics. `GET /reading/insights/unread` powers the bell on navigation, focus and once a minute while the tab is visible. `POST /reading/insights/{id}/read` acknowledges a single update. The learner can refresh the list without marking anything read.
- The matcher favors explicit English statements. It checks full saved passages independently of the digest and omits detected retractions, conflicting choices and incomplete evidence. A concept can be missed when it is implicit, unrecognized or described across several paragraphs. Similar wording can still refer to different things. An alert shows attributed excerpts and explicit purpose or consequence cues. It does not establish a verified technical recommendation or even that two decisions conflict.

See [research and evaluation criteria](active-recall.md) for the product rationale.

## Configure embeddings and revision formatting

Article digests, shared-technology connections, keyword search, and local revision notes work with PostgreSQL and the import worker. To enable semantic indexing, install the additional runtime and cache the model before launching the service.

```sh
.venv/bin/python -m pip install -r backend/requirements-embeddings.txt
.venv/bin/python -c 'from huggingface_hub import snapshot_download; from backend.embeddings import MODEL, REVISION; snapshot_download(MODEL, revision=REVISION)'
HF_HUB_OFFLINE=1 .venv/bin/python -m uvicorn backend.embeddings:app --host 127.0.0.1 --port 8148 --no-access-log
```

Start the API and import worker with `QWEN_EMBEDDINGS_URL=http://127.0.0.1:8148`. The service loads the pinned model offline. The worker indexes existing keyword-only sources and older embedding versions as background work. Sources remain searchable by text during indexing.

### Switch generation models

The API and import worker use the same generation client in `backend/llm.py`. Choose one provider for both processes. Docker Compose reads the local `.env`. For direct Python startup export the same variables in both server shells. Keep credentials out of the browser and version control.

| `LLM_PROVIDER` | Credential | Model setting | Default |
| --- | --- | --- | --- |
| `openrouter` | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` | `meta/muse-ember-1.1:free` |
| `groq` | `GROQ_API_KEY` | `GROQ_MODEL` | `openai/gpt-oss-120b` |
| `xai` | `XAI_API_KEY` | `GROK_MODEL` | Set the desired xAI model explicitly |

1. Set `LLM_PROVIDER=openrouter` and add an [OpenRouter API key](https://openrouter.ai/settings/keys). Use the model ID from the [model page](https://openrouter.ai/meta/muse-ember-1.1:free). Omit the page URL and endpoint query string. OpenRouter may route between eligible hosting providers for the selected model.
2. For the initial update, run `docker compose up -d --build api worker hourly web`. Migration 013 adds the provider choice and suggestion provenance without transferring prior consent.
3. Use **Settings → Check OpenRouter connection** to check the key and public model listing. This sends no saved reading and does not test inference. Enable **Format revision notes with OpenRouter** and save to opt in. When opening a brief, excerpts are sent to the configured service. Comparing readings sends their saved passages. Optional examples and practice suggestions also send text when requested.
4. To change models, set `OPENROUTER_MODEL` to a different named `:free` ID with [JSON Schema support](https://openrouter.ai/docs/guides/features/structured-outputs). Run `docker compose up -d api worker` to recreate both containers with the new environment. A plain restart does not reload Compose variables. Recheck the connection and evaluate a known comparison. The server ignores briefs cached for a different provider or requested model. Consent applies to the provider, so changing only the model keeps existing consent.

OpenRouter requests set `provider.require_parameters` and [price ceilings](https://openrouter.ai/docs/guides/routing/provider-selection) of zero for prompt, completion and request charges. Paid IDs and the random model router are excluded. Missing keys, unavailable models, rate limits and malformed responses never trigger a switch to another generation service. Local briefs stay available. A failed comparison returns an error without displaying partially reviewed rows.

The app allows 20 generation operations per learner per UTC day. A comparison can make multiple upstream requests, one per extraction batch plus alignment and evidence review when warranted. [OpenRouter limits](https://openrouter.ai/docs/api/reference/limits) apply separately. Local Qwen embeddings and the rule-based graph are independent of generation.

For Muse Ember 1.1 free, comparison requests use low reasoning effort. The completion allowance includes reasoning and the final JSON. Extraction gets 12,288 tokens, while alignment and evidence review each get 8,192. A truncated or malformed response can trigger a retry with 16,384 tokens.

For OpenRouter 429 errors, the API waits and retries the failed batch or stage if the indicated delay is at most ten seconds. When OpenRouter identifies a throttled upstream host without a reset time, the API waits three seconds. Longer or unidentified limits return a 429 to the learner, with a `Retry-After` header when known. All automatic retries share one extra request per comparison and recheck permission first. Evidence review is still required.

After a 429, retry the same selection in the same order. The API can reuse completed extraction batches and alignment for up to 15 minutes. It keeps one interrupted comparison per learner in process memory, up to 16 total. A restart, a different API process, changed consent, model, selection or evidence can require fresh extraction. Repeating the request during a known cooldown on the same process uses no additional formatting allowance. A manual retry after the cooldown counts as a new comparison.

If a comparison fails, check the stage and failure category in the error message or run `docker compose logs --tail 100 api`. Comparison warnings contain the stage, provider, error category and retry decision. They omit credentials, saved text and model output.

For compatibility, when `LLM_PROVIDER` is omitted the server prefers OpenRouter if its key or model is set. Otherwise it detects legacy Groq or xAI credentials, including a Groq key in `XAI_API_KEY`. New installations should choose a provider explicitly. Tests use synthetic inputs and simulated provider responses.

## How imports and search work

| Subtopic | Implementation and rationale |
| --- | --- |
| Durable imports | `POST /sources` returns a durable job for pasted text, public URLs, and text-based PDFs. PostgreSQL commits the job with the original material and owner-scoped receipt. A separate worker login claims jobs with expiring leases and resumes from the last committed stage. The importer caps PDFs at 5 MiB and 60 pages. |
| Stage progress | The same transaction updates the job and appends a progress event. The source screen refreshes while the import is active. The digest is available as soon as parsing commits. After cancellation or failure, retry starts at the last committed stage. |
| Qwen embeddings | Qwen3-Embedding-0.6B runs locally and stores normalized 1,024-dimensional vectors tagged with the model and query instruction version. Each embedded batch commits to PostgreSQL, so a retry can resume at the next unfinished passage. Keeping inference in a separate process isolates model memory from the API and FSRS. |
| Hybrid search | PostgreSQL full-text search retrieves identifiers and pgvector retrieves related passages. Reciprocal rank fusion favors sources found by both. Results link to their evidence and can be filtered by source type. Exact cosine retrieval covers smaller libraries. Above 2,000 current embedded chunks per learner, a bounded cosine query can use the HNSW index. A short source list falls back to exact ranking. |
| Legacy extraction and approval | LangGraph runs structured extraction through the configured service and verifies the quoted evidence. PostgreSQL checkpoints the provider result so a restart after that commit can continue verification without another request. The learner can edit, approve, or reject each candidate. Approval creates one FSRS item and retains the source version and location. |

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

With the frontend running and `TEST_DATABASE_URL` pointing to a disposable, migrated test database, run `.venv/bin/python -m backend.tests.browser_comparison` to exercise comparison and revision links through Chrome. It routes API calls through the FastAPI test client with simulated provider responses.

With the same local frontend and both test database URLs set, run `.venv/bin/python -m backend.tests.browser_insights` for URL capture with a synthetic article, retry, hourly delivery, source links, responsive layouts and persistent read status. Stop other workers on this disposable database while this test advances the queue.

With the app running against the test database, run the browser journey from the repository root. It imports a public article using only its URL, reads the formatted brief, follows a graph connection, drags a calendar slot, changes the time in the mobile form, and retries a review after a simulated lost response. It checks desktop and narrow layouts with reduced motion.

```sh
.venv/bin/python -m pip install playwright==1.57.0
.venv/bin/python backend/tests/browser_journey.py
```

The browser check uses installed Google Chrome. Set `RECALLSHIFT_TEST_URL` for a different local port and `RECALLSHIFT_TEST_LIVE_FORMATTER=1` to exercise the configured provider with the public test article.
