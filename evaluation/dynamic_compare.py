"""Paired, source-audited evaluation of the web entry point. No paid calls by default."""
import argparse
import copy
import json
import random
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from . import run as old, scoring as sc
from .unit_sensitivity import by_field

OUT = old.ROOT / "outputs/dynamic_compare"
LEASE = OUT / "operator.lease"
METRICS = ("required_fact_recall", "source_support", "retrieved_gold_ids",
           "gold_seed_recall", "gold_planner_input_recall",
           "scope_time_error_rate", "completion_rate", "abstention_rate",
           "over_abstain", "forbidden", "latency_s")
COUNT = ("n_recovered", "n_required", "n_supported", "n_facts", "n_refs",
         "n_scope_errors", "n_scope", "n_extra_assertions", "n_no_facts",
         "over_abstain", "forbidden", "verifier_fts", "final_reverified",
         "n_answerable", "n_unanswerable", "gold_added_before_planning",
         "gold_lost_before_planning", "frontier_additions_cited")
# Per arm INCLUDING the separate blinded audit. Corpus setup/re-indexing never runs here.
LIMIT = {"responses": 6, "embeddings": 4}
MAX_ESTIMATED_USD_PER_OUTPUT = 0.10
EMBED_USD_PER_MILLION = 0.02  # historical list-price assumption, not an invoice


class StopRun(BaseException):
    """Cannot be swallowed by the app's ordinary degraded-mode Exception handlers."""


def operator_present():
    if not LEASE.is_file() or not (0 <= time.time() - LEASE.stat().st_mtime < 75):
        raise StopRun("connected operator lease expired")


def schedule(tasks, gold, split, candidate):
    # Reuse ALL originally allocated questions, not favorable examples.
    groups = defaultdict(list)
    for t in tasks:
        if t["split"] == split:
            groups[gold[t["id"]]["stratum"]].append(t)
    jobs = []
    for group, members in sorted(groups.items()):
        for i, t in enumerate(sorted(members, key=lambda x: x["id"])):
            arms = ["static", candidate] if i % 2 == 0 else [candidate, "static"]
            jobs.append((t, gold[t["id"]], arms))
    random.Random(sc.SEED).shuffle(jobs)
    return jobs


def protocol(split, candidate):
    from finontoli import corpus, retrieval, service
    info = service.status()
    if not info["ready"]:
        raise RuntimeError("local corpus unavailable; do not rebuild")
    tasks, gold = old.objects()
    jobs = schedule(tasks, gold, split, candidate)
    frozen = sc.read(old.E / (split + "_lock.json"))
    pinned = dict(cases_sha256=sc.digest(old.E / "cases.json"), gold_sha256=sc.digest(old.E / "gold.json"),
                  ontology_sha256=sc.digest(corpus.ONTOLOGY), corpus=info["index"]["fingerprint"],
                  model_id=info["model_id"], k=retrieval.K)
    if any(frozen[k] != v for k, v in pinned.items()):
        raise RuntimeError("original inputs, model or corpus differ; paired historical protocol invalid")
    runtime = list((old.ROOT / "finontoli").glob("*.py"))
    grader = [Path(__file__), *(old.ROOT / "evaluation" / f for f in
              ("run.py", "scoring.py", "unit_sensitivity.py", "judge.py"))]
    meta = {**pinned, "split": split, "candidate": candidate, "source_anchors_verified": old.resolve_anchors(gold),
            "schema": 1, "old_lock": frozen["version"], "arms": ["static", candidate],
            "api_response_cap": LIMIT, "per_output_estimated_price_cap_usd": MAX_ESTIMATED_USD_PER_OUTPUT,
            "rates_usd_per_million": {**sc.RATES, "embedding": EMBED_USD_PER_MILLION},
            "app_sha": {p.name: sc.digest(p) for p in runtime},
            "evaluator_sha": {p.name: sc.digest(p) for p in grader},
            "index_sha": {p.name: sc.digest(p) for p in retrieval.filenames()},
            "case_orders": [[t["id"], g["stratum"], a] for t, g, a in jobs]}
    if split == "heldout":
        pilot = OUT / candidate / "pilot"
        if not (pilot / "summary.json").is_file() or sc.read(pilot / "summary.json")["complete_pairs"] != 6:
            raise RuntimeError("complete all six pilot pairs before locking the main comparison")
        before = sc.read(pilot / "lock.json")
        for key in ("app_sha", "evaluator_sha", "index_sha", "cases_sha256", "gold_sha256", "model_id", "api_response_cap"):
            if before[key] != meta[key]:
                raise RuntimeError("pilot and main configurations differ; do not combine these versions")
    folder = OUT / candidate / split
    file = folder / "lock.json"
    if file.exists() and sc.read(file) != meta:
        raise RuntimeError("comparison changed after lock; preserve results and create a new version")
    if not file.exists():
        sc.write(file, meta)
    return jobs, folder


