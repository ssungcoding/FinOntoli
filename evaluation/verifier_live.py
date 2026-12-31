"""At most 9 real API requests across three paired frozen drafts; not a benchmark rerun.
Use FINONTOLI_VERIFIER_LEASE to prevent requests when the Mac operator disconnects.
"""
import argparse,copy,hashlib,json,os,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from . import verifier_challenge as ch
from .scoring import read,write,digest,usd
ROOT=ch.ROOT; E=ch.E; CAP=9
LOCK=E/"live_lock.json"; JOURNAL=E/"live_usage.json"
def setup():
    ch.verify_lock()
    file=E/"live_checks.json";spec={"challenge_sha":digest(E/"challenge_lock.json"),"criteria_sha":digest(file),"max_attempts":CAP,"mode":"one v1 semantic call + two v2 extraction/adjudication max per draft; no new generator calls; no iterations or repair generation","baseline":ch.V1_COMMIT,"v2_code":{k:digest(ROOT/"finontoli"/k) for k in ("workflow.py","verifier.py","planner.py","retrieval.py")}}
    if LOCK.exists():
        if read(LOCK)!=spec:raise RuntimeError("live code/frozen test changed; no new calls permitted")
    else:write(LOCK,spec)
def lease():
    p=Path(os.environ.get("FINONTOLI_VERIFIER_LEASE",""))
    if not p.is_file() or time.time()-p.stat().st_mtime>25:raise RuntimeError("Mac operator lease expired")
def guard(orig,case,version,allowed):
    begin_count=len(read(JOURNAL)) if JOURNAL.exists() else 0
    class Proxy:
        def __init__(self,target): self.target=target
        def create(self,**kw):
            lease();ledger=read(JOURNAL) if JOURNAL.exists() else []
            if len(ledger)>=CAP or len(ledger)-begin_count>=allowed:raise RuntimeError("authorized cap reached")
            entry={"case":case,"version":version,"ordinal":len(ledger)+1,"input_tokens":None,"output_tokens":None,"model":kw.get("model"),"status":"attempting","endpoint_schema":kw.get("text",{}).get("format",{}).get("name",""),"started":time.time()}
            ledger.append(entry);write(JOURNAL,ledger)
            start=time.monotonic()
            try:r=self.target.create(**kw)
            except Exception as e:
                entry["status"]="error:"+type(e).__name__;entry["elapsed_s"]=time.monotonic()-start;write(JOURNAL,ledger);raise
            entry.update(status=str(r.status),model=r.model,input_tokens=int(r.usage.input_tokens),output_tokens=int(r.usage.output_tokens),elapsed_s=time.monotonic()-start)
            write(JOURNAL,ledger);return r
    def client():
        lease()
        cli=orig().with_options(max_retries=0)
        return SimpleNamespace(responses=Proxy(cli.responses))
    return client
def old_run(old,r,req,cards):
    # Use the exact old LangGraph graph, injecting the existing draft instead of regenerating it.
    with patch.object(old.service,"plan",return_value=copy.deepcopy(r)),patch.object(old,"read_cards",side_effect=lambda ids:{i:cards[i] for i in ids if i in cards}):
        return old.run_workflow(req,r.get("arm","O-R1"),config={"trace_metrics":False})
def checked_sections(p):
    if "verification" not in p:return set()
    issues=p["verification"].get("issues",[])
    return {x.get("section") for x in issues if isinstance(x,dict)}
def plan_visible(p,section):
    if section=="source_display":return json.dumps(p.get("evidence_cards",[]),ensure_ascii=False)
    if section=="limitations":return " ".join(p.get("limitations",[]))
    if section=="experiment":return json.dumps(p.get(section,{}),ensure_ascii=False)
    return str(p.get(section,""))
def retention(before,after,ids):
    expected=[c for c in before.get("atomic_claims",[]) if c.get("id") in ids and c.get("kind")=="fact"]
    actual=[c for c in after.get("atomic_claims",[]) if c.get("kind")=="fact"]
    # The verified field and source evidence must be preserved exactly; ID may be re-assigned.
    keys=("field","value","unit","measured_subject","scope","period")
    matched=sum(any(all(a.get(k)==b.get(k) for k in keys) and a.get("evidence_ids")==b.get("evidence_ids") for a in actual) for b in expected)
    return matched,len(expected)
