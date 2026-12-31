"""One post-fix live clean-control canary, on the exact same locked draft. No previous result overwritten."""
import argparse,copy,time
from unittest.mock import patch
from . import verifier_challenge as ch,verifier_live as live
from .scoring import read,write,digest,usd
E=ch.E
def run():
    from finontoli import workflow,retrieval
    ch.verify_lock();p=E/"postfix_clean_control.json";lock=E/"postfix_lock.json"
    if p.exists() or lock.exists():raise RuntimeError("one post-fix run only; prior evidence retained")
    recipe=next(a for a in read(E/"challenge_recipe.json")["live"] if a["id"]=="L01")
    req,r,src=ch.construct(recipe)
    write(lock,{"original_paired_lock_sha":digest(E/"live_lock.json"),"challenge_sha":digest(E/"challenge_lock.json"),"v2_new":{k:digest(ch.ROOT/"finontoli"/k) for k in ("workflow.py","verifier.py","planner.py","retrieval.py")},"max_attempts":2,"replication":"single already-seen clean-control canary after fix, no generalization"})
    live.CAP=2;live.JOURNAL=E/"postfix_usage.json";start=time.monotonic();orig=retrieval.get_client
    try:
        with patch.object(retrieval,"get_client",live.guard(orig,recipe["id"],"v2_postfix",2)):
            a=workflow.verify_existing(copy.deepcopy(r),req,config={"trace_metrics":False,"max_iterations":0})
        used=read(live.JOURNAL) if live.JOURNAL.exists() else []
        n,d=live.retention(r,a,recipe["gold_retained"])
        metrics={"n_retained_facts":n,"n_gold_facts":d,"decision":a["decision"],"verifier_status":a["verification"]["status"],"n_actual_attempts":len(used),"n_completed":sum(x["status"]=="completed" for x in used),"input_tokens":sum(x["input_tokens"] or 0 for x in used),"output_tokens":sum(x["output_tokens"] or 0 for x in used),"estimated_USD":sum(usd(x["input_tokens"] or 0,x["output_tokens"] or 0) for x in used),"total_seconds":time.monotonic()-start,"final_reverified":a["verification"].get("final_reverified"),"issue_codes":sorted({k for x in a["verification"].get("issues",[]) for k in x.get("reason_codes",[])})}
        write(p,{"answer":a,"metrics":metrics});print({**metrics})
    except Exception as ex:
        write(p,{"error_type":type(ex).__name__,"seconds":time.monotonic()-start});print("postfix error",type(ex).__name__);raise
if __name__=="__main__":run()