def guarded(client, usage, stage, journal):
    """All responses and embedding attempts, before dispatch; no SDK retries or raw payloads."""
    def get_client():
        c = client().with_options(max_retries=0)
        def endpoint(name):
            def create(**kw):
                operator_present()
                if sum(e["kind"] == name for e in usage) >= LIMIT[name]:
                    raise StopRun("outbound-call cap")
                # UTF-8 bytes conservatively proxy tokens, including schema; reserve output limit.
                bound = len(json.dumps(kw, ensure_ascii=False).encode()) + 2048
                reserved = sc.usd(bound, kw.get("max_output_tokens", 0)) if name == "responses" else bound * EMBED_USD_PER_MILLION / 1e6
                if sum(e.get("estimate_usd", e["reservation_usd"]) for e in usage) + reserved > MAX_ESTIMATED_USD_PER_OUTPUT:
                    raise StopRun("estimated-price safety cap")
                item = {"stage": stage[0], "kind": name, "requested": kw["model"], "status": "attempt",
                        "reservation_usd": reserved}
                usage.append(item)
                sc.write(journal, usage)
                try:
                    r = getattr(c, name).create(**kw)
                except Exception as exc:
                    item["status"] = type(exc).__name__
                    sc.write(journal, usage)
                    raise
                u = r.usage
                i = int(getattr(u, "input_tokens", None) or getattr(u, "prompt_tokens", 0) or 0)
                o = int(getattr(u, "output_tokens", 0) or 0)
                item.update(status=getattr(r, "status", "completed"), model=r.model,
                            input_tokens=i, output_tokens=o,
                            estimate_usd=sc.usd(i, o) if name == "responses" else i * EMBED_USD_PER_MILLION / 1e6)
                sc.write(journal, usage)
                return r
            return SimpleNamespace(create=create)
        return SimpleNamespace(responses=endpoint("responses"), embeddings=endpoint("embeddings"))
    return get_client


def frontier_metrics(answer, gold):
    """Marginal retrieval change *before* stochastic drafting; final citations are separate."""
    trace = answer["trace"]
    graph = trace.get("working_graph") or {}
    initial = set(trace.get("initial_retrieved_ids", []))
    seed = set(graph.get("seed_ids", initial))
    selected = set(graph.get("selected_ids", initial))
    anchors = [a["card"] for a in gold["anchors"]]
    cited = {i for c in answer["atomic_claims"] if c["kind"] == "fact" for i in c["evidence_ids"]}
    return dict(gold_seed_recall=sc.ratio(sum(k in seed for k in anchors), len(anchors)),
                gold_planner_input_recall=sc.ratio(sum(k in selected for k in anchors), len(anchors)),
                gold_added_before_planning=sum(k in selected - seed for k in anchors),
                gold_lost_before_planning=sum(k in seed - selected for k in anchors),
                frontier_additions_cited=len((selected - seed) & cited))


def run_one(t, g, arm, folder):
    from finontoli import planner, retrieval, workflow
    from . import judge
    dest = folder / t["id"] / arm
    dest.mkdir(parents=True, exist_ok=True)
    metrics = dest / "metrics.json"
    if metrics.exists():
        return "cached"
    if (dest / "started").exists():
        return "incomplete; not retried"
    operator_present()
    (dest / "started").touch(exist_ok=False)
    usage, stage, step = [], ["service"], "workflow"
    try:
        # Separate processes for pairs; warm immutable graph but neither arm gets cached embeddings.
        workflow.v2_graph()
        with retrieval._query_lock:
            retrieval._queries.clear()
        proxy = guarded(retrieval.get_client, usage, stage, dest / "usage.json")
        with ExitStack() as stack:
            for module in (retrieval, planner, judge):
                stack.enter_context(patch.object(module, "get_client", proxy))
            start = time.monotonic()
            answer = workflow.run_workflow(copy.deepcopy(t["input"]), "O-R1",
                                            config={"working_graph": arm, "trace_metrics": False})
            elapsed = time.monotonic() - start
            sc.write(dest / "answer.json", answer)
            graph_trace = answer["trace"].get("working_graph", {})
            if (answer["telemetry"].get("working_graph", {}).get("mode") != arm
                    or graph_trace.get("mode", "static") != arm
                    or not {"plan_service", "reverify_final"} <= {e["node"] for e in answer["workflow_trace"]}):
                raise RuntimeError("expected real workflow/graph mode was not exercised")
            stage[0], step = "judge", "blind_audit"
            ref_ids = {eid for c in answer["atomic_claims"] for eid in c.get("evidence_ids", [])}
            official = old.official_cards(ref_ids)
            judgment, jt = judge.judge(t, g, answer, official)
            sc.write(dest / "audit.json", {"judgment": judgment, "usage": jt})
        step = "metrics"
        record = dict(answer=answer, judgment=judgment, judge_usage=jt, arm=arm, latency_s=elapsed)
        # Original paper's documented field-vs-card unit erratum, applied equally to BOTH arms.
        with patch.object(sc, "exact_refs", by_field):
            row = sc.score(record, g, t, official)
        v = answer["verification"]
        row.update(**frontier_metrics(answer, g), decision=answer["decision"], final_reverified=int(v["final_reverified"]),
                   n_answerable=int(g["stratum"] != "U"), n_unanswerable=int(g["stratum"] == "U"),
                   over_abstain=int(answer["decision"] == "abstain") if g["stratum"] != "U" else None,
                   verifier_fts=v["retrieval_count"], verifier_status=v["status"],
                   graph={k: val for k, val in answer["telemetry"].get("working_graph", {}).items()
                          if type(val) in (int, float, bool)}, usage=usage)
        if any(e["status"] != "completed" for e in usage):
            raise RuntimeError("noncompleted API response; recorded as incomplete")
        sc.write(metrics, row)
        return "scored"
    except (Exception, StopRun) as exc:
        sc.write(dest / "failure.json", {"stage": step, "error_type": type(exc).__name__})
        if isinstance(exc, StopRun):
            raise
        return "failed:" + step + ":" + type(exc).__name__


