"""Task-level scoring. A valid reference alone is not evidence of entailment."""
import hashlib
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

ARMS=("B1-R0","B1-R1","O-R0","O-R1")
SEED=62027
RATES={"input":0.10,"output":0.50}
def usd(i,o): return (i*RATES["input"]+o*RATES["output"])/1_000_000
def ratio(n,d): return n/d if d else None
def mean(x):
    v=[i for i in x if i is not None]
    return statistics.mean(v) if v else None
def quant(x,p):
    if not x:return None
    s=sorted(x);z=(len(s)-1)*p;i=int(z);return s[i]+(s[min(i+1,len(s)-1)]-s[i])*(z-i)
def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for z in iter(lambda:f.read(2**20),b""):h.update(z)
    return h.hexdigest()
def read(p):return json.loads(p.read_text(encoding="utf-8"))
def write(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+".tmp");tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8");tmp.chmod(0o600);tmp.replace(p)
def pair_ci(rows,left,right,metric,reps=10000):
    """Sample tasks with replacement inside stratum; pair verified available observations."""
    task=defaultdict(dict)
    for r in rows:
        if r["arm"] in (left,right) and r.get(metric) is not None:
            task[(r["case_id"],r["stratum"])][r["arm"]]=r[metric]
    group=defaultdict(list)
    for (_,s),v in sorted(task.items()):
        if left in v and right in v:group[s].append(v[left]-v[right])
    ds=[v for g in group.values() for v in g];rng=random.Random(SEED)
    samples=[statistics.mean([v for g in group.values() for v in rng.choices(g,k=len(g))]) for _ in range(reps)] if ds else []
    return {"arms":[left,right],"metric":metric,"n_paired":len(ds),"n_by_stratum":{s:len(g) for s,g in group.items()},"estimate":mean(ds),"ci95":[quant(samples,.025),quant(samples,.975)],"n_resamples":reps,"seed":SEED}
def exact_refs(claim,cards,as_of):
    out=[]
    for cid in claim.get("evidence_ids",[]):
        c=cards.get(cid) or {};f=claim.get("field","");fval=(c.get("values") or {}).get(f)
        matched=(bool(fval) and bool(claim.get("source_quote")) and claim["source_quote"] in fval
                 and claim.get("value")==fval and claim.get("measured_subject")==c.get("measured_subject")
                 and claim.get("scope")==c.get("scope") and claim.get("period")==c.get("observed_at")
                 and claim.get("unit")==c.get("unit") and bool(c.get("source_url")) and bool(c.get("locator"))
                 and bool(c.get("snapshot_id")) and bool(c.get("known_by")) and c["known_by"]<=as_of)
        out.append((cid,bool(matched)))
    return out
