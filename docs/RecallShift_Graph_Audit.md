# RecallShift · Two-design comparison and graph audit

27 December 2026 · Release candidate for the working tree based on a1272af, including its local changes.

**Decision.** Ready for review and staging. Do not promise a production accuracy percentage. The most useful improvement is being able to inspect two exact readings, including their missing and conflicting evidence. Coverage remains the main risk. In the harder synthetic test, 9 of 31 expected role differences were missed.

## What changed

- Creating a digest opens the saved source for notes, URLs and text PDFs. Processing, failure, retry, scheduling and the original text stay available. A new import never opens the recall form. Revision and the explicit Start Active Recall action still do.
- Compare opens a suggested pair when available. Either picker changes just one reading. Swap reverses the columns. The URL retains explicit source and peer IDs. A graph edge opens those exact two readings. If no supported contrast ranks, the chooser falls back to the available readings in the source list. A fallback is not evidence of a match.
- Technologies shows every indexed topic with a usable fact on both sides. Open a row to see the original evidence, attached limits and other supported dimensions. Settings isolates configuration differences. One-sided or conflicting dimensions remain identifiable. Same choice means equality after normalization, not equivalent suitability.
- Workload covers purpose, traffic and fitness. Trade-offs covers consistency, scaling, failure and cost. Each slot shows the first complete matching passage excerpt, up to 480 characters, or an explicit gap. Keyword matches are reading aids. They can miss an important later detail or retrieve an incidental mention. A missing excerpt never means that a property is absent.
- Practice hides both choices, reveals their evidence and offers a retry round for selected cards. These self-checks do not update the reading schedule or assert mastery. Group comparison retains the existing multi-reading summary and opt-in provider workflow.

## How the graph makes a decision

1. The importer stores immutable passages, offsets and source metadata per owner. SQL technology mentions supply candidate names. Python rules bind a predicate or setting to a topic and retain the source span. A named tool alone cannot establish a role. The example readings are fictional and intentionally distinct.
2. The design graph joins facts on topic and dimension. A normalized TTL of one minute matches 60 seconds. A repeated quote supplies one vote per reading. Conflicting choices disqualify the dimension. Distinct valid roles in a multi-purpose system can therefore look like conflict. Read the original context before discarding an alternative.
3. Automatic ranking prefers a distinct role, then workload, then other settings. Explanation, situation, focal reading and recency inform selection. A high rank does not measure engineering importance. The automatic graph limits its neighborhood to six peers and six displayed points per topic. The digest shows a featured difference plus up to two other differences. These caps do not restrict the new exact pair query.
4. The pair endpoint checks the two distinct IDs, signed-in owner, readable sources and pending indexing. One grouped query ranks candidates per source, topic and dimension. The second query retrieves the two sources’ passages. The projection matches offsets back to the original text and suppresses recognized third-party, historical, demo and test contexts. It keeps an adjacent trade-off only when complete and directly attached. A filtered top-ranked quote can leave a gap even if a weaker alternative exists. The additional filter applies to this view only. Stored facts, the older graph, inbox and schedules are unchanged.
5. Semantic retrieval can find related material. Vector similarity alone does not supply a role, recommendation or reason. The new endpoint makes no model calls. Optional provider comparison remains separate. Source fidelity does not prove the author was correct.

## Measured results

The audit scored explicit roles or abstention using 80 hand-labeled synthetic English statements, 40 positives and 40 negatives. Each case supplied a technology mention to the actual extractor. This isolates role recognition from technology discovery, parsing, PDF quality and source selection. A true positive requires the expected normalized role. An exact case also counts a correct abstention. Precision is TP / (TP + FP). Recall is TP / (TP + FN).

| Test | TP | FP | FN | Correct abstentions | Exact | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| First 48, original extractor | 19 | 5 | 5 | 19 | 38/48 | 79.2% | 79.2% |
| First 48, pair filter | 19 | 0 | 5 | 24 | 43/48 | 100% | 79.2% |
| Additional 32, before final scope fix | 14 | 3 | 2 | 13 | 27/32 | 82.4% | 87.5% |
| Additional 32, after final scope fix | 14 | 0 | 2 | 16 | 30/32 | 100% | 87.5% |
| All 80, final regression run | 33 | 0 | 7 | 40 | 73/80 | 100% | 82.5% |

