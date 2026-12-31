"""Run private frozen cases against the actual local service; deliberately no sample answer generator."""
import argparse,csv,datetime,hashlib,json,os,random,sqlite3,statistics,sys,time,threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from .scoring import ARMS,SEED,RATES,interaction_ci,digest,mean,pair_ci,quant,ratio,read,score,usd,write

ROOT=Path(__file__).resolve().parents[1]; E=ROOT/"outputs/evaluation"; RES=E/"results"
VIEWS=ROOT/"data/semantic_model_EN/01_semantic_views"; DB=ROOT/"data/runtime/cards.sqlite"
_METER=threading.Lock()
MAX_DOLLARS=5;MAX_CALLS=438 # 144 * (2 matched generator turns + 1 blinded automated audit)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def objects():
    tasks=read(E/"cases.json");g=read(E/"gold.json")
    if len(tasks)!=36 or len(g)!=36 or len({t["id"] for t in tasks})!=36 or {t["id"] for t in tasks}!={r["id"] for r in g}:raise ValueError("expected 36 unique paired tasks")
    gold={r["id"]:r for r in g}
    if Counter((t["split"],gold[t["id"]]["stratum"]) for t in tasks)!=Counter({(s,k):n for s,n in (("pilot",2),("heldout",10)) for k in ("N","R","U")}):raise ValueError("pilot and held-out stratum counts incorrect")
    if len({t["input"]["need"] for t in tasks})!=36:raise ValueError("duplicate input")
    return tasks,gold
def resolve_anchors(gold):
    byview={}
    for case in gold.values():
        for a in case["anchors"]:
            view,key=a["card"].split(":",1);byview.setdefault(view,{}).setdefault(key,[]).append(a)
    for v,tgt in byview.items():
        counter=Counter();pk=next(iter(tgt.values()))[0]["pk"]
        with (VIEWS/(v+".csv")).open(encoding="utf-8-sig",newline="") as fp:
            for row in csv.DictReader(fp):
                key="|".join(row[k] for k in pk)
                if key in tgt:
                    counter[key]+=1
                    for a in tgt[key]:
                        if not a["expect"] or a["expect"] not in row[a["field"]]:raise ValueError("gold value no longer matches source")
        if any(counter[k]!=1 for k in tgt):raise ValueError("nonunique or missing gold anchor")
    return sum(len(c["anchors"]) for c in gold.values())
def freeze(split):
    from finontoli import service
    status=service.status()
    if not status["ready"]:raise RuntimeError("final graph/index not ready")
    tasks,gold=objects()
    f={"schema_version":1,"split":split,"seed":SEED,"model_id":status["model_id"],"n_anchors_verified":resolve_anchors(gold),"corpus":status["index"]["fingerprint"],"ontology_sha256":digest(ROOT/"data/ontology/finontoli_final.ttl"),"cases_sha256":digest(E/"cases.json"),"gold_sha256":digest(E/"gold.json"),"model_files":{x.name:digest(x) for x in sorted((ROOT/"finontoli").glob("*.py")) if x.name not in {"ui.py","index.py"}},"evaluator_files":{x.name:digest(x) for x in sorted((ROOT/"evaluation").glob("*.py")) if x.name in {"run.py","scoring.py","judge.py"}},"arms":list(ARMS),"matched_calls":True,"price_usd_per_million":RATES,"k":10,"max_generator_turns":2,"max_judge_turns":1,"price_date":"2026-12-31","api_temperature":"model default; not specified","seed_scope":"task order within run/bootstrap; API generation nondeterministic","cost_cap_usd":MAX_DOLLARS,"generator_model_calls_cap":288,"judge_model_calls_cap":150,"extra_pilot_correction_cap":6,"judge_max_output_tokens":4500}
    target=E/(split+"_lock.json")
    if target.exists():
        cached=read(target);old={k:v for k,v in cached.items() if k not in {"locked_at","version"}}
        if f!=old:raise ValueError("inputs changed after split lock; use a new version, never silently rerun held-out")
        return cached
    if split=="heldout" and (not (RES/"pilot_summary.json").exists() or not read(RES/"pilot_summary.json")["complete"]):raise RuntimeError("finish pilot before heldout lock")
    f["version"]=hashlib.sha256(json.dumps(f,sort_keys=True).encode()).hexdigest()[:16];f["locked_at"]=now();write(target,f);return f
