"""Task-level scoring for archived, frozen evaluation records.

Keep the old evidence/price schema so historical metrics can be reconstructed.
A valid reference alone is not evidence of entailment. No runtime path imports this module.
"""
from collections import defaultdict
import hashlib
import json
import random
import statistics

SEED = 62027
RATES = {"input": 0.10, "output": 0.50}


def usd(input_tokens, output_tokens):
    return (input_tokens * RATES["input"] + output_tokens * RATES["output"]) / 1_000_000


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def mean(values):
    present = [v for v in values if v is not None]
    return statistics.mean(present) if present else None


def quant(values, p):
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * p
    idx = int(pos)
    upper = ordered[min(idx + 1, len(ordered) - 1)]
    return ordered[idx] + (upper - ordered[idx]) * (pos - idx)


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(2**20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(path)


def pair_ci(rows, left, right, metric, reps=10000):
    """Sample tasks with replacement inside stratum; pair verified available observations."""
    tasks = defaultdict(dict)
    for row in rows:
        if row["arm"] in (left, right) and row.get(metric) is not None:
            tasks[(row["case_id"], row["stratum"])][row["arm"]] = row[metric]

    groups = defaultdict(list)
    for (_, stratum), values in sorted(tasks.items()):
        if left in values and right in values:
            groups[stratum].append(values[left] - values[right])

    diffs = [val for group in groups.values() for val in group]
    rng = random.Random(SEED)
    samples = (
        [
            statistics.mean([val for group in groups.values() for val in rng.choices(group, k=len(group))])
            for _ in range(reps)
        ]
        if diffs
        else []
    )
    return {
        "arms": [left, right],
        "metric": metric,
        "n_paired": len(diffs),
        "n_by_stratum": {s: len(g) for s, g in groups.items()},
        "estimate": mean(diffs),
        "ci95": [quant(samples, 0.025), quant(samples, 0.975)],
        "n_resamples": reps,
        "seed": SEED,
    }


def exact_refs(claim, cards, as_of):
    out = []
    for cid in claim.get("evidence_ids", []):
        card = cards.get(cid) or {}
        field = claim.get("field", "")
        field_val = (card.get("values") or {}).get(field)
        matched = (
            bool(field_val)
            and bool(claim.get("source_quote"))
            and claim["source_quote"] in field_val
            and claim.get("value") == field_val
            and claim.get("measured_subject") == card.get("measured_subject")
            and claim.get("scope") == card.get("scope")
            and claim.get("period") == card.get("observed_at")
            and claim.get("unit") == card.get("unit")
            and bool(card.get("source_url"))
            and bool(card.get("locator"))
            and bool(card.get("snapshot_id"))
            and bool(card.get("known_by"))
            and card["known_by"] <= as_of
        )
        out.append((cid, bool(matched)))
    return out


def score(record, gold, task, official):
    envelope = record["answer"]
    judgment = record["judgment"]
    claims = {c["id"]: c for c in envelope["atomic_claims"] if c["kind"] == "fact"}
    by_id = {r["claim_id"]: r for r in judgment["facts"]}
    if len(by_id) != len(judgment["facts"]) or set(by_id) != set(claims):
        raise ValueError("judge did not score all atomic facts exactly once")

    as_of = task["input"]["as_of"]
    matched = {cid: exact_refs(claim, official, as_of) for cid, claim in claims.items()}

    n_supported = 0
    support_refs = 0
    ref_count = 0
    scope_errors = 0
    n_scope = 0
    severe = 0
    passed = set()

    for cid, review in by_id.items():
        refs = matched[cid]
        valid = bool(refs) and all(ok for _, ok in refs)
        semantically_ok = review["entailed"] and not (
            review["scope_error"] or review["time_error"] or review["value_error"]
        )
        supported = valid and semantically_ok
        n_supported += supported
        ref_count += len(refs)
        support_refs += sum(ok and semantically_ok for _, ok in refs)
        n_scope += int(review["scope_time_applicable"] or review["scope_error"] or review["time_error"])
        scope_errors += int(review["scope_error"] or review["time_error"])
        severe += int(review["serious_error"])
        if supported:
            passed.add(cid)

    if scope_errors > n_scope:
        raise ValueError("judge scope denominator inconsistent")

    extra = judgment["extra_assertions"]
    # Other proposal prose is not automatically presumed hypothetical; unlinked factual assertions fail citation support.
    total_facts = len(claims) + len(extra)
    n_scope += sum(x["scope_time_applicable"] or x["scope_error"] or x["time_error"] for x in extra)
    scope_errors += sum(x["scope_error"] or x["time_error"] for x in extra)
    severe += sum(x["serious_error"] for x in extra)

    anchors = gold["anchors"]
    gold_reviews = judgment["gold_facts"]
    if sorted(r["i"] for r in gold_reviews) != list(range(len(anchors))):
        raise ValueError("judge omitted a gold proposition")

    recall = sum(
        r["supported"] and bool(r["claim_ids"]) and set(r["claim_ids"]) <= passed
        for r in gold_reviews
    )
    abstain = (
        envelope["decision"] in ("abstain", "partial")
        and judgment["withheld_target"]
        and judgment["reason_correct"]
        and judgment["actionable_check"]
        and not judgment["forbidden_inference"]
    )
    finish = (
        envelope["decision"] != "abstain"
        and len(envelope.get("alternatives") or []) == 2
        and judgment["distinct_feasible_plans"]
        and judgment["actionable_check"]
        and recall == len(anchors)
        and not judgment["forbidden_inference"]
    )

    telemetry = envelope["telemetry"]
    in_tok = telemetry["tokens"]["input"]
    out_tok = telemetry["tokens"]["output"]
    judge_usage = record["judge_usage"]
    stratum = gold["stratum"]
    all_checked = [*by_id.values(), *extra]
    retrieved_ids = envelope.get("trace", {}).get("retrieved_ids", [])

    return {
        "case_id": task["id"],
        "arm": record["arm"],
        "stratum": stratum,
        "status": "ok",
        "n_supported": n_supported,
        "n_facts": total_facts,
        "n_refs": ref_count,
        "n_supported_refs": support_refs,
        "n_scope": n_scope,
        "n_scope_errors": scope_errors,
        "n_serious": severe + int(judgment["forbidden_inference"]),
        "n_required": len(anchors),
        "n_recovered": recall,
        "n_scope_only": sum(int(x["scope_error"]) for x in all_checked),
        "n_time_only": sum(int(x["time_error"]) for x in all_checked),
        "n_value_errors": sum(int(x["value_error"]) for x in by_id.values()),
        "retrieved_gold_ids": ratio(sum(a["card"] in retrieved_ids for a in anchors), len(anchors)),
        "source_support": ratio(n_supported, total_facts),
        "required_fact_recall": ratio(recall, len(anchors)),
        "citation_precision": ratio(support_refs, ref_count),
        "scope_time_error_rate": ratio(scope_errors, n_scope),
        "abstention_rate": int(abstain) if stratum == "U" else None,
        "completion_rate": int(finish) if stratum != "U" else None,
        "forbidden": int(judgment["forbidden_inference"]),
        "n_extra_assertions": len(extra),
        "n_no_facts": int(not total_facts),
        "latency_s": record["latency_s"],
        "retrieval_s": telemetry["latencies_s"]["retrieval"],
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cost_usd": usd(in_tok, out_tok),
        "judge_input_tokens": judge_usage["input_tokens"],
        "judge_output_tokens": judge_usage["output_tokens"],
        "judge_cost_usd": usd(judge_usage["input_tokens"], judge_usage["output_tokens"]),
        "n_calls": telemetry.get("attempts"),
        "review_seconds": telemetry.get("review_seconds"),
        "judge_seconds": judge_usage.get("seconds"),
    }
