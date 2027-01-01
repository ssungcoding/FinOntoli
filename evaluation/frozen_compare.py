"""Version-paired, four-arm evaluation using the project's original guarded runner.

Does not generate data or renew an operator lease. Source rows, judgments,
outputs and the manifest remain private. Both revisions use the SAME ledger.
"""
import argparse, concurrent.futures, json, random, subprocess, sys, threading, importlib.util, re, math
from collections import Counter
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
HELPER=DRIVER.with_name("common_seed.py")
_spec=importlib.util.spec_from_file_location("finontoli_common_seed", HELPER)
seed=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seed)
_original_cases=fc.cases

def cases(dataset,fresh_set=None):
    if dataset!="fresh" or fresh_set!="macb":
        return _original_cases(dataset,fresh_set)
    private=fc.PRIVATE.with_name(fc.PRIVATE.name+"_macb")
    if sc.digest(private/"manifest.json")!="0cee6d9c1f565161970f25714794cefde5174d14be17dcfd8b32a81892a7b8f4":raise RuntimeError("independent source seal mismatch")
    tasks=sc.read(private/"cases.json"); gold=sc.read(private/"gold.json"); manifest=sc.read(private/"manifest.json")
    tid=[t["id"] for t in tasks]; gid=[g["id"] for g in gold]
    if (sc.digest(private/"cases.json")!=manifest["cases_sha"] or
        sc.digest(private/"gold.json")!=manifest["gold_sha"] or
        len(tid)!=18 or len(set(tid))!=18 or len(gid)!=18 or len(set(gid))!=18 or set(tid)!=set(gid) or
        Counter(g["stratum"] for g in gold)!=Counter(N=6,R=6,U=6) or
        any(t["input"].get("mode","new") not in {"new","redesign"} for t in tasks)):
        raise RuntimeError("macb sealed inputs or cohort design changed")
    if "n_pairs" in manifest and manifest["n_pairs"]!=18:
        raise RuntimeError("macb declared cohort size mismatch")
    prior=[*fc.old.objects()[0], *sc.read(fc.PRIVATE/"cases.json")]
    for prev in fc.PRIVATE.parent.glob(fc.PRIVATE.name+"_*/manifest.json"):
        if prev.parent!=private:prior.extend(sc.read(prev.parent/"cases.json"))
    normalize=lambda need:re.sub(r"\s+","",need).casefold()
    requests={normalize(t["input"]["need"]) for t in tasks}
    if len(requests)!=18 or requests & {normalize(t["input"]["need"]) for t in prior}:
        raise RuntimeError("repeated questions leaked into macb evaluation")
    return tasks,{g["id"]:g for g in gold},"fresh",manifest
fc.cases=cases

def helper_lock():
    from finontoli import corpus
    return {"driver_sha":sc.digest(DRIVER),"seed_helper_sha":sc.digest(HELPER),"legal_record_source_sha":sc.digest(corpus.view_dir()/"sem_legal_provisions.csv")}

def seed_folder(args):
    return group_dir(args)/"common_seeds"

def receipt_path(args):
    return group_dir(args)/"seed_receipt.json"

def check_protocol(args):
    m=sc.read(group_dir(args)/"protocol.json")
    if args.cap!=m["credit_ceiling"] or any(m[k]!=v for k,v in helper_lock().items()):
        raise RuntimeError("not the frozen common-seed protocol")
    return m

def check_receipt(args,m):
    p=receipt_path(args)
    if not p.is_file() or not m.get("seed_manifest_sha"):
        raise RuntimeError("common seed seal not pinned; no arm runs allowed")
    r=sc.read(p)
    if (r!={"protocol_sha":sc.digest(group_dir(args)/"protocol.json"),
           "seed_manifest_sha":m["seed_manifest_sha"],"n":len(m["schedule"])}
        or sc.digest(seed_folder(args)/"manifest.json")!=m["seed_manifest_sha"]):
        raise RuntimeError("common seed receipt changed")
    return r["seed_manifest_sha"]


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
    return fc.OUT/("version_reference" if role=="prior_dynamic" else "version_candidate")/(args.fresh_set+"_r2")

def lpath(args,role):
    return folderbase(args,role)/"fresh"/args.fresh_set

def condition_lock(args):
    if not Path.cwd().samefile(rootset(args)):
        raise RuntimeError("wrong revision checkout")
    common=fc.OUT.resolve()
    with patch.object(fc,"OUT",folderbase(args,args.role)):
        jobs,dest=fc.lock("fresh","final",args.fresh_set,cumulative_cap=args.cap)
    lock=sc.read(dest/"lock.json")
    return {**helper_lock(),"outputs":str(common.stat().st_dev)+":"+str(common.stat().st_ino),"conditions_sha":sc.digest(dest/"lock.json"),"cases_sha":lock["cases_sha"],"gold_sha":lock["gold_sha"],"corpus":lock["corpus"],"index_sha":lock["index_sha"],"ontology_sha256":lock["ontology_sha256"],"model":lock["model"],"judge":lock["evaluation_sha"],"case_order":[[t["id"],g["stratum"]] for t,g,_ in jobs]}

