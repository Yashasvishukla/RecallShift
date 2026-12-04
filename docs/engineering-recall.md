# Engineering readings and the 95% recall target

## What changed

The previous worker already checkpointed imports, stored pgvector embeddings and enforced owner isolation. The default stack ran keyword search, notes bypassed embedding, and completed keyword-only sources lacked a route back to semantic indexing. Graph discovery operated on approved answers and retained at most three new pairs per item. A WebSocket paragraph could disappear from the graph if the approved question covered a different paragraph. WebSocket and Service Bus were also absent from the technology vocabulary. Review targeted 90% and recorded one self-rating for the entire answer.

## Capture and retrieval

| Decision | Implementation and reason |
| --- | --- |
| One durable source store | PostgreSQL 16 owns source text, PDF page offsets, vectors, evidence links, jobs and review receipts. Foreign keys and row-level security apply to the same source identity throughout. A note is searchable immediately. An imported document commits each parse or embedding batch under a worker lease. A crash rolls back the current transaction. |
| Local encoder | Qwen3-Embedding-0.6B fits a single local inference service and supports instruction-conditioned retrieval. Tokenize the source title plus the passage, run the pinned transformer, pool the final non-padding token, and L2-normalize its 1,024 values. Queries receive the existing technical-library retrieval instruction. Including the title gives a short implementation paragraph its reading context. [Qwen model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) |
| Vector identity and recovery | Store one vector per paragraph-sized chunk of up to 1,800 characters. Check the returned batch size, model revision and input-format version, dimension, finite coordinates and unit norm. Search only the active version. A new worker can fill missing vectors from immutable chunks and skip already committed batches. Background reindexing bypasses question generation. Each source reports how many current vectors it has. |
| Ranking | Retrieve exact terms using PostgreSQL full-text search and related passages using pgvector cosine distance. Keep the best passage per source in each ranking. Fuse the two source ranks with reciprocal rank fusion. A model outage leaves keyword retrieval available. [pgvector 0.8.1](https://github.com/pgvector/pgvector/tree/v0.8.1#hybrid-search) |

For a query vector **q** and passage vector **p**, cosine distance is **1 − (q · p)/(‖q‖₂ ‖p‖₂)**. pgvector implements it with `<=>`. Identical directions have distance 0, orthogonal directions 1 and opposite directions 2. Lower ranks first. The fusion score is **Σ 1/(60 + rank)** across the lists that contain the source, with ranks starting at 1. This lets a distinctive identifier and a paraphrase both find the reading.

Up to 2,000 current chunks per learner, the database ranks every eligible vector exactly. Above that threshold the query asks for up to 400 nearest passages and PostgreSQL can use the HNSW cosine index with iterative scanning. Filtering by owner, type and version happens in the query. If fewer than 100 distinct sources survive, exact source ranking fills the list. The threshold and candidate windows are tuning defaults. Before raising traffic, compare top-10 overlap against exact search, relevant-source recall on labeled engineering queries, p95 latency, index size and worker throughput on the intended corpus. [pgvector filtering and iterative scans](https://github.com/pgvector/pgvector/tree/v0.8.1#iterative-index-scans)

## From a shared name to two different explanations

The graph stores **technology → quoted occurrence → chunk → source**. Each occurrence has an owner, canonical technology, source ID, passage ordinal and a zero-based, end-exclusive character span on the extracted page. Adding a fiftieth Kafka reading adds its evidence once. The technology view can retrieve all fifty readings without materializing every possible pair.

At capture for notes, or when parsing an import, the database recognizes named technologies, protocols, languages and design patterns. It normalizes spellings such as *web sockets* and *WebSockets*. It preserves the distinction between a generic service bus and the named Azure product. Within a chunk it separates sentences and explicit changes of subject, and keeps narrowly matched explanatory continuations. The graph shows the verbatim evidence, classifies explicit rationale and constraint clauses, and identifies a product only for supported constructions such as “Slack uses WebSockets”. Other passages keep their source title and wording. A missing field stays visible as missing. A mention or a negative statement can be valuable evidence in its own right.

These **synthetic readings** illustrate what the learner sees. They make no claim about either company's production architecture.

| Dimension | WhatsApp exercise | Slack exercise |
| --- | --- | --- |
| Mechanism in the reading | Push delivery receipts over WebSocket | Stream workspace events over WebSocket |
| Reason in the reading | Polling wakes the phone | The dashboard needs current events |
| Constraint in the reading | Clients must reconnect | No explicit constraint in this reading |

The normal capture form schedules quoted explanations by default. Bare technology names remain available in the graph. The learner can turn automatic practice off, write a manual question or opt into external suggestions. Existing API clients retain their previous approval behavior when they omit `schedule_contexts`. The graph is available even before any question is admitted. Quoted explanations get independent recall cards. Bounded, shared-technology practice pairs become eligible 24 hours after both endpoints first receive Good or Easy. The comparison asks for the role, rationale and operating constraints on each side. A miss repeats the ordering, and success switches the starting context. The one-day transfer delay and session mix are product choices.

The local extractor is deliberately literal. Its finite English alias and phrase lists can miss unlisted patterns, explanations split across chunk boundaries, implicit subjects and reasons expressed without familiar cues. Reading titles provide provenance and can name a different system from the one discussed in a paragraph. The source link and exact evidence are available for checking these cases. Human-authored comparisons remain available for nuanced mechanisms and reversal conditions.

## Scheduling and measuring the target

FSRS 6 tracks each card's difficulty, stability **S** and last review. For the pinned defaults, **d = −0.1542**, **F = 0.9^(1/d) − 1**, and model retrievability after **t** whole elapsed days is **R(t) = (1 + F·t/S)^d**. Stability is expressed in days to 90% predicted recall. For a long-term review the scheduler updates stability from elapsed time and the learner's rating, then solves **t = S/F · (0.95^(1/d) − 1)**, rounds to days and applies interval bounds. Initial learning and relearning use minute-scale steps. Each committed attempt records the scheduler configuration, before/after state and due date. Previously issued due dates roll onto the new target on the next rating. [Pinned FSRS implementation](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.0/fsrs/scheduler.py)

For a new card answered **Good** on every due date, the first six waits in this configuration are **10 minutes, 1 day, 3 days, 8 days, 19 days and 43 days**. A first **Again** returns in one minute. Reviews taken late, missed answers and different ratings change later intervals. Raising the target increases review demand. The plan exposes the backlog when the session budget cannot fit all due questions.

### Research behind the practice format

- Cepeda and colleagues varied both review spacing and the final retention delay. The best gap depended on the test horizon. This supports adapting intervals to a retention objective. [Cepeda et al., 2008](https://digitalcommons.usf.edu/psy_facpub/1766/)
- Roediger and Karpicke found better delayed retention after free recall of prose. The studio asks for an unaided answer before exposing its source and answer points. [Roediger & Karpicke, 2006](https://pubmed.ncbi.nlm.nih.gov/16507066/)
- Butler found benefits on new inference questions one week after repeated testing. RecallShift uses separate prompts that require the learner to explain two application contexts. [Butler, 2010](https://pubmed.ncbi.nlm.nih.gov/20804289/)

After reveal, the learner checks which quoted points appeared in the original answer. Missing a point requires Again in the studio. Hard indicates a complete answer retrieved with effort. The app records the point-level judgment and schedules another attempt from the rating. An embedding distance never grades an answer or estimates a learner's memory.

The revision plan reports a rolling **30-day** window for reviews taken at least **24 hours** after the previous attempt. It shows the number of complete self-rated recalls, the denominator, the mean pre-answer model prediction and the fraction of marked evidence points recalled. Initial exposures and immediate retries do not enter that sample. Older clients can still submit a whole-card rating. Only explicitly scored attempts contribute to point coverage.

**95% is a scheduling target.** Evidence that a learner meets the requested benchmark requires delayed observations, a representative set of questions and enough samples to interpret the rate. For a launch evaluation, label representative paragraphs from language, low-level design and system-design readings. Check extracted product/technology attribution, span accuracy and missing key points against those labels. For learning outcomes, track delayed point recall and whole-card recall alongside backlog and practice mode. A perfect score on generated cards cannot detect important facts the extractor missed.

## Verification in this workspace

The local Qwen service embedded six synthetic engineering readings through the normal API and worker. PostgreSQL held six current unit vectors of dimension 1,024. Six paraphrased queries ranked their intended reading first, including separate mobile-receipt and workspace-dashboard questions. This small fixture checks the pipeline and gives an initial relevance result.

A separate fixture contained 16,000 synthetic normalized vectors across 4,000 sources. PostgreSQL chose an exact scan under its normal cost settings. To test the approximate path directly, we favored the HNSW index in a test transaction and compared 12 queries to exact pgvector results. Average top-10 source overlap rose from 50% at the extension's default search breadth of 40 to 96.7% at 1,000. The large-library query now sets that breadth locally. This measures nearest-neighbor agreement on synthetic inputs. Semantic relevance and human retention require their own evaluations.

The database tests cover retries, isolation, incomplete embeddings, stale versions, source citations, two products in one chunk, missed answer points and an 80-question backlog. An upgrade check preserved existing card state and indexed legacy material. A Chrome journey exercised capture, comparison, review and a lost rating response at viewport widths of 320, 390 and 1,440 pixels.
