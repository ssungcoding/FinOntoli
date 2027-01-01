# FinOntoli: paired working-graph evaluation

Both conditions call the web application's `run_workflow` (O-R1). The baseline uses the existing static ontology, not plain retrieval. The intervention additionally reads question-specific graph state to select evidence for planning. Both use the same corpus, model and downstream verifier. The cost of any extra adaptive search is counted; equal limits do not imply equal compute. This comparison measures the deployed change as a whole, not the causal effect of individual graph operations.

| Protocol | Choice |
| --- | --- |
| Questions | Original frozen pilot (6) and main (30), separately reported. Each has equal numbers of new plans, redesigns, and unanswerable requests. These are reused cases, not an independent new holdout. |
| Fairness | Exact same input/as-of for both arms. Counterbalanced order within stratum, warm read-only RDF, cold query-embedding cache per arm, same call/token ceilings and index hashes. Model-generated outputs are stochastic. |
| Primary | Fraction of required propositions present and supported by source-linked final facts, averaged by question. The rubric permits another official source if it supports the complete fact. |
| Secondary | Separately blinded same-model judge plus exact local source field, unit, scope, period, and citation checks; scope/time errors, required-anchor retrieval, correct abstention, over-abstention, proposal completion, service latency and actual API usage. Not a human assessment of commercial value. |
| Inference | Candidate minus static on complete pairs only; 2,000 stratified paired bootstrap replicates. No interval for fewer than 10 eligible pairs. Report all planned outputs, failures, missing denominators and usage from incomplete runs. |
| Privacy | All outputs, individual evidence, benchmark gold and API journals stay in ignored `outputs/`. No new corpus content or raw tracing sent to LangSmith. The local service and blinded audit use the configured inference API in live mode. |

Run from the project root in the existing virtual environment:

1. `python -m evaluation.dynamic_compare prepare --split pilot` verifies the original lock and source anchors, then pins app/evaluator and index file hashes locally. Preparing never calls a model.
2. For an authorized live run, the connected operator executes `python -m evaluation.dynamic_compare heartbeat` and refreshes it **from a confirmed live session** at least every 60 seconds. Do not run a detached heartbeat timer. The run stops issuing requests after 75 seconds without contact; an already sent request may finish.
3. `python -m evaluation.dynamic_compare run --split pilot --workers 2`. Inspect the private aggregate at `outputs/dynamic_compare/dynamic/pilot/summary.json`. For the original 30 main cases use `--split heldout`. Per output limit: six response requests including the judge and four embedding requests, SDK retries disabled. Token-based costs are estimates at the previous evaluation's recorded prices, not billing data.
4. Optional ablation: `--candidate record_only` compares recording without graph-driven selection against static; it starts a **separate paid** comparison, not a reuse of dynamic outputs. No arm silently retries an interrupted or failed attempt. Preserve its journal before any new experiment.

For offline tests: `python -m unittest evaluation.test_dynamic_compare`.

## Follow-up comparisons

Use `python -m evaluation.fresh_compare prepare --dataset development --version <candidate-version>` to lock the original six pilot cases against the current code. The pilot is used for development. Replace `prepare` with `run` for an authorized live comparison.

`python -m evaluation.fresh_compare run --dataset replay --version <candidate-version>` reruns the 30 original main questions with release static, improved dynamic and a record-only arm. The record-only arm carries forward the initial cards in order with zero graph-directed queries. All original questions and reference labels are preserved for comparison. One legacy reference is dated after its question's cutoff. The verifier and exact source check apply the cutoff to every arm.

Once a candidate is selected and reviewed, `python -m evaluation.fresh_compare run --dataset fresh --version final` evaluates the sealed 24-question benchmark under ignored `outputs/fresh_holdout/`. It compares release static, improved dynamic, and improved static-ranked context expansion. The two improved arms share the planning and final verification logic, the top-10 seed and the 13-card cap. This comparison measures the difference between graph-guided search and expansion from the original ranking. The primary metric is blinded supported-fact recall. The secondary check requires preregistered source rows and fields. Any later tuning requires a new independent sealed set.

