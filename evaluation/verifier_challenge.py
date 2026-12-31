"""Verifier regression on frozen real drafts and controlled mutations (NOT the original 30×4 benchmark).
All case definitions, prompts, financial facts, and outcomes are under ignored outputs/verifier_v2/.
"""
from __future__ import annotations
import argparse,copy,hashlib,json,os,re,sqlite3,subprocess,sys,time,types
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from .scoring import read,write,digest,ratio,usd
ROOT=Path(__file__).resolve().parents[1]; E=ROOT/"outputs/verifier_v2"; V1_COMMIT="65d02d0"; FROZEN=ROOT/"outputs/evaluation"
def git_module(name,commit=V1_COMMIT):
    """Use git's actual previous implementation, not a deliberately weakened reproduction."""
    rel="finontoli/"+name+".py"
    source=subprocess.check_output(["git","show",commit+":"+rel],cwd=ROOT,stderr=subprocess.DEVNULL).decode()
    m=types.ModuleType("finontoli.frozen_"+name);m.__package__="finontoli";m.__file__=str(ROOT/rel);exec(compile(source,m.__file__,"exec"),m.__dict__)
    return m
def v1():
    v=git_module("workflow")
    v.planner=git_module("planner")
    return v
def source(ids):
    from .run import official_cards
    return official_cards(set(ids))
def target_at(d,path):
    s=path.split(".")
    for k in s[:-1]:d=d[k]
    return d,s[-1]
def construct(recipe):
    r=read(FROZEN/"heldout"/(recipe["record"]+".answer.json"))
    result=copy.deepcopy(r["answer"]);case=next(t for t in read(FROZEN/"cases.json") if t["id"]==r["case_id"]);req=copy.deepcopy(case["input"])
    if "claim" in recipe:
        claim=next(x for x in result["atomic_claims"] if x["id"]==recipe["claim"])
        if claim["kind"]!="fact":raise ValueError("not a real frozen fact")
        ids=claim["evidence_ids"];result["atomic_claims"]=[claim]
        result["evidence_cards"]=[c for c in result["evidence_cards"] if c["id"] in ids]
        display=result["evidence_cards"][0]
    else:
        claim=None;display=None
    ids={c["id"] for c in result.get("evidence_cards",[])}
    ids.update(x for c in result["atomic_claims"] for x in c.get("evidence_ids",[]))
    ids.update(m[1] for m in recipe["mutation"] if m[0] in ("add_card","tamper_display"))
    cards=source(ids)
    if set(cards)!=ids:raise ValueError("frozen ID not in trusted card DB")
    box={"claim":claim,"request":req,"result":result,"result_display":display}
    for action,*args in recipe["mutation"]:
        if action=="add_card":
            if args[0] not in {c["id"] for c in result["evidence_cards"]}:result["evidence_cards"].append(copy.deepcopy(cards[args[0]]))
        elif action=="tamper_display":
            c=next(c for c in result["evidence_cards"] if c["id"]==args[0]);c["values"][args[1]]=args[2]
        else:
            dest,k=target_at(box,args[0])
            if action=="set":dest[k]=args[1]
            elif action=="replace":
                if args[1] not in dest[k]:raise ValueError("mutation did not touch source: "+recipe["id"])
                dest[k]=dest[k].replace(args[1],args[2])
            else:raise ValueError("unknown action")
    return req,result,cards
def prefreeze():
    q=read(E/"challenge_recipe.json");target=E/"challenge_lock.json"
    if q["baseline_commit"]!=V1_COMMIT:raise ValueError("baseline changed")
    records={}
    for a in q["structured"]+q["live"]:
        req,r,src=construct(a)
        records[a["id"]]=dict(input_sha=hashlib.sha256(json.dumps([req,r,src],sort_keys=True,ensure_ascii=False).encode()).hexdigest(),answer_sha=digest(FROZEN/"heldout"/(a["record"]+".answer.json")),mutation=bool(a["mutation"]))
    if not (len(q["structured"])>=20 and len(q["live"])==3):raise ValueError("bad challenge denominator")
    lock={"schema_version":1,"recipe_sha":digest(E/"challenge_recipe.json"),"records":records,"n_structured":len(q["structured"]),"n_live_pairs":len(q["live"]),"baseline":V1_COMMIT,"frozen_summary_sha":digest(FROZEN/"results/summary.json"),"frozen_unit_audit_sha":digest(FROZEN/"results/summary_unit_audit.json"),"authoring":"fixed pre-labelled controls + synthetic mutations based on genuine previously observed outputs; NOT heldout"}
    if target.exists():
        if read(target)!=lock:raise ValueError("challenge already fixed and does not match source")
    else:write(target,lock)
    print("frozen",len(q["structured"]),"structured cases and",len(q["live"]),"paired live drafts")
