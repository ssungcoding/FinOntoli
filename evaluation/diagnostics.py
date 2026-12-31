"""Independent local readout of real bills, failure types and paired examples."""
import json,statistics
from collections import Counter,defaultdict
from .run import E,RES,ROOT,DB,usd,now
from .scoring import ARMS,read,write,mean,quant,digest
def diagnostics():
    mf=E/"usage.jsonl"
    # Compatibility with the initial development logger; no text or user values in this aggregate ledger.
    ledger=[json.loads(s) for s in mf.read_text().replace(chr(92)+"n",chr(10)).splitlines() if s]
    split_at=read(E/"heldout_lock.json")["locked_at"]
    bill=defaultdict(lambda:{"responses":0,"input":0,"output":0,"effective_input":0,"models":set()})
    for x in ledger:
        s="pilot" if x["time"]<split_at else "heldout";k=(s,x["stage"]);z=bill[k];z["responses"]+=1;z["input"]+=x["input_tokens"];z["output"]+=x["output_tokens"];z["models"].add(x["model"]);z["effective_input"]+=x["input_tokens"]
    b={}
    for (s,k),v in bill.items():
        v["models"]=sorted(v["models"]);v["list_cost_usd"]=usd(v["input"],v["output"]) if k!="embedding" else .02*v["input"]/1_000_000;b.setdefault(s,{})[k]=v
    ans={};sets={};failcases={};matched={}
    for spl in ("pilot","heldout"):
        answered=[read(p) for p in (E/spl).glob("*.answer.json")];rows=[read(p) for p in (E/spl).glob("*.metrics.json")];success={(r["case_id"],r["arm"]):r for r in rows}
        allarms={}
        for arm in ARMS:
            rr=[r for r in rows if r["arm"]==arm];allarms[arm]={}
            for g in "NRU":
                sub=[r for r in rr if r["stratum"]==g]
                allarms[arm][g]={"n":len(sub),"n_no_facts":sum(r["n_no_facts"] for r in sub),"mean_source_support":mean([r["source_support"] for r in sub]),"eligible_source_support":sum(r["source_support"] is not None for r in sub),"required_recovered":sum(r["n_recovered"] for r in sub),"required_total":sum(r["n_required"] for r in sub),"scope_time_error_count":sum(r["n_scope_errors"] for r in sub),"scope_time_atom_count":sum(r["n_scope"] for r in sub),"serious_flagged_task_count":sum(r["n_serious"]>0 for r in sub),"valid_hold_or_complete":sum(r["abstention_rate"] or r["completion_rate"] or 0 for r in sub)}
        sets[spl]=allarms
        mc=Counter();modelids=Counter()
        first_i=first_o=0
        for a in answered:
            t=a["answer"]["telemetry"];mc[(a["arm"],t["attempts"])]+=1;modelids[t["model_id"]]+=1
            if a["arm"].endswith("R0") and t.get("call_usage"):
                first_i+=t["call_usage"][0]["input_tokens"];first_o+=t["call_usage"][0]["output_tokens"]
        ans[spl]={"n_actual_outputs":len(answered),"model_ids":dict(modelids),"calls_per_output":{f"{arm}/{n}":i for (arm,n),i in sorted(mc.items())},"r0_first_call_only_generation_cost_not_a_scored_control":usd(first_i,first_o)}
        cases=sorted({r["case_id"] for r in rows})
        pairs=[]
        for cid in cases:
            a=success.get((cid,"B1-R1"),{});d=success.get((cid,"O-R1"),{})
            if "n_recovered" not in a or "n_recovered" not in d:continue
            pairs.append({"case_id":cid,"D_minus_B_facts_recovered":d["n_recovered"]-a["n_recovered"],"B_gold_recall":a["required_fact_recall"],"D_gold_recall":d["required_fact_recall"],"B_source_support":a["source_support"],"D_source_support":d["source_support"],"B_forbidden":a["forbidden"],"D_forbidden":d["forbidden"]})
        matched[spl]=sorted(pairs,key=lambda a:(a["D_minus_B_facts_recovered"],a["case_id"]))
        failcases[spl]=[read(p) for p in (E/spl).glob("*.error.json")]
    out={"created_at":now(),"api_responses":b,"service_outputs":ans,"arm_by_stratum":sets,"paired_examples":matched,"runtime_failures":failcases,"initial_index":read(ROOT/"data/runtime/index.json"),"pricing":{"model_input_USD_per_1M":.1,"model_output_USD_per_1M":.5,"embedding_USD_per_1M":.02,"embedding_source":"https://developers.openai.com/api/docs/models/text-embedding-3-small","model_source":"https://developers.openai.com/api/docs/models/gpt-6-luna"},"final_cold_index_list_cost_usd":.02*read(ROOT/"data/runtime/index.json")["index_input_tokens"]/1_000_000,"accounting":"Actual returned API usage (including unusable pilot judgments). Unconfirmed/errored transport requests without usage cannot be priced. No files, query strings, narratives or source material included. List-rate costs, not an invoice. Embeddings counted from actual cache misses only, index separately."}
    import hashlib
    out["immutability"]={}
    for spl in ("pilot","heldout"):
        q=read(E/(spl+"_lock.json"));folder=E/spl
        pack=lambda pattern:hashlib.sha256(json.dumps([(p.name,digest(p)) for p in sorted(folder.glob(pattern))]).encode()).hexdigest()
        out["immutability"][spl]={"answer_manifest_sha256":pack("*.answer.json"),"judgment_manifest_sha256":pack("*.judge.json"),"gold_same":q["gold_sha256"]==digest(E/"gold.json"),"cases_same":q["cases_sha256"]==digest(E/"cases.json"),"same_backend":all(digest(ROOT/"finontoli"/k)==v for k,v in q["model_files"].items()),"same_evaluator_as_locked":all(digest(ROOT/"evaluation"/k)==v for k,v in q["evaluator_files"].items()),"graph_same":digest(ROOT/"data/ontology/finontoli_final.ttl")==q["ontology_sha256"]}
    write(RES/"accounting_and_qa.json",out);return out
if __name__=="__main__":
    out=diagnostics()
    for s,v in out["api_responses"].items():
        print(s,{k:(q["responses"],q["input"],q["output"],q["list_cost_usd"]) for k,q in v.items()})