def run_pair(job, folder):
    t, g, arms = job
    for arm in arms:
        # Never start the other arm if Mac/operator contact has expired.
        operator_present()
        print(t["id"], arm, run_one(t, g, arm, folder), flush=True)


def summarize(folder, jobs, candidate, *, save=True):
    arms = ["static", candidate]
    rows = [sc.read(p) for t, _, _ in jobs for arm in arms
            if (p := folder / t["id"] / arm / "metrics.json").is_file()]
    pair_ids = {t["id"] for t, _, _ in jobs if all((folder / t["id"] / a / "metrics.json").is_file() for a in arms)}
    complete = [r for r in rows if r["case_id"] in pair_ids]
    summary = {"planned_pairs": len(jobs), "complete_pairs": len(pair_ids), "n_valid_arms": len(rows),
               "arms": {}, "paired_effect_candidate_minus_static": {}, "failures": [],
               "scope": "Original questions reused; automated same-model blind audit, not customer outcomes or expert reviews."}
    for t, g, aa in jobs:
        for a in aa:
            f = folder / t["id"] / a / "failure.json"
            if f.exists():
                summary["failures"].append({"case_id": t["id"], "arm": a, **sc.read(f)})
    for arm in arms:
        rr = [r for r in complete if r["arm"] == arm]
        usage = [u for p in folder.glob("*/" + arm + "/usage.json") for u in sc.read(p)]
        expected_responses = [u for u in usage if u["kind"] == "responses" and u["status"] == "completed"]
        summary["arms"][arm] = {
            "n_complete_pairs": len(rr),
            "counts": {k: sum(r[k] or 0 for r in rr) for k in COUNT},
            "macro": {k: sc.mean([r[k] for r in rr]) for k in METRICS},
            "eligible_tasks": {k: sum(r[k] is not None for r in rr) for k in METRICS},
            "latency_s": {q: sc.quant([r["latency_s"] for r in rr], p) for q,p in [("p50", .5), ("p95", .95)]},
            "graph_counter_totals": dict(sum((Counter(r["graph"]) for r in rr), Counter())),
            "api_all_attempts": len(usage), "api_success": len([u for u in usage if u["status"] == "completed"]),
            "actual_models": sorted({u.get("model") for u in expected_responses}),
            "usd_estimate_reported_usage": sum(u.get("estimate_usd", 0) for u in usage),
            "usage_by_stage": {s: {"attempts": len(z), "input_tokens": sum(u.get("input_tokens", 0) for u in z),
                                   "output_tokens": sum(u.get("output_tokens", 0) for u in z),
                                   "estimated_usd": sum(u.get("estimate_usd", 0) for u in z)}
                               for s in ("service:responses", "service:embeddings", "judge:responses")
                               if (z := [u for u in usage if u["stage"] + ":" + u["kind"] == s])}}
    for k in METRICS:
        contrast = sc.pair_ci(complete, candidate, "static", k, reps=2000)
        if contrast["n_paired"] < 10: # tiny pilot: point + denominator only
            contrast.update(ci95=None, n_resamples=0)
        summary["paired_effect_candidate_minus_static"][k] = contrast
    if save:
        sc.write(folder / "summary.json", summary)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("prepare", "run", "summary", "heartbeat"))
    ap.add_argument("--split", choices=("pilot", "heldout"), default="pilot")
    ap.add_argument("--candidate", choices=("dynamic", "dynamic_v1", "record_only"), default="dynamic")
    ap.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    args = ap.parse_args()
    if args.action == "heartbeat":
        LEASE.parent.mkdir(parents=True, exist_ok=True)
        LEASE.touch()
        return
    jobs, folder = protocol(args.split, args.candidate)
    print("frozen", args.split, len(jobs), "paired tasks", flush=True)
    if args.action == "prepare":
        return
    if args.action == "run":
        operator_present()
        if args.workers == 1:
            for job in jobs:
                run_pair(job, folder)
        else:
            from itertools import repeat
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                list(pool.map(run_pair, jobs, repeat(folder)))
    s = summarize(folder, jobs, args.candidate)
    print("complete", s["complete_pairs"], "/", s["planned_pairs"], "paired tasks", flush=True)


if __name__ == "__main__":
    main()
