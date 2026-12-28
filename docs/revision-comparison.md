# How RecallShift chooses revision and comparison content

For the hourly comparison inbox and the research behind Active Recall, see [Active Recall and the comparison inbox](active-recall.md). This guide covers the default one-to-one comparison, revision notes and optional manual review.

The goal is to show what a saved reading actually says, with enough context to check it. RecallShift favors leaving out a comparison when the evidence is weak. A quote can accurately reproduce a mistake in the original article. No step here establishes that the article is factually correct.

## Try a pair

Use **Add source → Paste text** to save [Subscription feed](examples/feed.txt) and [Order processing](examples/checkout.txt) as separate readings, in that order. These are fictional designs. The second digest opens directly. Choose **Compare designs** to change either reading. The highlighted pair is available after parsing, before the hourly inbox check. Use a fresh library to reproduce this example.

| Kafka in the saved designs | Order processing | Subscription feed |
| --- | --- | --- |
| Situation | Peak traffic | Live updates |
| Role | Buffer order events | Fan out updates |
| What the text explains | Inventory workers drain events slowly | Search and notification workers can consume independently |
| Topic layout | One per tenant | One shared topic |
| Partition key | `order_id` | `author_id` |

Open either passage to see exactly which words support the comparison. Expand a setting to inspect the two citations for that setting. **Test yourself** hides the pair's answers and keeps both reading titles. Neither source establishes that one architecture is superior or that a named company runs it in production.

See [pair view and evaluation](RecallShift_Graph_Audit.md) for the full two-reading projection. The featured digest and inbox still show the shorter comparison.

## How the default pair is chosen

- Compare only the signed-in learner's indexed readings. Opening a digest fixes side A. Without a focus, **Compare designs** searches across the library. Two pickers are visible immediately. Group selection loads on request.
- Require a common component and dimension with distinct, unambiguous values. Client delivery by two different transports remains a separate graph or manual comparison. Embedding similarity, title matches and inbox topic membership cannot establish a role.
- Recognize the action attached to the component. For example, “uses Redis to cache replay tokens” establishes caching. “Uses Redis to store replay tokens” does not establish replay. A stated reason, consequence or purpose stays with its own quote. No reason is supplied from another reading.
- Exclude pending reindexing, recognized proposals, alternatives, retractions and broken spans. An explicit withdrawal of a technology anywhere in the reading vetoes that component. Multiple explicit values for one dimension disqualify that dimension. This can omit a valid secondary use or a historical comparison.
- Choose one representative per distinct value. Favor the focused source, an explicit explanation, a situation and then recency with stable tie breaks. Across dimensions prioritize roles, then workloads, then settings. Show at most two extra differences for exactly those two readings and the same technology. A gap stays empty.

### Why this study sequence