def official_cards(ids):
    if not ids:return {}
    with sqlite3.connect(f"file:{DB}?mode=ro",uri=True) as db:
        return {k:json.loads(v) for k,v in db.execute("SELECT id,payload FROM card WHERE id IN ("+",".join("?" for _ in ids)+")",list(ids))}
def tasks_done_cost():
    total=0;calls=0
    for p in list(E.glob("*/*.answer.json"))+list(E.glob("*/*.judge.json")):
        a=read(p)
        if "answer" in a:
            t=a["answer"]["telemetry"];tok=t["tokens"];total+=usd(tok["input"],tok["output"]);calls+=t["attempts"]
        else:
            t=a["judge_usage"];total+=usd(t["input_tokens"],t["output_tokens"]);calls+=1
    if (E/"usage.jsonl").exists():
        meter=[json.loads(x) for x in (E/"usage.jsonl").read_text().replace(chr(92)+"n",chr(10)).splitlines()];model=[x for x in meter if x["kind"]=="responses"];calls=max(calls,len(model));total=max(total,sum(usd(x["input_tokens"],x["output_tokens"]) for x in model))
    return calls,total
def paths(t,arm):
    p=E/t["split"]/(t["id"]+"__"+arm)
    return [p.with_suffix("."+suffix+".json") for suffix in ("answer","judge","metrics","error")]
def one(t,gold,arm,lock,allow_gen,allow_judge):
    from finontoli import service
    from .judge import judge
    schedule=lock["version"];aid,jid,mid,eid=paths(t,arm)
    if mid.exists() or eid.exists():return "cached"
    phase="generate"
    try:
        if not aid.exists():
            if not allow_gen:return "waiting"
            start=time.monotonic()
            a=service.plan(dict(t["input"]),arm=arm,config={"matched_calls":True,"trace_metrics":False})
            write(aid,{"case_id":t["id"],"arm":arm,"version":schedule,"answer":a,"latency_s":round(time.monotonic()-start,4)})
        a=read(aid)
        if a["version"]!=schedule:raise ValueError("output lock mismatch")
        if not allow_judge:return "generated"
        phase="judge";facts=a["answer"]["atomic_claims"]
        cs=official_cards({cid for c in facts for cid in c.get("evidence_ids",[])})
        if not jid.exists():
            j,u=judge(t,gold,a["answer"],cs);write(jid,{"version":schedule,"judgment":j,"judge_usage":u})
        j=read(jid)
        if j["version"]!=schedule:raise ValueError("judge lock mismatch")
        phase="score";m=score({**a,**j},gold,t,cs)
        m["n_query_embedding_tokens"]=a["answer"]["telemetry"]["tokens"].get("query_embedding_input",0)
        write(mid,m);return "scored"
    except Exception as e:
        if os.getenv("FINONTOLI_EVAL_LEASE") and (not Path(os.environ["FINONTOLI_EVAL_LEASE"]).is_file() or time.time()-Path(os.environ["FINONTOLI_EVAL_LEASE"]).stat().st_mtime>20):return "stopped_operator"
        # No raw API errors, keys, source records or persona data in diagnostic files.
        err={"case_id":t["id"],"arm":arm,"version":schedule,"phase":phase,"error_type":type(e).__name__,"code":str(getattr(e,"status_code",""))}
        write(eid,err);return "failed:"+phase+":"+type(e).__name__
def scheduled(split):
    tasks,gold=objects();items=[(t,gold[t["id"]],a) for t in tasks if t["split"]==split for a in ARMS]
    random.Random(SEED).shuffle(items);return items