def group_dir(args):
    return fc.OUT/"version_comparison"/(args.fresh_set+"_r2")

def preregister(args):
    ref=fork(args,"lock","prior_dynamic"); cand=fork(args,"lock","candidate_dynamic")
    for key in ("outputs","cases_sha","gold_sha","corpus","ontology_sha256","index_sha","model","judge","case_order","driver_sha","seed_helper_sha","legal_record_source_sha"):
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
    manifest.update(credit_ceiling=args.cap,roles=list(ROLES),**helper_lock(),
       lock_sha={r:(ref if r=="prior_dynamic" else cand)["conditions_sha"] for r in ROLES},schedule=schedule,
       primary="Paired candidate minus prior_dynamic final supported required-fact recall on the same 18 fresh questions; stratified task bootstrap (2000). Also compare matched_static and release_static separately. A lower confidence bound at/below zero does not establish superiority.",
       safeguards="Inspect source support, scope/time errors, abstention, cost, latency and complete four-arm coverage. Static remains default unless primary improves with uncertainty and safeguards do not materially regress. Do not inspect intermediate scores or tune the sealed cohort.",
       seed_plan="One authentic graph retrieval per consult question, same ordered top-10 across all four arms, next three ranks only to matched-static. Common seed generation cost/time reported separately; all later real retrieval, planning and verification unchanged.")
    target=group_dir(args)/"protocol.json"
    if target.exists():
        prev=sc.read(target)
        if {k:v for k,v in prev.items() if k!="seed_manifest_sha"}!=manifest:raise RuntimeError("existing protocol differs")
        return prev
    sc.write(target,manifest)
    return manifest

def checked_case(args):
    if not Path.cwd().samefile(rootset(args)):raise RuntimeError("wrong revision checkout")
    m=check_protocol(args)
    if args.case and not any(case==args.case and args.role in roles for case,roles in m["schedule"]):
        raise RuntimeError("case or role not scheduled")
    dest=lpath(args,args.role)
    if sc.digest(dest/"lock.json")!=m["lock_sha"][args.role]:raise RuntimeError("lock changed")
    lock=sc.read(dest/"lock.json")
    for directory,expected in (("finontoli",lock["app_sha"]),("evaluation",lock["evaluation_sha"])):
        for f,sha in expected.items():
            if sc.digest(Path(directory)/f)!=sha:raise RuntimeError("code changed after freeze")
    ts,gold,_,sealed=fc.cases("fresh",args.fresh_set)
    if any(sealed[k]!=lock[k] or sealed[k]!=m[k] for k in ("cases_sha","gold_sha")):
        raise RuntimeError("frozen inputs changed")
    if args.case and sum(t["id"]==args.case for t in ts)!=1:raise RuntimeError("case not found")
    if {t["id"] for t in ts}!={case for case,_ in m["schedule"]}:raise RuntimeError("frozen schedule has changed")
    return m, dest, ts, gold

def seed_one(args):
    dc.operator_present()
    if args.role!="candidate_dynamic" or not args.case:raise RuntimeError("seed generation requires candidate case")
    m,_,ts,_=checked_case(args)
    if m.get("seed_manifest_sha") or receipt_path(args).exists():
        raise RuntimeError("seed set already sealed")
    from dotenv import load_dotenv
    load_dotenv(Path(args.reference)/".env",override=False)
    seed.generate_seed(next(t for t in ts if t["id"]==args.case),seed_folder(args),m,args.cap)
    return "generated"

def seal(args):
    dc.operator_present()
    if args.role!="candidate_dynamic" or args.case:raise RuntimeError("seed seal requires candidate root")
    m,_,ts,_=checked_case(args)
    if m.get("seed_manifest_sha") or receipt_path(args).exists():
        return {"n":len(ts),"seed_manifest_sha":check_receipt(args,m)}
    ids=[case for case,_ in m["schedule"]]
    digest=seed.seal_seeds(seed_folder(args),m,ids)
    # Validate all requests against sealed files, including cases that were
    # generated in a previous interrupted session, before allowing arms.
    for t in ts:seed.load_seed(t,seed_folder(args),m,digest)
    m["seed_manifest_sha"]=digest
    sc.write(group_dir(args)/"protocol.json",m)
    sc.write(receipt_path(args),{"protocol_sha":sc.digest(group_dir(args)/"protocol.json"),
                                "seed_manifest_sha":digest,"n":len(ids)})
    return {"n":len(ids),"seed_manifest_sha":digest}