The follow-up runs share the connected-operator heartbeat above and a cumulative estimated $1.50 cap. The runner records actual reported usage, maintains a reservation for in-flight requests and writes a summary of available results if stopped. The raw datasets, outputs, judgments and usage journals stay in ignored directories.

### Offline retrieval on the original 30 questions

Using the recorded top-10 seeds and the same immutable SQLite and RDF files, the historical dynamic policy reproduced all 30 recorded planner selections. The following checks use the original primary source-card IDs. These measurements cover evidence selection before drafting.

| Initial policy | Required card hits | Question-macro recall | Focused searches | Seed cards removed |
| --- | ---: | ---: | ---: | ---: |
| Release static | 23/37 | 65.0% | 0 | 0 |
| Record only | 23/37 | 65.0% | 0 | 0 |
| Initial dynamic | 23/37 | 65.0% | 55 | 8 |
| Dot's development candidate | 30/37 | 83.3% | 31 | 0 |
| Direct-only trial | 25/37 | 71.7% | 32 | 0 |
| Selected dynamic candidate | 30/37 | 83.3% | 32 | 0 |

The direct-only trial dropped five required cards that conveyed valid FAQ, survey or notice context at their reported scope. The selected policy preserves explicitly marked context after prioritizing missing direct fields. It adds up to three cards and retains the initial valid seed. The static-ranked expansion control can assess graph-guided search under the same cap.

The development trial was interrupted after the offline comparison exposed the loss. Its separate sealed run had already started. Neither intermediate fresh quality scores nor its prompts were used to select the final candidate. The interrupted artifacts retain their original version and the partial sealed run is excluded from final-candidate quality claims.

### Live replay, selected candidate

The original 30 questions produced 90 scored outputs through `run_workflow`. All three conditions used the same model, snapshot, index and call limits. The blind audit used the same model family and checked each citation against the local source field. The earlier 30-question run measured 63.3% required-fact recall for the initial dynamic policy and 70.0% for its concurrent static baseline. The table below uses the new run's concurrent controls.

| Metric | Release static | Record only | Selected dynamic |
| --- | ---: | ---: | ---: |
| Required facts with supported citations, question-macro | 60.0% | 63.3% | 68.3% |
| Required facts with supported citations, pooled | 23/37 | 23/37 | 25/37 |
| Exact preregistered source and field, pooled | 18/37 | 18/37 | 21/37 |
| Planner-input anchor recall, question-macro | 65.0% | 65.0% | 83.3% |
| Final factual claim support, question-macro | 87.19% | 88.34% | 90.05% |
| Scope/time errors, pooled | 3/109 | 4/130 | 4/107 |
| Appropriate abstention on unanswerable requests | 3/10 | 3/10 | 7/10 |
| Complete abstention on answerable requests | 13/20 | 10/20 | 11/20 |
| Complete proposals on answerable requests | 3/20 | 3/20 | 3/20 |
| Service latency p50 / p95 | 37.24 s / 47.00 s | 37.11 s / 47.21 s | 38.30 s / 46.22 s |
| Estimated API cost, including evaluation | $0.23347 | $0.23246 | $0.25091 |

The primary difference was +8.3 percentage points against static (95% paired CI −6.7 to +21.7) and +5.0 against record only (−10.0 to +18.3). Planner-input anchor recall was +18.3 points against both controls (+6.7 to +31.7). Of 16 new cards selected, seven were preregistered anchors and six of those anchors were cited in final facts. All three arms retrieved the same initial card set in all 30 cases. Initial order matched in 27 cases across all three arms. Within those 27, planner-input recall improved by 13.0 points (+1.9 to +25.9), and final fact recall against static rose by 5.6 points (−9.3 to +20.4). Record only preserved its own seed order and made no graph-directed searches in all 30 cases.