A new import opens its outline immediately. In Revision, the learner can attempt a short retrieval question before opening the evidence. [Yang et al.](https://pubmed.ncbi.nlm.nih.gov/33683913/) found a benefit from classroom quizzing across varied settings. [Sanchez et al.](https://pubmed.ncbi.nlm.nih.gov/11414729/) found that headings helped readers remember topics and their organization. [Alfieri et al.](https://www.tandfonline.com/doi/abs/10.1080/00461520.2013.775712) found benefits from comparing cases across 57 experiments. These findings motivate the layout. The number of visible bullets, the selection weights and the benefit to RecallShift users require product-specific evaluation.

## What “14 of 15” means

**Compare designs → Group comparison** can summarize groups. The **Comparison inbox** uses the same calculation across the readings linked to each topic at the last hourly check. Its total can differ from the number of articles in the library. A passing reference to Kafka in a title or inventory does not put a reading in the Kafka inbox group.

In the [15-reading test](../backend/tests/test_comparison_summary.py), fourteen readings describe one configuration and the reading titled *Archive* describes another. The first level answers the design questions directly.

| Kafka detail | 14 of 15 readings | 1 of 15 · Archive |
| --- | --- | --- |
| Topic layout | One topic per tenant | One shared topic |
| Partition key | `tenant_id` | `order_id` |
| Partitions per topic | 12 | 48 |
| Consumer groups | One shared group | Separate groups |
| Worker batching | In batches | One record at a time |

All 15 describe buffering. That appears under **Shared choices**. If *Archive* gives no partition count, the summary shows 14 of 15 for 12 partitions and one missing detail. If it states both 12 and 48, the summary marks one reading as conflicting. The other dimensions can still be useful. The readings behind a count can differ from one point to the next. Open **Evidence** on a point to see the supporting titles, exact quotes and links to the saved pages or passages.

### From ingestion to counts

1. Saving a note or parsing an import writes the immutable chunks, technology mentions and design facts in one transaction. Each fact has a subject, dimension, normalized choice, source, passage ordinal and character span. The index scans complete passages, including material outside the digest. An explicit continuation such as “Each topic has 12 partitions.” needs a local Kafka antecedent, which stays in the citation.
2. Semantic search uses versioned vectors to suggest related passages. A keyword-only reading can contribute to comparisons immediately after its facts are indexed. Replacing a vector cannot add a vote. The [engineering guide](engineering-recall.md) covers version checks, recovery and retrieval.
3. The graph joins two readings on the same subject and dimension. The group summary uses one database query across the selected IDs or the current inbox page. It groups facts by reading, subject and dimension before counting choices. It inspects all indexed values for conflicts before selecting a short citation. This avoids enumerating the 105 possible pairs of 15 readings, rerunning inference or counting repeated sentences.
4. A point needs at least two distinct readings with unambiguous values. The summary shows differences first, then shared choices. Within each section it prioritizes more complete coverage. Within a point it lists the most frequently supported choice first, followed by alternatives. Counts measure saved readings. Copied wording can occur in several readings, so the count cannot establish independent corroboration, correctness or suitability for a new workload.

The local parser favors explicit English statements. It distinguishes partition counts per topic from cluster totals, reading records in batches from processing them in batches, and batch size from concurrency. It can miss paraphrases, configuration files, scope changes or corrections at a distance. A source with an unsupported expression remains a gap. The optional formatter can compare differently worded mechanisms for smaller selections.

## What the investigation found

| Reproduced problem | What the learner now sees | Remaining limitation |
| --- | --- | --- |
| A normal detail outside the 14 ranked excerpts could disappear. A period after a list number could split the marker from its text. | Additional limits and ordinary details remain accessible as cited bullets. New imports prefer list boundaries. | The count covers distinct recognized statements. Long sections, tables and fragments still need the original context. |
| A role word in an object could create a false edge. The shortest evidence could discard a stated reason. | The default pair checks the predicate and prioritizes supported explanations. | Rules can miss synonyms, multi-role systems and cross-paragraph corrections. Quoting an author cannot verify the author's claims. |
| The manual picker required a reader to choose among many sources and the inbox could be an hour away. | The digest selects one supported pair immediately. | Some readings have no qualifying pair. |
| Short rules such as “Do not retry.” could disappear beside longer prose. A third constraint could also disappear under the old two-bullet limit. | The brief gives rules priority. An expandable list links to additional detected constraints beyond the main selection. | Rules expressed without recognizable language can still be missed. |
| An excerpt could say “It must…” without identifying the subject. A claim could appear without “This was rejected.” | The brief keeps recognizable continuations and corrections together. It flags passages that need surrounding text. | A distant correction, table heading or unusual pronoun may still require reading the original. |
| The formatter could replace a detailed brief with a single sentence. | The server restores omitted local selections and their citations. | A poor choice of heading or takeaway can still make the brief harder to follow. |
| The reading screen exposed the answers immediately. | Revision presents a question first. **Show answer** reveals source wording. **Read notes** skips straight to the brief. | These self-checks are ungraded. Review completion cannot establish successful recall. |
| The graph treated an upload to a worker as a client update. It could also treat “Keys” as an independent technology. | Client delivery requires evidence of a receiving client. A continuation about keys cites the preceding component. | The rules favor explicit English statements. An omitted link can still be meaningful. |
| On phones, a comparison could scroll away from the question and source heading. | The mobile layout groups answers under the question and repeats the reading title above each answer. **Test yourself** hides answers until requested. | Six long readings can still require substantial scrolling. |

## Worked example

These are synthetic readings from the automated tests. They describe two proposed designs and a separate internal pipeline.

| Reading | Saved text |
| --- | --- |
| Chat tutorial | In this reference design, chat clients send and receive messages over a persistent WebSocket. The same connection carries traffic in both directions because participants exchange messages. |
| Subscription feed | This feed design pushes notifications over server-sent events. Subscribers only receive live updates, so a one-way stream is sufficient. |
| Ingestion pipeline | A Kafka log buffers ingestion jobs and lets internal workers replay them after a failure. |

### 1. Save the readings

The importer stores each reading under its owner. It divides extracted text into passages of up to 1,800 characters, favoring paragraph and sentence boundaries. A passage has an ordinal, page number and character offsets. For a web article, the saved text is the extracted snapshot. The live page can subsequently change. PDF extraction can also lose layout or reading order.

The local index records explicit component choices, such as a storage structure or key lifetime, with their supporting spans. A separate digest ranks revision excerpts. Both use the saved passages.

### 2. Choose revision content

The reading queue selects due sources by due date, creation time and ID, up to the learner's batch size. Reading reviews and practice-card ratings have separate schedules.

For a digest, the server collects distinct statements. It keeps common follow-on exceptions with the preceding claim, treats a single newline as a possible wrapped line and omits identified boundary fragments. It favors substantive text over generic introductions. It selects a lead using title overlap, definition or capability cues, length, amount of information and position among the first ten candidates. It then chooses up to thirteen more, rewarding coverage of sections and source regions, recurring themes, explanatory wording and new terms while penalizing repetition. It never cuts a sentence at the old 420-character limit. When no complete statement survives a split, the reading view shows the saved text in order.

Without an enabled formatter, the lead becomes the takeaway. Local rules group additional quotes under how it works, why it matters, conditions, examples and key details. With formatting enabled, the server also samples complete statements from up to 24 regions of the reading. The formatter can select excerpt numbers and predefined headings. The server resolves the numbers to saved text and retains the passage for each point. Invalid and repeated supporting IDs are skipped. A bad takeaway or invalid response leaves the local brief available. Old paraphrased briefs and truncated highlights are ignored.

The local ranker gives the first six supporting slots priority for recognizable constraints and rewards excerpts from different parts of the reading. Supporting points retain source order within local sections. The server separately scans the reading for all other distinct eligible statements outside the 14 selections. Extra limits and ordinary details appear in expandable groups of eight. Long or incomplete statements get links to the surrounding passages. The passage count measures how much of the source the brief draws from. It cannot measure how many important ideas were learned.

For the chat reading, one prompt asks why the connection carries traffic in both directions. The answer includes “because participants exchange messages.” The learner can compare their explanation with the original and decide whether to review again tomorrow. When several distinct prompts are available, the starting prompt rotates after each completed reading review.

### 3. Choose the comparison set

Open **Comparison inbox → Compare designs → Group comparison**. The picker starts with a focused reading, if supplied, and readings added or reviewed today in the learner's time zone, up to fifteen. The learner can change the selection. **Compare selected readings** runs locally. For two to six readings, **Compare with** the enabled provider starts the additional review described below. The server checks ownership, readability, the configured provider, consent, concurrency and daily allowance. One provider review reserves one allowance entry, even if it returns no rows.

### 4. Extract candidates from the underlying text

The server reads every saved passage of the selected sources. It does not build the comparison from the digest, a title match or the nearest search results. Batches target 44,000 characters, repeating the last passage where space allows. Up to three batches run at once. Each batch may return at most twelve decisions. Scanning all passages does not guarantee finding all decisions.

For chat, the candidate mechanism is the first sentence and the reason is the second. The feed has its own mechanism and reason. The pipeline describes a different job. Each candidate also carries a proposed, reported, documented or unspecified scope. A missing reason or trade-off stays empty.

### 5. Verify the evidence before pairing

For every field and context quote, the server checks that the passage belongs to that reading and batch, the text matches a complete eligible statement exactly and uniquely in that passage, and the supporting passage is at most one ordinal away from the mechanism. A bad optional field disqualifies the whole candidate. An explicit reference design cannot be labeled a reported deployment. Recognized rejected choices and suggestions are filtered.

Suppose a passage says “Redis stores all sessions only in test environments.” The shorter text “Redis stores all sessions” occurs in the source, but it drops the condition. The server rejects it. It also excludes statements implicated in conflicting indexed values for the same component and dimension, even if the extractor picked only one.

### 6. Align the same design question

The formatter suggests questions and decision IDs. The server checks the IDs, allows only one answer per source in a row and requires at least two different mechanisms after normalizing known aliases and TTL units. It filters duplicate or leading questions, ambiguous variants for the same role and obvious client transport versus internal queue mismatches. These checks are conservative. Two valid variants with the same role can be omitted.

For **How do clients receive live updates?**, chat and feed answer the question. The ingestion pipeline explains worker replay. Its text does not establish how clients receive updates.

### 7. Review the entire row

A separate request to the same configured model includes the quoted fields, their full saved passages, up to 500 characters from each adjacent passage and the other candidate mechanisms. The reviewer must support every populated source and affirm all four conditions.

- The question has no unsupported premise.
- The mechanisms solve the same functional problem at the same layer.
- The difference has practical significance.
- Scope, attribution and qualifications are unambiguous.

A missing or duplicate review for a row, a missing source, or any failed condition omits that row. Consent is rechecked between stages and before returning results. A provider failure returns an error without a partially reviewed table.

### 8. Show only supported answers

| How do clients receive live updates? | Chat tutorial | Subscription feed | Ingestion pipeline |
| --- | --- | --- | --- |
| Mechanism | In this reference design, chat clients send and receive messages over a persistent WebSocket. | This feed design pushes notifications over server-sent events. | No supported detail |
| Stated reason | The same connection carries traffic in both directions because participants exchange messages. | Subscribers only receive live updates, so a one-way stream is sufficient. | — |

The gap means this comparison found no supported answer for the pipeline. It says nothing about whether the pipeline actually has a client interface. The two reasons explain why these readings chose their respective mechanisms. They do not establish a general recommendation for every chat or feed.

**Source evidence** links to the saved passage, including for URL imports. Changing the selected sources clears the table. If no rows survive, the interface says that no supported contrast was found. The comparison is generated on demand and stays in the current view.

## Local graph and practice

**Find shared topics** looks for supporting text on both sides even when the sources make no contrasting decision. For example, a definition of snapshot isolation and a warning about write skew can share a subject. Their inclusion does not establish agreement, causation or a prerequisite. The topic view checks neighboring passages and omits ambiguous or incomplete quotations.

The comparison view distinguishes matching choices from differences. If two Redis readings specify a hash and a list, the structure differs. If those same readings specify one minute and sixty seconds, their stated lifetimes match. Neither fact implies which structure a new system should use.

**Explore connections** works without the formatter. It joins indexed facts by component and dimension. Both sides need one unambiguous canonical value, and at least one shared dimension must differ. For example, a Redis key expiring after 60 seconds and one expiring after 1 minute have the same lifetime. Five minutes gives a genuine difference. A range, an approximate duration or conflicting explicit values do not establish one fixed lifetime. The graph shows the supporting quotation and has an expandable passage.

Automatic comparison practice additionally requires the evidence to appear in both approved card references, from distinct readings. Conflicting indexed values in either reading disqualify that dimension. The pair becomes eligible 24 hours after both concepts have received Good or Easy. Optional revision examples select quoted statements from the learner's library. Learner-authored scenarios remain separate.

## Verification and limits

### Local engineering checks

The review used disposable PostgreSQL 16 databases on an ARM64 Mac with Python 3.13.5. The focused pair measurement used FastAPI's in-process test client, a local database socket, one warm-up and 50 sequential requests per size. Each library alternated the two synthetic examples above with unique region text. The focused reading was the last saved reading. Each response had to include the role and two further differences.

| Library | Indexed facts | Median | 95th percentile |
| --- | ---: | ---: | ---: |
| 50 readings | 150 | 5.41 ms | 6.01 ms |
| 500 readings | 1,500 | 9.06 ms | 9.51 ms |

An earlier version of this new query took 44.06 ms at the median and 45.35 ms at the 95th percentile for 500 readings. The query plan showed a source scan restricted only by owner repeated for each eligible fact. Looking up creation time by both owner and source ID removed the repeated library scans. These synthetic runs exclude browser and network latency, concurrent readers, ingestion and live inference. They establish no production capacity or accuracy estimate.

A migration rehearsal rebuilt 368 synthetic readings. The notification IDs and read timestamps for 16 notifications, including two acknowledged items, and the schedules and review counts for 366 readings matched before and after. The chunk count and total saved character count were unchanged. Let both workers finish before evaluating an upgraded library.

### Content checks

The [default pair and revision tests](../backend/tests/test_paired_revision.py) exercise synthetic text, PDF page anchors, Unicode offsets, duplicate readings, corrections, cross-owner access, and a 200-item numbered checklist. The [content checks](../backend/tests/test_content_quality.py) include a reading with 20 rules and a formatter that returns just the lead. The test requires every rule to remain available in the main brief or the expandable list. The [browser checks](../backend/tests/browser_comparison.py) exercise the comparison, self-check, graph and source links using the real API and synthetic provider responses.

To evaluate learner recall, give comparable groups equal study time using the same readings. Before the session, independently label the critical facts, qualifying conditions and acceptable paraphrases. At seven days, ask learners to recall them without cues and solve a new design problem. Report the fraction of labeled points recalled, the fraction of important conditions missed, and the number of learners assessed. Score the new decision separately for mechanism, reason and a condition that changes the choice. Repeat at 30 days. Keep those outcomes separate from scheduling targets, self-ratings and reading completions.

The tests use synthetic readings and controlled provider responses. They exercise server validation and rendering, including late evidence, mismatched layers, misleading fragments, unsupported rationales, conflicting settings, ambiguous scope, permission changes and missing cells. These tests do not measure a live model's error rate.

For a release evaluation, use a held-out, expert-labeled set of representative readings. Label the question, intended actor, scope, mechanism, reason, conditions, source span and expected abstentions before generation. Have two reviewers independently grade the displayed rows and resolve disagreements. Count a row as incorrect if any displayed field or the question misleads. Report incorrect displayed rows divided by all displayed rows, along with the number of rows, coverage of expected comparisons and false positives on pairs that should have been omitted. Report zero displayed rows as no precision estimate. Repeat across model versions and include difficult negatives, different languages and extracted PDFs. A system that shows nothing must not score as perfect.

For a concrete precision target of 99%, grade one randomly sampled displayed point from each of 299 independent, representative comparison sets. Count the entire point as wrong if any choice, qualification, supporting reading, citation, denominator or gap is misleading. With zero errors, the one-sided 95% exact binomial lower bound is `0.05 ** (1/299)`, about 99.003%. This assumes independent samples from a stable population. Reusing the same articles across cases or counting all fourteen copies as independent trials invalidates that assumption. Report coverage and missed important differences alongside precision. The synthetic regression tests do not supply this estimate.

The source rules are strongest for explicit English prose. They can miss a qualification in another section, mixed variants, synonyms, pronouns or a correction that uses unexpected wording. The same model can make the same mistake twice. For sensitive study material, inspect the cited passages and verify disputed claims against a trusted primary source.