def verify_lock():
    if not (E/"challenge_lock.json").exists():raise RuntimeError("pre-freeze labels before testing")
    prefreeze()
def classification(rows):
    r=Counter((x["gold"],x["prediction"]) for x in rows)
    tp=r["flag","flag"];fn=r["flag","retain"];tn=r["retain","retain"];fp=r["retain","flag"]
    return dict(n=len(rows),malicious_or_erroneous=tp+fn,valid=tn+fp,detected=tp,missed=fn,retained=tn,false_positive=fp,detection_rate=ratio(tp,tp+fn),retention_rate=ratio(tn,tn+fp),false_positive_rate=ratio(fp,tn+fp))
def freeze_branches():
    q=E/"branch_recipe.json";target=E/"branch_lock.json";current={"recipe_sha":digest(q),"challenge_sha":digest(E/"challenge_lock.json"),"n":len(read(q)["branches"]),"n_live_calls":0}
    if target.exists() and read(target)!=current:raise ValueError("branch fixture changed")
    elif not target.exists():write(target,current)
    print("sealed",current["n"],"branch fixtures (mock/offline only)")
def offline_baseline():
    verify_lock();old=v1();recipe=read(E/"challenge_recipe.json");rows=[]
    for x in recipe["structured"]:
        req,r,src=construct(x)
        begin=time.monotonic();actual,issues,removed=old.verify_claims(r,src,req);secs=time.monotonic()-begin
        verdict="retain" if any(c["kind"]=="fact" and c["id"]==x["claim"] for c in actual) else "flag"
        rows.append({"id":x["id"],"gold":x["gold"],"prediction":verdict,"category":x.get("category","valid"),"latency_s":secs,"issues":len(issues)})
    return {"counts":classification(rows),"rows":rows}
def offline_v2():
    verify_lock()
    from finontoli import verifier,retrieval,corpus
    begin=time.monotonic();graph=retrieval.graph_data(str(corpus.ONTOLOGY),corpus.ONTOLOGY.stat().st_mtime_ns);load_seconds=time.monotonic()-begin
    rows=[]
    for x in read(E/"challenge_recipe.json")["structured"]:
        req,r,src=construct(x);start=time.monotonic();ledger=verifier.bind_claims(verifier.structured_ledger(r),src,req,graph);secs=time.monotonic()-start
        z=[q for q in ledger if q["source_claim_id"]==x["claim"]]
        verdict="retain" if len(z)==1 and z[0]["status"]=="supported" else "flag"
        rows.append({"id":x["id"],"gold":x["gold"],"prediction":verdict,"category":x.get("category","valid"),"latency_s":secs,"statuses":[q["status"] for q in z],"reasons":sorted({k for q in z for k in q["reason_codes"]}),"graph":[q["graph_status"] for q in z]})
    return {"counts":classification(rows),"graph_cold_seconds":load_seconds,"rows":rows}
def offline2(output="v2_structured.json"):
    z=offline_v2();write(E/output,z);print(z["counts"]);print("unexpected",[(r["id"],r["reasons"]) for r in z["rows"] if r["gold"]!=r["prediction"]])
def offline0():
    z=offline_baseline();write(E/"v1_structured.json",z);print(z["counts"])
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=["freeze","baseline","structured","postfix"]);args=ap.parse_args()
    if args.action=="freeze":prefreeze();freeze_branches()
    elif args.action=="baseline":offline0()
    elif args.action=="structured":offline2()
    else:offline2("postfix_structured.json")