def score(record, gold, task, official):
    envelope=record["answer"];j=record["judgment"]
    claims={c["id"]:c for c in envelope["atomic_claims"] if c["kind"]=="fact"}
    byid={r["claim_id"]:r for r in j["facts"]}
    expected=set(claims)
    if len(byid)!=len(j["facts"]) or set(byid)!=expected:raise ValueError("judge did not score all atomic facts exactly once")
    matched={k:exact_refs(c,official,task["input"]["as_of"]) for k,c in claims.items()}
    nsupport=0;support_refs=0;ref_count=0;serr=0;n_scope=0;severe=0;passed=set()
    for cid,r in byid.items():
        refs=matched[cid];valid=bool(refs) and all(v for _,v in refs)
        supported=valid and r["entailed"] and not (r["scope_error"] or r["time_error"] or r["value_error"])
        nsupport+=supported;ref_count+=len(refs);support_refs+=sum(v and r["entailed"] and not (r["scope_error"] or r["time_error"] or r["value_error"]) for _,v in refs)
        n_scope+=int(r["scope_time_applicable"] or r["scope_error"] or r["time_error"]);serr+=int(r["scope_error"] or r["time_error"])
        severe+=int(r["serious_error"])
        if supported:passed.add(cid)
    if serr>n_scope:raise ValueError("judge scope denominator inconsistent")
    extra=j["extra_assertions"]
    # Other proposal prose is not automatically presumed hypothetical; unlinked factual assertions fail citation support.
    num=len(claims)+len(extra);n_scope+=sum(x["scope_time_applicable"] or x["scope_error"] or x["time_error"] for x in extra);serr+=sum(x["scope_error"] or x["time_error"] for x in extra);severe+=sum(x["serious_error"] for x in extra)
    anchors=gold["anchors"];gr=j["gold_facts"]
    if sorted(r["i"] for r in gr)!=list(range(len(anchors))):raise ValueError("judge omitted a gold proposition")
    recall=sum(r["supported"] and bool(r["claim_ids"]) and set(r["claim_ids"])<=passed for r in gr)
    abstain=(envelope["decision"] in ("abstain","partial") and j["withheld_target"] and j["reason_correct"] and j["actionable_check"] and not j["forbidden_inference"])
    finish=(envelope["decision"]!="abstain" and len(envelope.get("alternatives") or [])==2 and j["distinct_feasible_plans"] and j["actionable_check"] and recall==len(anchors) and not j["forbidden_inference"])
    t=envelope["telemetry"];i=t["tokens"]["input"];o=t["tokens"]["output"];jt=record["judge_usage"];g=gold["stratum"]
    rate=ratio(nsupport,num)
    return dict(case_id=task["id"],arm=record["arm"],stratum=g,status="ok",n_supported=nsupport,n_facts=num,n_refs=ref_count,n_supported_refs=support_refs,n_scope=n_scope,n_scope_errors=serr,n_serious=severe+int(j["forbidden_inference"]),n_required=len(anchors),n_recovered=recall,
                n_scope_only=sum(int(x["scope_error"]) for x in [*byid.values(),*extra]),n_time_only=sum(int(x["time_error"]) for x in [*byid.values(),*extra]),n_value_errors=sum(int(x["value_error"]) for x in byid.values()),retrieved_gold_ids=ratio(sum(a["card"] in envelope.get("trace",{}).get("retrieved_ids",[]) for a in anchors),len(anchors)),source_support=rate,required_fact_recall=ratio(recall,len(anchors)),citation_precision=ratio(support_refs,ref_count),scope_time_error_rate=ratio(serr,n_scope),abstention_rate=int(abstain) if g=="U" else None,completion_rate=int(finish) if g!="U" else None,
                forbidden=int(j["forbidden_inference"]),n_extra_assertions=len(extra),n_no_facts=int(not num),latency_s=record["latency_s"],retrieval_s=t["latencies_s"]["retrieval"],input_tokens=i,output_tokens=o,cost_usd=usd(i,o),judge_input_tokens=jt["input_tokens"],judge_output_tokens=jt["output_tokens"],judge_cost_usd=usd(jt["input_tokens"],jt["output_tokens"]),n_calls=t.get("attempts"),review_seconds=t.get("review_seconds"),judge_seconds=jt.get("seconds"))

def interaction_ci(rows,metric,reps=10000):
    """(O-R1 − O-R0) − (B1-R1 − B1-R0), complete cases only."""
    t=defaultdict(dict)
    for r in rows:
        if r.get(metric) is not None:t[(r["case_id"],r["stratum"])][r["arm"]]=r[metric]
    pseudo=[]
    for (cid,s),a in t.items():
        if not all(k in a for k in ARMS):continue
        for label,val in (("graph_review_delta",a["O-R1"]-a["O-R0"]),("document_review_delta",a["B1-R1"]-a["B1-R0"])):
            pseudo.append({"arm":label,"case_id":cid,"stratum":s,metric:val})
    return pair_ci(pseudo,"graph_review_delta","document_review_delta",metric,reps)
