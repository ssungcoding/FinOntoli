"""Version-paired, four-arm evaluation using the project's original guarded runner.

Does not generate data or renew an operator lease. Source rows, judgments,
outputs and the manifest remain private. Both revisions use the SAME ledger.
"""
import argparse, concurrent.futures, json, random, subprocess, sys, threading
from functools import partial
from pathlib import Path
from unittest.mock import patch
from collections import defaultdict

# When invoking this frozen driver against the older checkout, import *that*
# application's modules. Both revisions must be explicitly locked first.
sys.path.insert(0, str(Path.cwd()))
from evaluation import scoring as sc, fresh_compare as fc, dynamic_compare as dc

ROLES=("release_static","matched_static","prior_dynamic","candidate_dynamic")
ARM={"release_static":"static","matched_static":fc.ABLATION,"prior_dynamic":"dynamic","candidate_dynamic":"dynamic"}
DRIVER=Path(__file__).resolve()

def rootset(args):
    return Path(args.reference if args.role=="prior_dynamic" else args.candidate).resolve()

def fork(args,action,role,case=None):
    import copy
    cmd=[sys.executable,str(DRIVER),action,"--candidate",args.candidate,"--reference",args.reference,"--fresh-set",args.fresh_set,"--cap",str(args.cap),"--role",role]
    if case:cmd.extend(["--case",case])
    a=copy.copy(args);a.role=role
    # Capture diagnostic information locally; no model prompts, secrets,
    # labels or private source rows are printed into the parent terminal.
    proc=subprocess.run(cmd,cwd=rootset(a),capture_output=True,text=True)
    if proc.returncode:raise RuntimeError(f"{action}/{role} failed ({proc.returncode}): "+proc.stderr[-280:])
    return json.loads(proc.stdout.strip().splitlines()[-1])

def folderbase(args,role):
    return fc.OUT/("version_reference" if role=="prior_dynamic" else "version_candidate")/args.fresh_set

def lpath(args,role):
    return folderbase(args,role)/"fresh"/args.fresh_set

def condition_lock(args):
    if not Path.cwd().samefile(rootset(args)):
        raise RuntimeError("wrong revision checkout")
    common=fc.OUT.resolve()
    with patch.object(fc,"OUT",folderbase(args,args.role)):
        jobs,dest=fc.lock("fresh","final",args.fresh_set,cumulative_cap=args.cap)
    lock=sc.read(dest/"lock.json")
    return {"outputs":str(common.stat().st_dev)+":"+str(common.stat().st_ino),"conditions_sha":sc.digest(dest/"lock.json"),"cases_sha":lock["cases_sha"],"gold_sha":lock["gold_sha"],"corpus":lock["corpus"],"index_sha":lock["index_sha"],"ontology_sha256":lock["ontology_sha256"],"model":lock["model"],"judge":lock["evaluation_sha"],"case_order":[[t["id"],g["stratum"]] for t,g,_ in jobs]}

def group_dir(args):
    return fc.OUT/"version_comparison"/args.fresh_set

def preregister(args):
    ref=fork(args,"lock","prior_dynamic"); cand=fork(args,"lock","candidate_dynamic")
    for key in ("outputs","cases_sha","gold_sha","corpus","ontology_sha256","index_sha","model","judge","case_order"):
        if cand[key]!=ref[key]:raise ValueError("unmatched versions: "+key)
    grp=defaultdict(list)
    for case,stratum in cand["case_order"]:grp[stratum].append(case)
    schedule=[]
    for group_index,stratum in enumerate(sorted(grp)):
        for i,case in enumerate(sorted(grp[stratum])):
            offset=(i+group_index)%4
            schedule.append([case, [*ROLES[offset:],*ROLES[:offset]]])
    random.Random(sc.SEED).shuffle(schedule)
    manifest={k:cand[k] for k in ("cases_sha","gold_sha","corpus","ontology_sha256","index_sha","model","judge")}
    manifest.update(credit_ceiling=args.cap,roles=list(ROLES),driver_sha=sc.digest(DRIVER),
       lock_sha={r:(ref if r=="prior_dynamic" else cand)["conditions_sha"] for r in ROLES},schedule=schedule,
       primary="Paired candidate minus prior_dynamic final supported required-fact recall on the same 24 fresh questions; stratified task bootstrap (2000). Also compare matched_static and release_static separately. A lower confidence bound at/below zero does not establish superiority.",
       safeguards="Inspect source support, scope/time errors, abstention, cost, latency and complete four-arm coverage. Static remains default unless primary improves with uncertainty and safeguards do not materially regress. Do not inspect intermediate scores or tune the sealed cohort.")
    target=group_dir(args)/"protocol.json"
    if target.exists() and sc.read(target)!=manifest:raise RuntimeError("existing protocol differs")
    if not target.exists():sc.write(target,manifest)
    return manifest