def supervise():
    # Optional detached-device safety: a connected operator must keep this lease fresh.
    # Check each outbound request (including embeddings/review/judge), not just each task.
    lease=os.getenv("FINONTOLI_EVAL_LEASE")
    if not lease:return
    from finontoli import planner,retrieval
    from . import judge as grader
    origin=retrieval.get_client
    def guard(req):
        p=Path(lease)
        if not p.exists() or time.time()-p.stat().st_mtime>20:raise RuntimeError("operator lease expired")
    class GuardedCreate:
        def __init__(self,delegate,kind):self.delegate=delegate;self.kind=kind
        def create(self,**kwargs):
            guard(None)
            response=self.delegate.create(**kwargs)
            usage=response.usage
            bill={"kind":self.kind,"model":response.model,"time":now(),"requested_model":kwargs["model"],"input_tokens":int((getattr(usage,"input_tokens",None) or getattr(usage,"prompt_tokens",None) or 0)),"output_tokens":int(getattr(usage,"output_tokens",0) or 0),"stage":"judge" if kwargs.get("text",{}).get("format",{}).get("name")=="masked_evidence_audit" else "generation" if self.kind=="responses" else "embedding"}
            with _METER:
                with (E/"usage.jsonl").open("a",encoding="utf-8") as f:f.write(json.dumps(bill)+chr(10))
            return response
    def client():
        from types import SimpleNamespace
        guard(None)
        c=origin().with_options(max_retries=0)
        return SimpleNamespace(responses=GuardedCreate(c.responses,"responses"),embeddings=GuardedCreate(c.embeddings,"embeddings"))
    planner.get_client=retrieval.get_client=grader.get_client=client
def run(split,n,workers,phase):
    supervise()
    lock=freeze(split);items=scheduled(split)
    items=[(t,g,a) for t,g,a in items if not paths(t,a)[2].exists() and not paths(t,a)[3].exists() and (phase!="generate" or not paths(t,a)[0].exists()) and (phase!="judge" or paths(t,a)[0].exists())][:n]
    calls,cost=tasks_done_cost()
    if cost+len(items)*.02>MAX_DOLLARS or calls+sum((0 if paths(t,a)[0].exists() or phase=="judge" else 2)+(0 if paths(t,a)[1].exists() or phase=="generate" else 1) for t,g,a in items)>MAX_CALLS:raise RuntimeError("cumulative API budget reached")
    from finontoli.retrieval import graph_data
    from finontoli import corpus as co
    if phase!="judge" and any(a.startswith("O-") for _,_,a in items):
        graph_data(str(co.ONTOLOGY),co.ONTOLOGY.stat().st_mtime_ns)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fs={pool.submit(one,t,g,a,lock,phase!="judge",phase!="generate"):(t["id"],a) for t,g,a in items}
        for f in as_completed(fs):print(*fs[f],f.result(),flush=True)