def one(args):
    dc.operator_present()
    m,dest,ts,gold=checked_case(args)
    digest=check_receipt(args,m)
    if not args.case:raise RuntimeError("one requires case")
    from dotenv import load_dotenv
    load_dotenv(Path(args.reference)/".env",override=False)
    from finontoli import workflow
    t=next(t for t in ts if t["id"]==args.case)
    common=seed.load_seed(t,seed_folder(args),m,digest)
    original=workflow.run_workflow
    def replay_workflow(*aa,**kk):
        with seed.replay(common,mode=ARM[args.role]):
            result=original(*aa,**kk)
        seed.verify_answer(common,result)
        return result
    with patch.object(dc,"guarded",partial(fc.metered_guard,cumulative_cap=args.cap)), patch.object(workflow,"run_workflow",replay_workflow):
        result=dc.run_one(t,gold[t["id"]],ARM[args.role],dest)
    if result in {"scored","cached"}:
        seed.verify_answer(common,sc.read(dest/args.case/ARM[args.role]/"answer.json"))
    return result

def report(args):
    m=check_protocol(args)
    digest=check_receipt(args,m)
    # No efficacy inspection while any condition is incomplete.
    failures={r:0 for r in ROLES}
    for case,roles in m["schedule"]:
        for role in roles:
            p=lpath(args,role)/case/ARM[role]
            if not all((p/f).is_file() for f in ("metrics.json","answer.json","audit.json")):
                failures[role]+=1
    if any(failures.values()):
        return {"n":len(m["schedule"])*len(ROLES)-sum(failures.values()),"missing":failures,
                "scope":"partial; no efficacy analysis"}
    tasks,gold,_,_=fc.cases("fresh",args.fresh_set)
    shared=[]
    # First hard-check every arm against the actual immutable seed, not peers.
    for t in tasks:
        common=seed.load_seed(t,seed_folder(args),m,digest)
        shared.append(seed.shared_usage(common))
        for role in ROLES:
            seed.verify_answer(common,sc.read(lpath(args,role)/t["id"]/ARM[role]/"answer.json"))
    rows=[]
    for case,roles in m["schedule"]:
        for role in roles:
            row=sc.read(lpath(args,role)/case/ARM[role]/"metrics.json")
            rows.append(dict(row,arm=role))
    summary={"n":len(rows),"seed_order_matches_all_four":len(tasks),"arms":{},"contrasts":{},
             "shared_seed":{"n":len(shared),"total_retrieval_s":sum(v["retrieval_seconds"] for v in shared),
                            "p50_s":sc.quant([v["retrieval_seconds"] for v in shared],.5),
                            "p95_s":sc.quant([v["retrieval_seconds"] for v in shared],.95),
                            "embedding_tokens":sum(v["embedding_tokens"] for v in shared),
                            "cost_usd":sum(v["cost_usd"] for v in shared),
                            "accounting":"Common initial retrieval paid once per case; excluded from all arm latencies and API usage."}}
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
    ap=argparse.ArgumentParser();ap.add_argument("action", choices=["prepare","seeds","seed","seal","run","report","lock","one"]);ap.add_argument("--candidate",required=True);ap.add_argument("--reference",required=True);ap.add_argument("--fresh-set",required=True);ap.add_argument("--cap",type=float,required=True);ap.add_argument("--role",choices=ROLES,default="candidate_dynamic");ap.add_argument("--case");ap.add_argument("--workers",type=int,choices=range(1,7),default=4);args=ap.parse_args()
    if args.fresh_set!="macb":raise RuntimeError("standalone driver only supports macb")
    if not math.isfinite(args.cap) or args.cap<=0:raise RuntimeError("invalid shared ceiling")
    if args.action=="lock":print(json.dumps(condition_lock(args)));return
    if args.action=="seed":print(json.dumps(seed_one(args)));return
    if args.action=="seal":print(json.dumps(seal(args)));return
    if args.action=="one":print(json.dumps(one(args)));return
    if args.action=="report":
        if not Path.cwd().samefile(Path(args.candidate)):raise RuntimeError("report must run in candidate checkout")
        print(json.dumps(report(args)));return
    m=preregister(args)
    if args.action=="prepare":print("Sealed",len(m["schedule"]),"questions ×",len(ROLES),"conditions; no model calls.");return
    dc.operator_present()
    if args.action=="seeds":
        if m.get("seed_manifest_sha"):
            print("Seed set already sealed:",check_receipt(args,m));return
        for case,_ in m["schedule"]:
            dc.operator_present()
            state=fork(args,"seed","candidate_dynamic",case)
            if state!="generated":raise RuntimeError("seed generation incomplete")
        print("Sealed common seeds:",fork(args,"seal","candidate_dynamic")["n"]);return
    check_receipt(args,m)
    if not Path.cwd().samefile(Path(args.candidate)):raise RuntimeError("run must use candidate checkout")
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