def summarize():
    q=read(E/"challenge_recipe.json");criteria={r["id"]:r for r in read(E/"live_checks.json")["case_checks"]};usage=read(JOURNAL) if JOURNAL.exists() else [];rows=[]
    for case in q["live"]:
        req,before,cards=ch.construct(case)
        for ver in ("v1","v2"):
            p=E/"live"/(case["id"]+"_"+ver+".json")
            if not p.exists():continue
            data=read(p);out=data.get("answer")
            if not out:rows.append({"case":case["id"],"version":ver,"status":"execution_error","error_type":data.get("error_type")});continue
            sections=checked_sections(out);matched,den=retention(before,out,case["gold_retained"]);checks=criteria[case["id"]]
            leakage=[s for s,v in checks["invalid_substrings"] if v in plan_visible(out,s)]
            clean=sum(v in plan_visible(out,"summary") for v in checks["clean_substrings"])
            expected=set(case.get("gold_sections",[]))
            j=[u for u in usage if u["case"]==case["id"] and u["version"]==ver]
            rows.append({"case":case["id"],"version":ver,"decision":out.get("decision"),"verifier_status":out.get("verification",{}).get("status"),"expected_violation_sections":len(expected),"detected_expected_sections":len(expected&sections),"remaining_exact_bad_strings":len(leakage),"bad_string_sections":leakage,"preserved_clean_fact_count":matched,"preservation_denominator":den,"clean_summary_substrings_retained":clean,"clean_summary_substrings_n":len(checks["clean_substrings"]),"actual_model_requests":len(j),"actual_API_success":sum(i["status"]=="completed" for i in j),"input_tokens":sum(i["input_tokens"] or 0 for i in j),"output_tokens":sum(i["output_tokens"] or 0 for i in j),"verifier_elapsed_s":sum(i.get("elapsed_s",0) for i in j),"fixed_draft_workflow_elapsed_s":data.get("seconds"),"graph_trace":[e.get("node") for e in out.get("workflow_trace",[])],"reported_issues":[{k:x.get(k) for k in ("section","reason_code")} for x in out.get("verification",{}).get("issues",[]) if isinstance(x,dict)]})
    out={"n_drafts":3,"n_versions":2,"n_model_requests":len(usage),"n_completed_API_responses":sum(x["status"]=="completed" for x in usage),"total_input_tokens":sum(x["input_tokens"] or 0 for x in usage),"total_output_tokens":sum(x["output_tokens"] or 0 for x in usage),"usd_list_estimate":sum(usd(x["input_tokens"] or 0,x["output_tokens"] or 0) for x in usage),"rows":rows,"n_successful_outputs":sum("decision" in row for row in rows),"notes":["Paired reused drafts (one genuine clean control, two intentionally contaminated). Both engines receive same request and card corpus, not gold.","Exact bad substring absence measures textual sanitization only; inspect paraphrases and false positives separately before claiming semantic safety.","No additional LLM grading; automated comparison only. No independent holdout, efficacy, or human-rating claim. v2 loops disabled in this controlled live audit; separately tested offline."]}
    write(E/"live_summary.json",out);print("requests",out["n_model_requests"],"outputs",out["n_successful_outputs"],"price",out["usd_list_estimate"])
def run_live():
    setup()
    from finontoli import workflow,retrieval
    old=ch.v1();recipe=read(E/"challenge_recipe.json");orig=retrieval.get_client
    for a in recipe["live"]:
        req,r,src=ch.construct(a)
        for ver in ("v1","v2"):
            p=E/"live"/(a["id"]+"_"+ver+".json")
            if p.exists():continue
            lease();start=time.monotonic()
            try:
                with patch.object(retrieval,"get_client",guard(orig,a["id"],ver,1 if ver=="v1" else 2)):
                    if ver=="v1":answer=old_run(old,r,req,src)
                    else:answer=workflow.verify_existing(copy.deepcopy(r),req,config={"trace_metrics":False,"max_iterations":0})
                write(p,{"case":a["id"],"version":ver,"answer":answer,"seconds":time.monotonic()-start})
                print(a["id"],ver,answer.get("verification",{}).get("status"),flush=True)
            except Exception as ex:
                write(p,{"case":a["id"],"version":ver,"error_type":type(ex).__name__,"seconds":time.monotonic()-start})
                print(a["id"],ver,"error",type(ex).__name__,flush=True)
    summarize()
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=["run","summarize"]);a=ap.parse_args()
    if a.action=="run":run_live()
    else:summarize()