def summarize(split):
    lock=read(E/(split+"_lock.json"));rows=[];fail=[];attempted=Counter()
    for t,g,a in scheduled(split):
        aid,jid,m,e=paths(t,a)
        if aid.exists() or e.exists():attempted[a]+=1
        if m.exists():rows.append(read(m))
        elif e.exists():fail.append(read(e))
    fields=["retrieved_gold_ids","source_support","required_fact_recall","scope_time_error_rate","abstention_rate","completion_rate","citation_precision"]
    arms={}
    for arm in ARMS:
        sub=[r for r in rows if r["arm"]==arm]
        m={k:mean([r[k] for r in sub]) for k in fields}
        m.update({k:sum(r[k] for r in sub) for k in ("input_tokens","output_tokens","cost_usd","judge_input_tokens","judge_output_tokens","judge_cost_usd","n_query_embedding_tokens","n_no_facts","n_serious","n_facts","n_supported","n_required","n_recovered","n_extra_assertions","n_scope_only","n_time_only","n_value_errors","n_scope","n_scope_errors")})
        m.update(source_support_micro=ratio(m["n_supported"],m["n_facts"]),source_support_eligible=sum(r["source_support"] is not None for r in sub),latency_p50_s=quant([r["latency_s"] for r in sub],.5),latency_p95_s=quant([r["latency_s"] for r in sub],.95),retrieval_p50_s=quant([r["retrieval_s"] for r in sub],.5),retrieval_p95_s=quant([r["retrieval_s"] for r in sub],.95),answered_count=sum(r["completion_rate"] or 0 for r in sub),abstained_count=sum(r["abstention_rate"] or 0 for r in sub),planned_answerable=4 if split=="pilot" else 20,planned_unanswerable=2 if split=="pilot" else 10)
        if not sub:
            for k in m:m[k]=None
        arms[arm]={"n_attempted":attempted[arm],"n_valid":len(sub),"metrics":m}
    shortfalls=[{"case_id":r["case_id"],"arm":r["arm"],"code":"missing_required_fact" if r["required_fact_recall"]<1 else "unsatisfied_task","detail":"필수 근거 회수나 기획/보류 요건을 모두 충족하지 못했습니다."} for r in rows if r["completion_rate"]==0 or r["abstention_rate"]==0]
    total=24 if split=="pilot" else 120
    d={"schema_version":1,"snapshot_id":lock["corpus"],"model_id":lock["model_id"],"eval_version":lock["version"],"created_at":now(),"split":split,"planned_cases":total//4,"planned_outputs":total,"n_valid":len(rows),"complete":len(rows)==total,"arms":arms,"primary_contrast":pair_ci(rows,"O-R1","B1-R1","source_support"),"factor_interaction":interaction_ci(rows,"source_support"),"secondary_contrasts":[pair_ci(rows,left,right,k) for left,right in (("O-R1","B1-R1"),("O-R0","B1-R0"),("O-R1","O-R0"),("B1-R1","B1-R0")) for k in ("source_support","required_fact_recall","completion_rate","abstention_rate","scope_time_error_rate")],"runtime_failures":fail,"failures":shortfalls[:20],"human_review":{"status":"not_measured","count":0,"time":None,"expert_score":None},"metric_method":"blinded_same_model_audit_plus_independent_field_binding","notes":["실측 모델 출력, 별도 1회 블라인드 동일모델 자동 평가; 인간 평점/검수시간 미측정.","빈 사실 분모 제외 및 해당 수 별도. 근거부족(U)·답변가능(N/R)의 완수/보류 분모 원래 계획값 별도. LLM-as-judge 의미판정은 오판 가능.","근거-필드 강제 연결은 모든 조건이 공유한다. 고객효과/준법/매출 개선을 측정하지 않았다.","원문 가격 기준 토큰 비용 추정이며 세금·환율·캐시할인/임베딩은 별도."]}
    if rows:
        out=RES/(("pilot_" if split=="pilot" else "")+"case_metrics.csv");out.parent.mkdir(parents=True,exist_ok=True)
        with out.open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(sorted(rows,key=lambda r:(r["case_id"],r["arm"])))
    target=RES/("pilot_summary.json" if split=="pilot" else "summary.json");write(target,d)
    print("complete",d["complete"],"valid",len(rows),"expected",total,"runtime errors",len(fail))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=["verify","freeze","run","summarize"]);ap.add_argument("split",choices=["pilot","heldout"],default="pilot",nargs="?");ap.add_argument("--limit",type=int,default=4,choices=range(1,121));ap.add_argument("--workers",type=int,default=4,choices=range(1,9));ap.add_argument("--phase",choices=["generate","judge","both"],default="both");args=ap.parse_args()
    if args.action=="verify":t,g=objects();print(len(t),"cases,",resolve_anchors(g),"source anchors")
    elif args.action=="freeze":print(freeze(args.split)["version"])
    elif args.action=="run":run(args.split,args.limit,args.workers,args.phase)
    else:summarize(args.split)
