"""Fresh sealed evaluation. The preregistered private dataset is not in Git."""
import argparse
import csv
import fcntl
import json
import math
import re
from types import SimpleNamespace
from unittest.mock import patch
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import repeat
import random
from pathlib import Path

from . import dynamic_compare as dc, run as old, scoring as sc
from .unit_sensitivity import by_field

PRIVATE = old.ROOT / "outputs/fresh_holdout"
OUT = old.ROOT / "outputs/fresh_compare"
ABLATION = "dynamic_v2_no_search"
RECORD_ONLY = "record_only"
TOTAL_ESTIMATED_CAP = 1.50


def verify_inputs(tasks, gold, *, require_asof=True):
    from finontoli import retrieval
    by_view = {}
    for t in tasks:
        g = gold[t["id"]]
        for a in g["anchors"]:
            refs = a.get("accepted_sources", [a])
            for r in refs:
                by_view.setdefault(r["card"].split(":")[0], {})[(r["card"], r["field"], r["expect"])] = r
    checked = set()
    for view, refs in by_view.items():
        with (old.VIEWS / (view + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            lookup = {}
            pk = next(iter(refs.values()))["pk"]
            for row in csv.DictReader(f):
                key = view + ":" + "|".join(row[k] for k in pk)
                if key in lookup:
                    raise RuntimeError("duplicate canonical ID")
                lookup[key] = row
            for (cid, field, expect), r in refs.items():
                if cid not in lookup or expect not in lookup[cid].get(field, ""):
                    raise RuntimeError("preregistered source anchor has changed")
                checked.add((cid, field, expect))
    src = old.official_cards({cid for cid, _, _ in checked})
    after_asof = 0
    for t in tasks:
        for a in gold[t["id"]]["anchors"]:
            for r in a.get("accepted_sources", [a]):
                c = src[r["card"]]
                if (r["expect"] not in c["values"][r["field"]]
                        or not all(c.get(x) for x in ("snapshot_id", "locator", "source_url"))):
                    raise RuntimeError("canonical anchor provenance failed")
                if not retrieval.eligible(c, t["input"]["as_of"]):
                    after_asof += 1
    if after_asof and require_asof:
        raise RuntimeError("preregistered anchor is unavailable on the case date")
    return len(checked), after_asof


def cases(dataset, fresh_set=None):
    if dataset in {"development", "replay"}:
        split = "pilot" if dataset == "development" else "heldout"
        tasks, gold = old.objects()
        tasks = [t for t in tasks if t["split"] == split]
        original = sc.read(old.E / (split + "_lock.json"))
        if sc.digest(old.E / "cases.json") != original["cases_sha256"] or sc.digest(old.E / "gold.json") != original["gold_sha256"]:
            raise RuntimeError("original benchmark inputs changed")
        return tasks, {t["id"]: gold[t["id"]] for t in tasks}, split, original
    if fresh_set and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}",fresh_set):
        raise ValueError("use a short lowercase cohort name")
    private = PRIVATE.with_name(PRIVATE.name+"_"+fresh_set) if fresh_set else PRIVATE
    tasks = sc.read(private / "cases.json")
    gold_list = sc.read(private / "gold.json")
    m = sc.read(private / "manifest.json")
    if (sc.digest(private / "cases.json") != m["cases_sha"]
            or sc.digest(private / "gold.json") != m["gold_sha"]
            or len(tasks) != 24 or len({t["id"] for t in tasks}) != 24
            or len(gold_list)!=24 or len({g["id"] for g in gold_list})!=24
            or {t["id"] for t in tasks} != {g["id"] for g in gold_list}
            or Counter(g["stratum"] for g in gold_list) != Counter(N=8,R=8,U=8)):
        raise RuntimeError("fresh private inputs changed after preregistration")
    prior=old.objects()[0]
    if fresh_set:
        if fresh_set=="final":
            raise ValueError("final is reserved for the original sealed cohort")
        prior=[*prior,*sc.read(PRIVATE/"cases.json")]
        for manifest in PRIVATE.parent.glob(PRIVATE.name+"_*/manifest.json"):
            if manifest.parent!=private:
                prior.extend(sc.read(manifest.parent/"cases.json"))
    normalize=lambda need:re.sub(r"\s+","",need).casefold()
    requests={normalize(x["input"]["need"]) for x in tasks}
    if len(requests)!=24 or requests & {normalize(t["input"]["need"]) for t in prior}:
        raise RuntimeError("repeated tasks leaked into fresh evaluation")
    return tasks, {g["id"]: g for g in gold_list}, "fresh", m


def orders(tasks,gold,split,dataset):
    if dataset=="development":
        return dc.schedule(tasks,gold,split,"dynamic")
    # Balanced cyclic (Latin) order per stratum, plus deterministic job randomization.
    groups=defaultdict(list)
    for t in tasks:
        groups[gold[t["id"]]["stratum"]].append(t)
    jobs=[]
    arms=["static","dynamic",RECORD_ONLY if dataset=="replay" else ABLATION]
    for offset,(stratum,members) in enumerate(sorted(groups.items())):
        for i,t in enumerate(sorted(members,key=lambda x:x["id"])):
            j=(offset+i)%len(arms)
            jobs.append((t,gold[t["id"]],arms[j:]+arms[:j]))
    random.Random(sc.SEED).shuffle(jobs)
    return jobs


def lock(dataset, version, fresh_set=None, *, cumulative_cap=None):
    from finontoli import corpus, planner, retrieval, service
    if not version or not version.replace("_","").replace("-","").isalnum():
        raise ValueError("use a short version identifier")
    if dataset == "fresh" and version != "final":
        raise ValueError("one final designated run for this sealed fresh set")
    if fresh_set and dataset!="fresh":
        raise ValueError("a named cohort is only supported with the fresh dataset")
    tasks, gold, split, original = cases(dataset,fresh_set)
    info = service.status()
    if not info["ready"] or info["index"]["fingerprint"] != original["corpus"] or sc.digest(corpus.ONTOLOGY) != original["ontology_sha256"]:
        raise RuntimeError("source snapshot changed")
    index = {p.name: sc.digest(p) for p in retrieval.filenames()}
    if dataset == "fresh" and index != original["index_sha"]:
        raise RuntimeError("Sealed index files changed")
    model = original.get("model_id")
    if dataset in {"replay", "fresh"}:
        published = dc.OUT / "dynamic" / "heldout" / "lock.json"
        if published.is_file():
            previous = sc.read(published)
            if index != previous["index_sha"]:
                raise RuntimeError("index differs from the original 30-case run")
            model = previous["model_id"]
    if model and info["model_id"] != model:
        raise RuntimeError("model differs from the original evaluation")
    jobs = orders(tasks, gold, split, dataset)
    folder = OUT / dataset / (fresh_set or version)
    app = sorted((old.ROOT/"finontoli").glob("*.py"))
    scorer = [Path(__file__), *(old.ROOT/"evaluation"/f for f in ("dynamic_compare.py","run.py","judge.py","scoring.py","unit_sensitivity.py"))]
    if dataset in {"development", "replay"}:
        inputs = {"cases_sha": original["cases_sha256"], "gold_sha": original["gold_sha256"]}
    else:
        inputs = {"cases_sha": original["cases_sha"], "gold_sha": original["gold_sha"]}
    anchors, after_asof = verify_inputs(tasks,gold,require_asof=dataset!="replay")
    cap=TOTAL_ESTIMATED_CAP if cumulative_cap is None else cumulative_cap
    if not math.isfinite(cap) or cap<=0:
        raise ValueError("the cumulative estimate cap must be finite and positive")
    m = {**inputs, "dataset":dataset,"version":version,"n_pairs":len(jobs),
         "n_anchors":sum(len(g["anchors"]) for g in gold.values()),"n_unique_anchors_checked":anchors,
         "n_source_references_after_request_date":after_asof,
         "arms":sorted({arm for _,_,arms in jobs for arm in arms}),
         "order":[[t["id"],g["stratum"],a] for t,g,a in jobs],
         "corpus":info["index"]["fingerprint"],"ontology_sha256":original["ontology_sha256"],
         "index_sha":index,"model":planner.MODEL,"k":retrieval.K,
         "app_sha":{p.name:sc.digest(p) for p in app},"evaluation_sha":{p.name:sc.digest(p) for p in scorer},
         "call_limits":dc.LIMIT,"cumulative_estimated_usd_cap_across_development_and_fresh":cap,"rate_estimate_usd":{**sc.RATES,"embedding":dc.EMBED_USD_PER_MILLION},
         "analysis_plan": "primary blinded supported required facts task-macro recall; paired 95% CI for adequately sampled strata; claim support/scope errors and appropriate vs over-abstention; strict prespecified anchor coverage as secondary; no causal or statistical superiority from point differences alone"}
    if fresh_set:
        m["fresh_set"]=fresh_set
    file=folder/"lock.json"
    if file.exists():
        if sc.read(file)!=m:
            raise RuntimeError("locked version changed; do not overwrite")
    else:
        sc.write(file,m)
    return jobs,folder


def strict_recall(answer, judgment, gold, official, asof):
    """Conservative secondary check of explicitly preregistered equivalent anchor rows/fields."""
    claims = {c["id"]:c for c in answer["atomic_claims"] if c["kind"]=="fact"}
    facts = {r["claim_id"]:r for r in judgment["facts"]}
    confirmed = {}
    for cid,c in claims.items():
        f = facts[cid]
        refs = by_field(c,official,asof)
        if refs and all(ok for _,ok in refs) and f["entailed"] and not any(f[k] for k in ("scope_error","time_error","value_error")):
            confirmed[cid] = {(e,c["field"]) for e,_ in refs}
    recovered = 0
    for r in judgment["gold_facts"]:
        a = gold["anchors"][r["i"]]
        allowed = {(x["card"],x["field"]) for x in a.get("accepted_sources",[a])}
        if r["supported"] and r["claim_ids"] and all(cid in confirmed for cid in r["claim_ids"]):
            referenced = set().union(*(confirmed[cid] for cid in r["claim_ids"]))
            if referenced & allowed:
                recovered += 1
    return recovered,len(gold["anchors"])


def summary(jobs,folder):
    arms=list(dict.fromkeys(arm for _,_,aa in jobs for arm in aa))
    dataset=folder.parent.name
    s=dc.summarize(folder,[(t,g,["static","dynamic"]) for t,g,_ in jobs],"dynamic",save=False)
    s["scope"]={"fresh":"New preregistered independent questions",
                "development":"Original development pilot questions reused",
                "replay":"Original 30 main questions reused"}[dataset] + "; automated same-model blind audit."
    all_rows=[sc.read(p) for t,_,aa in jobs for arm in aa
              if (p:=folder/t["id"]/arm/"metrics.json").is_file()]
    s["n_valid_outputs_all_arms"]=len(all_rows)
    s["planned_outputs_all_arms"]=len(jobs)*len(arms)
    s["complete_cases_all_arms"]=sum(all((folder/t["id"]/arm/"metrics.json").is_file() for arm in aa)
                                    for t,_,aa in jobs)
    if RECORD_ONLY in arms:
        recorded=dc.summarize(folder,[(t,g,["static",RECORD_ONLY]) for t,g,_ in jobs],RECORD_ONLY,save=False)
        s["record_only_control"]={
            "record_only": recorded["arms"][RECORD_ONLY],
            "failures_record_only": [f for f in recorded["failures"] if f["arm"]==RECORD_ONLY],
            "paired_record_only_minus_static": recorded["paired_effect_candidate_minus_static"],
            "paired_dynamic_minus_record_only": paired(all_rows,"dynamic",RECORD_ONLY),
        }
    if ABLATION in arms:
        a=dc.summarize(folder,[(t,g,["static",ABLATION]) for t,g,_ in jobs],ABLATION,save=False)
        s["search_ablation"]={"without_search":a["arms"][ABLATION],
                              "n_valid_without_search":sum(r["arm"]==ABLATION for r in all_rows),
                              "failures_without_search":[x for x in a["failures"] if x["arm"]==ABLATION],
                              "paired_dynamic_minus_no_search":paired(all_rows,"dynamic",ABLATION),
                              "scope":"Same improved planner/checker and shared top10 seed. Both can add at most 3 cards, graph-frontier vs static rank extension. Adaptive initial search only on graph condition; regular R1 and verifier shared. Not a pure graph-versus-text comparison."}
    rows=[]; diagnostic=Counter()
    for t,g,aa in jobs:
        if all((folder/t["id"]/arm/"metrics.json").is_file() for arm in ("static","dynamic")):
            a=sc.read(folder/t["id"]/"dynamic"/"answer.json")
            b=sc.read(folder/t["id"]/"static"/"answer.json")
            trace=a["trace"]["working_graph"]
            seed=set(trace["seed_ids"]);chosen=set(trace["selected_ids"])
            diagnostic["pairs_same_initial_seed"]+=seed==set(b["trace"]["initial_retrieved_ids"])
            diagnostic["pairs_same_initial_seed_order"]+=trace["seed_ids"]==b["trace"]["initial_retrieved_ids"]
            diagnostic["static_initial_cards"]+=len(b["trace"]["initial_retrieved_ids"])
            diagnostic["dynamic_initial_cards"]+=len(trace["selected_ids"])
            diagnostic["pairs_with_new_candidates"]+=bool(chosen-seed)
            diagnostic["new_candidates"]+=len(chosen-seed)
            diagnostic["removed_initial_candidates"]+=len(seed-chosen)
            diagnostic["graph_frontier_strategy"]+=trace.get("extension_strategy")=="graph_frontier"
            if RECORD_ONLY in aa and (folder/t["id"]/RECORD_ONLY/"metrics.json").is_file():
                recorded=sc.read(folder/t["id"]/RECORD_ONLY/"answer.json")
                recorded_trace=recorded["trace"]["working_graph"]
                diagnostic["record_only_invariant"]+=(
                    recorded_trace["seed_ids"]==recorded_trace["selected_ids"]==b["trace"]["initial_retrieved_ids"]
                    and recorded["telemetry"]["working_graph"]["focused_queries"]==0
                )
            if ABLATION in aa and (folder/t["id"]/ABLATION/"metrics.json").is_file():
                abr=sc.read(folder/t["id"]/ABLATION/"answer.json")
                at=abr["trace"].get("working_graph",{})
                diagnostic["ablation_same_seed"]+=set(at.get("seed_ids",[]))==seed
                diagnostic["ablation_same_seed_order"]+=at.get("seed_ids",[])==trace["seed_ids"]
                diagnostic["ablation_initial_cards"]+=len(at.get("selected_ids",[]))
                diagnostic["ablation_queried"]+=int(abr["telemetry"]["working_graph"].get("focused_queries",0)>0)
                diagnostic["ablation_static_rank_strategy"]+=at.get("extension_strategy")=="static_ranked"
                diagnostic["ablation_generic_additions"]+=len(set(at.get("selected_ids",[]))-seed)
                diagnostic["ablation_generic_cases"]+=bool(set(at.get("selected_ids",[]))-seed)
                diagnostic["ablation_seed_dropped"]+=len(seed-set(at.get("selected_ids",[])))
        for arm in aa:
            dest=folder/t["id"]/arm
            if not (dest/"metrics.json").is_file():continue
            answer=sc.read(dest/"answer.json")
            jud=sc.read(dest/"audit.json")["judgment"]
            ids={i for c in answer["atomic_claims"] for i in c.get("evidence_ids",[])}
            n,k=strict_recall(answer,jud,g,old.official_cards(ids),t["input"]["as_of"])
            rows.append(dict(case_id=t["id"],arm=arm,stratum=g["stratum"],strict_recall=sc.ratio(n,k),n_strict=n,n_gold=k))
    s["strict_prespecified_source_check"]={
        "arms":{arm:{"n_strict":sum(r["n_strict"] for r in rows if r["arm"]==arm),
                    "n_gold":sum(r["n_gold"] for r in rows if r["arm"]==arm),
                    "macro":sc.mean([r["strict_recall"] for r in rows if r["arm"]==arm])} for arm in arms},
        "paired":sc.pair_ci(rows,"dynamic","static","strict_recall",reps=2000),
        "scope":"Secondary exact preregistered equivalent source IDs/fields check; excludes nonlisted alternate valid sources counted under broad semantic primary."}
    for arm in (ABLATION, RECORD_ONLY):
        if arm in arms:
            s["strict_prespecified_source_check"]["paired_dynamic_minus_"+arm]=sc.pair_ci(rows,"dynamic",arm,"strict_recall",reps=2000)
    for k,v in s["strict_prespecified_source_check"].items():
        if k.startswith("paired") and v["n_paired"]<10:v.update(ci95=None,n_resamples=0)
    s["retrieval_control"]=dict(diagnostic)
    s["retrieval_control"]["search_ablation_valid"]=(ABLATION not in arms or
        (diagnostic["ablation_same_seed_order"]==len(jobs) and diagnostic["ablation_queried"]==0
         and diagnostic["ablation_static_rank_strategy"]==len(jobs)
         and diagnostic["graph_frontier_strategy"]==len(jobs)))
    sc.write(folder/"summary.json",s)
    return s

def paired(rows,left,right):
    contrasts={key:sc.pair_ci(rows,left,right,key,reps=2000) for key in dc.METRICS}
    for contrast in contrasts.values():
        if contrast["n_paired"]<10:contrast.update(ci95=None,n_resamples=0)
    return contrasts

def metered_guard(client,usage,stage,journal,*,cumulative_cap=None):
    """Shared cross-worker cap over all candidate runs, reserving before dispatch."""
    inner=dc_original_guard(client,usage,stage,journal)
    cap=TOTAL_ESTIMATED_CAP if cumulative_cap is None else cumulative_cap
    def reserve(kind,kw):
        bound=len(json.dumps(kw,ensure_ascii=False).encode())+2048
        amount=sc.usd(bound,kw.get("max_output_tokens",0)) if kind=="responses" else bound*dc.EMBED_USD_PER_MILLION/1e6
        ledger=OUT/"budget.json"
        with (OUT/"budget.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            entries=sc.read(ledger) if ledger.exists() else []
            if sum(e["reserved_usd"] for e in entries)+amount>cap:
                raise dc.StopRun("aggregate estimated price cap")
            idx=len(entries)
            entries.append({"ordinal":idx,"endpoint":kind,"stage":stage[0],"reserved_usd":amount,"status":"reserved"})
            sc.write(ledger,entries)
        return idx
    def reconcile(idx,new_attempt):
        ledger=OUT/"budget.json"
        with (OUT/"budget.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            entries=sc.read(ledger)
            e=entries[idx]
            if new_attempt is None:
                e.update(status="not_dispatched",reserved_usd=0)
            elif "estimate_usd" in new_attempt:
                e.update(status=new_attempt["status"],reserved_usd=new_attempt["estimate_usd"])
            else:
                # Unknown provider error: keep the estimate reserved rather than silently release.
                e.update(status=new_attempt["status"])
            sc.write(ledger,entries)
    def get_client():
        c=inner()
        def endpoint(kind):
            def create(**kw):
                dc.operator_present()
                idx=reserve(kind,kw); before=len(usage)
                try:return getattr(c,kind).create(**kw)
                finally:reconcile(idx,usage[-1] if len(usage)>before else None)
            return SimpleNamespace(create=create)
        return SimpleNamespace(responses=endpoint("responses"),embeddings=endpoint("embeddings"))
    return get_client


dc_original_guard=dc.guarded


def metered_pair(job,folder,*,cumulative_cap=None):
    with patch.object(dc,"guarded",partial(metered_guard,cumulative_cap=cumulative_cap)):
        return dc.run_pair(job,folder)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action",choices=("prepare","run","summary"))
    ap.add_argument("--dataset",choices=("development","replay","fresh"),required=True)
    ap.add_argument("--version",required=True)
    ap.add_argument("--fresh-set",help="a separately sealed cohort under outputs/fresh_holdout_<name>")
    ap.add_argument("--cumulative-cap",type=float,help="explicitly authorized cumulative estimated API cost in USD")
    ap.add_argument("--workers",type=int,choices=range(1,7),default=3)
    args=ap.parse_args()
    jobs,folder=lock(args.dataset,args.version,args.fresh_set,cumulative_cap=args.cumulative_cap)
    print("locked",args.dataset,len(jobs),"pairs",flush=True)
    if args.action=="prepare":return
    stopped=None
    try:
        if args.action=="run":
            dc.operator_present()
            execute=partial(metered_pair,cumulative_cap=args.cumulative_cap)
            if args.workers==1:
                for j in jobs:execute(j,folder)
            else:
                with ProcessPoolExecutor(max_workers=args.workers) as pool:
                    list(pool.map(execute,jobs,repeat(folder)))
    except dc.StopRun as exc:
        stopped=exc
    finally:
        s=summary(jobs,folder)
    print("complete",s["complete_pairs"],"/",s["planned_pairs"],"pairs",flush=True)
    if stopped:
        raise SystemExit(str(stopped))


if __name__=="__main__":
    main()
