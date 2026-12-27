# Active Recall and the comparison inbox

The reader has already read the article. The first task is to reconstruct an idea from memory. The second is to distinguish situations where that idea plays different roles. The two tasks have different evidence requirements and share a sequence. The comparison appears only after the learner opens the notes.

## What the research supports

| Learning goal | Finding | How to use it in RecallShift |
| --- | --- | --- |
| Remember an article after a delay | In experiments with prose, recall practice helped on delayed tests even when rereading made people feel more confident. A broader review of classroom quizzing also found benefits that varied by design. [Roediger and Karpicke, 2006](https://journals.sagepub.com/doi/10.1111/j.1467-9280.2006.01693.x) and [Yang et al., 2021](https://pubmed.ncbi.nlm.nih.gov/33683913/) | After saving a link, answer one question from memory. The answer and the brief stay out of view until requested. The optional draft exists only for that question on this screen. |
| Correct omissions | In experiments with text, repeated attempts and access to the text for feedback improved subsequent recall. [Karpicke and Roediger, 2010](https://pubmed.ncbi.nlm.nih.gov/19966244/) | Compare your answer with a verbatim passage. Check the condition, exception or number you left out. Select **Ask me again at the end** and retry just those questions. These self-checks carry no score. |
| Retrieve the organization of an explanation | Headings helped readers recall topics and their organization in a controlled text study. [Sanchez et al., 2001](https://pubmed.ncbi.nlm.nih.gov/11414729/) | **Read notes** starts with one takeaway. Look for how the idea works, why it matters, conditions, examples and other details. Expand longer sections. The three visible bullets per section are a layout choice, with no assumed universal memory capacity. |
| Explain mechanisms and boundaries | Prompts for self-explanation helped across multiple learning tasks. Transfer from retrieval practice depends on what was practiced and how it is tested. [Bisra et al., 2018](https://doi.org/10.1007/s10648-018-9434-x) and [Pan and Rickard, 2018](https://pubmed.ncbi.nlm.nih.gov/29733621/) | Use the situation as a cue. Explain the action, what it achieves and what constraint matters. If the source gives no reason, keep your own hypothesis separate from the author's wording. |
| Retain ideas across weeks | The useful delay between sessions depends on the intended retention period. [Cepeda et al., 2006](https://pubmed.ncbi.nlm.nih.gov/16719566/) | Revision retains the existing 1, 3, 7, 14 and 30 day schedule, with **Review again tomorrow** and manual changes in Calendar. The intervals are defaults. The hourly comparison job is a delivery cadence, independent of memory scheduling. |
| Distinguish cases | A meta-analysis of 57 experiments found a benefit from comparing cases. Evidence for interleaving whole expository texts is less clear. [Alfieri et al., 2013](https://www.tandfonline.com/doi/abs/10.1080/00461520.2013.775712) and [Brunmair and Richter, 2019](https://pubmed.ncbi.nlm.nih.gov/31556629/) | Review one source at a time in Revision. Choose **Read notes** to see one aligned pair when available. The bell keeps a separate hourly history. Use **Test yourself** to hide the passages and reconstruct each role from the reading titles. |

These studies motivate design choices. They do not establish a recall rate for RecallShift, an optimal number of prompts or a guarantee that a short brief contains everything a reader needs.

## A worked example

Two synthetic readings demonstrate the difference between a use, its purpose and a stated reason.

| Reading | Situation and use | Supporting words |
| --- | --- | --- |
| Order processing | During peak traffic, checkout uses Apache Kafka to buffer order events | because inventory workers drain them slowly. |
| Subscription feed | The feed uses Kafka for fan-out | so that subscribers can consume events independently. |

In **Active Recall**, the first reading can ask what happens during peak traffic and why. It hides the component and the reason. After reveal, the passage gives the complete explanation. The second reading stays hidden during the individual question. **Read notes** can then show both cases.

In the **Comparison inbox**, both cases appear under Kafka. Ask which workload needs buffering and which needs independent consumers. For a new workload, identify which constraint actually applies before reusing either design. The cited words describe these two examples. They cannot establish that Kafka is required, that another technology would fail or that a design has been deployed.

The same mechanism can pair readings about using spaced repetition for geography and for ear training. Matching uses explicit statements from the saved text. Each case links to its passage. A shared term can have more than one meaning, so review the context before relying on a match.

## How to evaluate the feature

1. Label the main idea, essential mechanisms, reasons, limits and acceptable paraphrases in a held-out set before looking at the output. Include articles outside engineering and negative cases with misleading similarities.
2. Compare equal study time with and without Active Recall. Randomize which articles each reader studies in each format. Test unaided recall after seven days, then use a separate set at 30 days to avoid counting practice on the first test. Score the proportion of essential points recalled, missing conditions and unsupported additions.
3. Give a new situation with the same concept. Score the role selected, the reason it fits and one change that would alter the decision. Track performance separately from completion, confidence and time on screen.
4. For comparisons, have two independent readers check the same concept, correct attribution and support for every label and quotation. Count any misleading field as an incorrect comparison. Report precision, coverage, false matches on negative pairs and sample sizes together. If no comparisons appear, precision is unknown.

See the [implementation and verification guide](development.md#hourly-comparison-inbox) and the [separate manual comparison checks](revision-comparison.md).
