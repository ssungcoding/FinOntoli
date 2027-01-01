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