def one(args):
    dc.operator_present()
    m=sc.read(group_dir(args)/"protocol.json")
    gmatch=[r for r in m["schedule"] if r[0]==args.case]
    if len(gmatch)!=1 or args.role not in gmatch[0][1] or args.cap!=m["credit_ceiling"] or sc.digest(DRIVER)!=m["driver_sha"]:
        raise RuntimeError("not the frozen run")
    dest=lpath(args,args.role)
    if sc.digest(dest/"lock.json")!=m["lock_sha"][args.role]:raise RuntimeError("lock changed")
    lock=sc.read(dest/"lock.json")
    for directory,expected in (("finontoli",lock["app_sha"]),("evaluation",lock["evaluation_sha"])):
        for f,sha in expected.items():
            if sc.digest(Path(directory)/f)!=sha:raise RuntimeError("code changed after freeze")
    from dotenv import load_dotenv
    # Load only within process, never copy or print credentials.
    load_dotenv(Path(args.reference)/".env",override=False)
    ts,gold,_,sealed=fc.cases("fresh",args.fresh_set)
    if any(sealed[k]!=lock[k] for k in ("cases_sha","gold_sha")):raise RuntimeError("frozen inputs changed")
    t=next(t for t in ts if t["id"]==args.case)
    with patch.object(dc,"guarded",partial(fc.metered_guard,cumulative_cap=args.cap)):
        result=dc.run_one(t,gold[t["id"]],ARM[args.role],dest)
    return result

def report(args):
    m=sc.read(group_dir(args)/"protocol.json")
    rows=[]; failures={r:0 for r in ROLES}; seeds=0
    for case,roles in m["schedule"]:
        seed_list=[]
        for role in roles:
            out=lpath(args,role)/case/ARM[role]
            if not(out/"metrics.json").exists():
                failures[role]+=1;continue
            row=sc.read(out/"metrics.json")
            rows.append(dict(row,arm=role))
            tr=sc.read(out/"answer.json")["trace"]
            seed_list.append(tr.get("working_graph",{}).get("seed_ids",tr["initial_retrieved_ids"]))
        seeds+=len(seed_list)==4 and all(s==seed_list[0] for s in seed_list)
    if failures!=dict.fromkeys(ROLES,0):
        return {"n":len(rows),"missing":failures,"scope":"partial; no efficacy analysis"}
    summary={"n":len(rows),"seed_order_matches_all_four":seeds,"arms":{},"contrasts":{}}
    tasks,gold,_,_=fc.cases("fresh",args.fresh_set)
    for t in tasks:
        for role in ROLES:
            out=lpath(args,role)/t["id"]/ARM[role]
            answer=sc.read(out/"answer.json")
            j=sc.read(out/"audit.json")["judgment"]
            ids={i for c in answer["atomic_claims"] for i in c.get("evidence_ids",[])}
            n,k=fc.strict_recall(answer,j,gold[t["id"]],fc.old.official_cards(ids),t["input"]["as_of"])
            row=next(v for v in rows if v["arm"]==role and v["case_id"]==t["id"])
            row.update(strict_recall=sc.ratio(n,k),n_strict=n,n_gold=k)
    for r in ROLES:
        rr=[v for v in rows if v["arm"]==r]; counts={k:sum(v[k] or 0 for v in rr) for k in dc.COUNT}
        summary["arms"][r]={"n":len(rr),"macro":{k:sc.mean([v[k] for v in rr]) for k in dc.METRICS},"counts":counts,"strict_macro":sc.mean([v["strict_recall"] for v in rr]),"strict_n":sum(v["n_strict"] for v in rr),"strict_gold":sum(v["n_gold"] for v in rr),"p50":sc.quant([v["latency_s"] for v in rr],.5),"p95":sc.quant([v["latency_s"] for v in rr],.95),"cost":sum(u.get("estimate_usd",0) for v in rr for u in v["usage"])}
    for r in ROLES[:-1]:
        summary["contrasts"][r]=fc.paired(rows,"candidate_dynamic",r)
        summary["contrasts"][r]["strict_recall"]=sc.pair_ci(rows,"candidate_dynamic",r,"strict_recall",reps=2000)
    sc.write(group_dir(args)/"summary.json",summary)
    return summary

def main():
    ap=argparse.ArgumentParser();ap.add_argument("action", choices=["prepare","run","report","lock","one"]);ap.add_argument("--candidate",required=True);ap.add_argument("--reference",required=True);ap.add_argument("--fresh-set",required=True);ap.add_argument("--cap",type=float,required=True);ap.add_argument("--role",choices=ROLES,default="candidate_dynamic");ap.add_argument("--case");ap.add_argument("--workers",type=int,choices=range(1,7),default=4);args=ap.parse_args()
    if args.action=="lock":print(json.dumps(condition_lock(args)));return
    if args.action=="one":print(json.dumps(one(args)));return
    if args.action=="report":print(json.dumps(report(args)));return
    m=preregister(args)
    if args.action=="prepare":print("Sealed",len(m["schedule"]),"questions ×",len(ROLES),"conditions; no model calls.");return
    dc.operator_present()
    halted=threading.Event()
    def run_case(row):
        case,roles=row
        for role in roles:
            if halted.is_set():return
            try:
                dc.operator_present()
                status=fork(args,"one",role,case)
                print(role,status,flush=True)
                if status not in {"scored","cached"}:raise RuntimeError("incomplete versioned run; stop")
            except BaseException:
                halted.set()
                raise
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        list(executor.map(run_case,m["schedule"]))
    print("Completed results:",report(args)["n"])

if __name__=="__main__":main()

