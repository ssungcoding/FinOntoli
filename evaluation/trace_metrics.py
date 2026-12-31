"""Opt-in, post-timing metrics-only telemetry. Never send task IDs, persona, outputs or evidence."""
import argparse,os,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from .run import E,RES,now
from .scoring import read,write
def emit(split):
    from dotenv import load_dotenv
    from finontoli.service import trace_metrics
    load_dotenv(E.parents[1]/".env",override=False)
    if os.getenv("FINONTOLI_TRACE_METRICS")!="1":raise RuntimeError("requires explicit metrics-only opt-in")
    result=RES/(split+"_trace_delivery.json")
    events=read(result) if result.exists() else {}
    if split=="heldout" and not (RES/"summary.json").exists():raise RuntimeError("finalize timing first")
    def send(p):
        lease=os.getenv("FINONTOLI_EVAL_LEASE")
        if lease and (not Path(lease).exists() or time.time()-Path(lease).stat().st_mtime>20):return p.stem,"stopped"
        r=read(p);a=r["answer"]
        # The delegated sender receives only mode, arm, decision, resolved model, counters and service total seconds.
        t=a["telemetry"];tele={"model_id":t["model_id"],"tokens":{k:t["tokens"][k] for k in ("input","output")},"latencies_s":{"total":t["latencies_s"]["total"]}}
        return p.stem,trace_metrics(r["arm"],{"mode":a["mode"]},tele,a["decision"])
    paths=[p for p in sorted((E/split).glob("*.answer.json")) if p.stem not in events]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for f in as_completed([pool.submit(send,p) for p in paths]):
            name,status=f.result();events[name]=status;write(result,events)
    from collections import Counter
    print("Redacted telemetry result",split,dict(Counter(events.values())))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("split",choices=["pilot","heldout"]);emit(ap.parse_args().split)