**Interpretation.** The final 91.25% exact result and 90.4% role F1 are regression figures. Both sets influenced filter changes. Zero recorded false positives in these fixtures is not a guarantee for unseen readings. The second set initially exposed benchmark, test-harness and reference-implementation misattribution. The original graph remains susceptible to those errors. The 80 labels do not grade the profile excerpts, explanations, limits, parser output or learning outcomes.

**Pair simulation.** Recombining the 32 additional statements only within each supplied technology yielded 31 expected unequal-role comparisons. Before the last scope fix, 22 were correct, 13 were spurious and 9 were missed. After the fix, 22 were correct, none spurious and 9 missed. Recall stayed at 71.0%. These combinations reuse sentences and are dependent. This is a simulation of role contrasts, not a measurement of live ranked retrieval. A single missed role can hide several comparisons.

**What failed.** Direct session-storage verbs, indirect publishing, passive caching, multi-tool clauses and alternative phrasing for streaming were missed. For example, “Video metadata is cached in Redis” did not produce a cache role. Unusual wording, multi-role accounts, distant retractions, missing punctuation and languages other than English need separate evaluation. Organize notes around explicit mechanisms, conditions and reasons to improve inspectability.

## Verification and handoff

The source patch targets the current working tree, including locally added files. It does not contain the original repository, credentials, model weights, user data or a database. No new migration or runtime dependency is required.

1. From the original RecallShift root, run `git apply --check /path/to/RecallShift.patch` and then `git apply /path/to/RecallShift.patch`. Stop on a mismatch. The check was run against the local working tree at handoff.
2. Run `python -m backend.tests.pair_audit` and `python -m pytest -q backend/tests/test_design_pair.py` with the project dependencies. Run the existing database tests with disposable test databases. Never target a live learner database.
3. In frontend, run `npm ci`, `npm run check` and `RECALLSHIFT_STANDALONE=1 npm run build`. Generate the offline preview with `PYTHON=/path/to/python node wireframe/pair-preview.mjs`. The optional component harness uses jsdom 21.1.2. Run `node wireframe/pair-check.cjs` with it available on the module path.
4. Stage API and web together. Verify import → digest → optional review, a focused pair from the graph, swap and refresh, a conflicting setting, source highlights and the practice retry loop. Roll back API and web together if citation or ownership checks fail.

| Check | Result |
|---|---|
| Next.js standalone production build and TypeScript | Passed |
| Selected Python tests | 62 passed, 15 deselected. The selection covers roles, explicit settings, attribution, gaps and controller validation. |
| Embedded PostgreSQL 17.5 using PGlite with vector | All 17 migrations applied to a disposable instance. Indexed the four fictional designs. Verified 12 ordered pair queries, automatic pairing, row isolation and rejection of duplicate, foreign and pending IDs. This was an in-process test with a SQL adapter, not the deployed HTTP stack. |
| React component checks | Passed all 12 ordered pairs, swap, expansion, original passage highlights, workload, trade-offs, settings, answer reveal and selective retry in a simulated DOM. No CSS layout was evaluated. |
| Open release checks | Native database and Docker integration, browser rendering at desktop, 390 px and 320 px, keyboard and screen-reader checks, external providers, concurrent load and real-content accuracy. No deployment was performed. |

**Next accuracy gate.** Freeze rules first. Independently label fresh learner-approved source pairs, stratified by input format, technology, single versus multiple roles, agreement and abstentions. Keep related documents in the same split. Have two reviewers mark the source, role, workload, reason, qualifications, settings and reversal conditions independently. Resolve disagreements before scoring. Report per-field precision and recall, complete-row correctness, selection coverage, false positives on unsupported pairs and confidence intervals clustered by independent source set. Measure seven-day recall separately from graph quality.
