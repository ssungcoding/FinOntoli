"""Correct invalid development-set audits only; this module never invokes the planner."""
import argparse,json,shutil
from concurrent.futures import ThreadPoolExecutor
from .run import E,objects,official_cards,paths,supervise,tasks_done_cost,now
from .scoring import read,write,score,digest
def repair():
    supervise()
    from .judge import judge
    tasks,golds=objects();td={t["id"]:t for t in tasks if t["split"]=="pilot"};folder=E/"pilot";archive=E/"pilot_audit_calibration";archive.mkdir(parents=True,exist_ok=True)
    # Strict first scorer rejected valid fact assessments if the judge also labelled explicit non-facts.
    # Drop only known hypothesis/missing IDs, never add, infer, or edit any factual verdict.
    for err in sorted(folder.glob("*.error.json")):
        e=read(err)
        if e["phase"]!="score":continue
        task=td[e["case_id"]];aid,jid,mid,eid=paths(task,e["arm"]);a=read(aid);jj=read(jid);j=jj["judgment"]
        claims=a["answer"]["atomic_claims"];facts={c["id"] for c in claims if c["kind"]=="fact"};others={c["id"] for c in claims if c["kind"]!="fact"}
        seen=[r["claim_id"] for r in j["facts"]]
        if not (facts<=set(seen)<=facts|others) or len(set(seen))!=len(seen):continue
        shutil.copyfile(jid,archive/jid.name);j["facts"]=[r for r in j["facts"] if r["claim_id"] in facts]
        cs=official_cards({k for c in claims for k in c["evidence_ids"]})
        metrics=score({**a,**jj},golds[task["id"]],task,cs);metrics["n_query_embedding_tokens"]=a["answer"]["telemetry"]["tokens"].get("query_embedding_input",0)
        jj["canonicalization"]="removed only IDs explicitly typed hypothesis/missing in output";write(jid,jj);write(mid,metrics);eid.rename(archive/(eid.name+".canonicalized"));print(task["id"],e["arm"],"canonicalized; no API call")
    errors=sorted(folder.glob("*.error.json"))
    started=len(list(archive.glob("*.attempt.json")))
    if started+len(errors)>6:raise RuntimeError("more than six invalid pilot judgments: new approval required")
    def work(error):
        e=read(error);task=td[e["case_id"]];g=golds[e["case_id"]];arm=e["arm"];aid,jid,mid,eid=paths(task,arm)
        if e["phase"] not in {"judge","score"} or not aid.is_file():raise RuntimeError("pilot completion cannot be fabricated")
        a=read(aid);source={cid for c in a["answer"]["atomic_claims"] for cid in c.get("evidence_ids",[])};official=official_cards(source)
        tag=task["id"]+"__"+arm
        if eid.exists():shutil.copyfile(eid,archive/eid.name)
        if jid.exists():shutil.copyfile(jid,archive/jid.name)
        write(archive/(tag+".attempt.json"),{"case_id":task["id"],"arm":arm,"start":now(),"original_answer_sha256":digest(aid),"judge_sha256":digest(__import__("pathlib").Path(__file__).with_name("judge.py")),"reason":e["phase"]+"_invalid","original_answer_reused":True})
        j,u=judge(task,g,a["answer"],official);out={"version":a["version"],"judgment":j,"judge_usage":u,"calibration_version":"typed-ids-4500"};write(jid,out)
        metrics=score({**a,**out},g,task,official);metrics["n_query_embedding_tokens"]=a["answer"]["telemetry"]["tokens"].get("query_embedding_input",0);write(mid,metrics)
        eid.rename(archive/(tag+".original-error.json"));print(tag,"re-scored",u["input_tokens"],u["output_tokens"],flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(work,errors))
    print("Completed corrected judgments:",len(errors),"; no new plans")
if __name__=="__main__":repair()