The selected dynamic condition reduced complete abstentions against static, while record only had one fewer. Among the 11 answerable tasks that selected dynamic still abstained on, nine contained an invalid-citation issue in the verifier ledger. Task completion stayed at 3/20. The static default remains in place. The final comparison cost an estimated $0.71684. Cumulative estimated API usage including development and interrupted runs was $1.28775 of the $1.50 cap.

The reused questions and automatic judge leave final-answer improvement uncertain. The interrupted independent run scored 27/72 outputs for the discarded candidate. Those scores were excluded and no independent benchmark result is available for the selected candidate. Matched-cap static-ranked expansion remains unmeasured for that candidate.

### Follow-up on claim-level review

Archived dynamic outputs had 21 second adjudications with no new source in 30 tasks. On those unchanged retrievals, 23 proposal atoms moved from not applicable to insufficient, and no insufficient claim moved to supported. The revised dynamic and matched-cap conditions retain validated decisions with unchanged evidence and send only changed candidate sets back for semantic adjudication. Subject, period, scope and field constraints apply before counterevidence search results are truncated.

The first six-question development check of this revision produced nine scored outputs and four complete pairs before the live lease expired. Both arms recovered all four preregistered facts in the complete pairs. Complete abstention on answerable questions was 2/3 in static and 1/3 in dynamic. The one paired unanswerable question received adequate abstention in static and lacked a sufficiently specific verification action in dynamic. Follow-up instructions now identify the source table, scale and denominator for narrow survey questions. This small development check does not establish end-to-end quality.

A new cohort can be sealed separately under `outputs/fresh_holdout_<name>/` with `cases.json`, `gold.json` and `manifest.json`. Pass `--fresh-set <name> --version final`. The runner retains the original locked cohort and rejects duplicate normalized requests against prior benchmarks. Use `--cumulative-cap` only when the operator authorizes a different cumulative estimated budget. The fixed corpus, models, three arms, paired audit and call ceilings remain in force.

### Independent retrieval comparison

The new cohort used 24 source-disjoint questions and 48 preregistered source fields. The same live query embedding and initial ranked cards were shared by all conditions for each question. This experiment ended before answer generation and scoring.

| Initial search | Preregistered references in the planner input | Question-macro recall | Extra cards |
| --- | ---: | ---: | ---: |
| Release static | 41/48 | 81.25% | 0 |
| Static-ranked expansion, same cap | 41/48 | 81.25% | 63 |
| Graph-guided expansion | 43/48 | 83.33% | 8 |

Graph-guided search increased task-macro recall by 2.08 percentage points against both controls (95% paired CI 0.00 to 6.25). Both extra references came from new-design cases. The graph made seven focused local queries across 24 requests and preserved every initial card. The comparison used 24 embeddings at an estimated $0.000059 and no response-model calls. Final-answer quality remains open for this cohort.

### Unscored candidate: review evidence selection at a full card budget

The initial 10 seed cards and up to 3 supplemental cards can fill the planner
budget before the review retrieval. In the previous policy, the revision then
received the old prefix even when the review found the only in-scope source for
a missing field. The candidate changes review selection in **both** graph and
same-cap static-expansion modes. Release static is unchanged.

After canonical rehydration and conflict filtering, the selector starts with
the same ranked prefix. It will admit an overflow card only when it supplies a
previously uncovered, requested field group at the correct scope. It never
evicts an eligible original seed, an audit-bound first-draft citation, or a
sole witness for any already-covered field group. Surviving cards retain their
relative order, and prior citation aliases are rebound to the new list. There
is no extra retrieval, model call, or increase in the 13-card cap.

The offline regressions in `tests/test_review_pool_revision.py` exercise
the real workflow with synthetic cards and stubbed model responses. They
demonstrate the missing-field repair and no-swap cases, not a final-answer
quality gain. Scores above refer to earlier versions. Freeze the candidate
before running the paired, blinded full-answer comparison; keep release static
as default until that comparison supports a change.
