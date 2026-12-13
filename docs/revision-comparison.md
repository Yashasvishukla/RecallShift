# How RecallShift chooses revision and comparison content

The goal is to show what a saved reading actually says, with enough context to check it. RecallShift favors leaving out a comparison when the evidence is weak. A quote can accurately reproduce a mistake in the original article. No step here establishes that the article is factually correct.

## What the investigation found

| Reproduced problem | What the learner now sees | Remaining limitation |
| --- | --- | --- |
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

For a digest, the server collects distinct statements. It keeps common follow-on exceptions with the preceding claim, treats a single newline as a possible wrapped line and omits identified boundary fragments. It favors substantive text over generic introductions. It selects a lead using title overlap, amount of information and position among the first ten candidates. It then chooses up to thirteen more, rewarding coverage, recurring themes, explanatory wording and new terms while penalizing repetition. It never cuts a sentence at the old 420-character limit. When no complete statement survives a split, the reading view shows the saved text in order.

Without an enabled formatter, the lead becomes the takeaway. Local rules group additional quotes under mechanism, details and conditions. With formatting enabled, the server also samples complete statements from up to 24 regions of the reading. The formatter can select excerpt numbers and predefined headings. The server resolves the numbers to saved text and retains the passage for each point. Invalid and repeated supporting IDs are skipped. A bad takeaway or invalid response leaves the local brief available. Old paraphrased briefs and truncated highlights are ignored.

The local ranker gives the first six supporting slots priority for recognizable constraints and rewards excerpts from different parts of the reading. Supporting points retain source order within local sections. The server separately scans the reading for additional limits outside the 14 selections. Long or incomplete statements get links to the surrounding passages. The passage count measures how much of the source the brief draws from. It cannot measure how many important ideas were learned.

For the chat reading, the question asks why the connection carries traffic in both directions. The answer includes “because participants exchange messages.” The learner can compare their explanation with the original and decide whether to review again tomorrow. When several distinct prompts are available, the starting prompt rotates after each completed reading review.

### 3. Choose the comparison set

Open **Revision → Compare designs**. The picker starts with a focused reading, if supplied, and readings added or reviewed today in the learner's time zone, up to six. The learner can change the selection. The server requires two to six distinct readable sources belonging to that account. It checks the configured provider, consent, concurrency and daily allowance. One comparison reserves one allowance entry, even if it returns no rows.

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

The [content checks](../backend/tests/test_content_quality.py) include a reading with 20 rules and a formatter that returns just the lead. The test requires every rule to remain available in the main brief or the expandable list. The [browser checks](../backend/tests/browser_comparison.py) exercise the comparison, self-check, graph and source links using the real API and synthetic provider responses.

To evaluate learner recall, give comparable groups equal study time using the same readings. Before the session, independently label the critical facts, qualifying conditions and acceptable paraphrases. At seven days, ask learners to recall them without cues and solve a new design problem. Report the fraction of labeled points recalled, the fraction of important conditions missed, and the number of learners assessed. Score the new decision separately for mechanism, reason and a condition that changes the choice. Repeat at 30 days. Keep those outcomes separate from scheduling targets, self-ratings and reading completions.

The tests use synthetic readings and controlled provider responses. They exercise server validation and rendering, including late evidence, mismatched layers, misleading fragments, unsupported rationales, conflicting settings, ambiguous scope, permission changes and missing cells. These tests do not measure a live model's error rate.

For a release evaluation, use a held-out, expert-labeled set of representative readings. Label the question, intended actor, scope, mechanism, reason, conditions, source span and expected abstentions before generation. Have two reviewers independently grade the displayed rows and resolve disagreements. Count a row as incorrect if any displayed field or the question misleads. Report incorrect displayed rows divided by all displayed rows, along with the number of rows, coverage of expected comparisons and false positives on pairs that should have been omitted. Report zero displayed rows as no precision estimate. Repeat across model versions and include difficult negatives, different languages and extracted PDFs. A system that shows nothing must not score as perfect.

The source rules are strongest for explicit English prose. They can miss a qualification in another section, mixed variants, synonyms, pronouns or a correction that uses unexpected wording. The same model can make the same mistake twice. For sensitive study material, inspect the cited passages and verify disputed claims against a trusted primary source.
