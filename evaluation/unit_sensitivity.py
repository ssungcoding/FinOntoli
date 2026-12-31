"""Transparent, offline protocol-erratum sensitivity; immutable original outputs/judgments/scores remain untouched."""
import argparse,csv
from collections import Counter
from unittest.mock import patch
from . import run,scoring as sc
from .run import E,RES,now,objects,official_cards,paths
from .scoring import read,write,ARMS,score,pair_ci,interaction_ci,mean,ratio
ORIGINAL=sc.exact_refs
def field_unit(c,key):
    if key=="deposit_term_months":return "개월"
    if key=="sample_n":return "명"
    if key.endswith("_count"):return "건"
    if key.endswith("_pct"):return "%"
    if key in {"measured_value","value_raw","value_numeric"}:return c["unit"]
    return ""
def by_field(claim,cards,as_of):
    field=claim.get("field","")
    projected={k:{**c,"unit":field_unit(c,field)} for k,c in cards.items()}
    return ORIGINAL(claim,projected,as_of)
def analyze(split):
    """Change only the unit comparison for the sensitivity. Other checks reported separately."""
    tasks,gold=objects();old_name="pilot_summary.json" if split=="pilot" else "summary.json";base=read(RES/old_name)
    if not base["complete"]:raise RuntimeError("finish and preserve original before sensitivity")
    orig=[];rows=[];changes=Counter();qualifiers=Counter();affected=set()
    for t in tasks:
        if t["split"]!=split:continue
        for arm in ARMS:
            aid,jid,mid,eid=paths(t,arm);old=read(mid);a=read(aid);j=read(jid);f=a["answer"]["atomic_claims"];cs=official_cards({x for c in f for x in c.get("evidence_ids",[])})
            for c in f:
                if c["kind"]!="fact":continue
                pre=ORIGINAL(c,cs,t["input"]["as_of"]);post=by_field(c,cs,t["input"]["as_of"])
                if pre!=post: changes[(c["field"],arm)]+=1;affected.add((t["id"],arm))
                for cid,ok in post:
                    card=cs.get(cid)
                    if not card:continue
                    dims=c.get("dimensions",{});qualifiers["examined"]+=1
                    if any(card.get("values",{}).get(k)!=v for k,v in dims.items()):qualifiers["incorrect_dimension_value"]+=1
                    dn=card.get("denominator","") if c["field"].endswith(("_pct","_count")) or c["field"]=="measured_value" else ""
                    if c.get("denominator","")!=dn:qualifiers["incorrect_denominator"]+=1
            with patch.object(sc,"exact_refs",by_field):m=score({**a,**j},gold[t["id"]],t,cs)
            orig.append(old);m["n_query_embedding_tokens"]=old["n_query_embedding_tokens"];rows.append(m)
    summary={**base,"metric_method":"post-lock unit-typing sensitivity: pre-existing answers and blinded judgments, no new model call","is_prespecified_primary":False,"erratum_detected":"During held-out execution by independent QA, before inspecting held-out arm performance; field-specific unit vs card-wide default mismatch","generated_at":now(),"source_summary":old_name,"arms":{}}
    counts=("n_supported","n_facts","n_supported_refs","n_refs","n_scope_errors","n_scope","n_recovered","n_required")
    for arm in ARMS:
        rr=[r for r in rows if r["arm"]==arm];prev=base["arms"][arm];m={**prev["metrics"]}
        m.update({k:sum(r[k] for r in rr) for k in counts})
        for k in ("source_support","required_fact_recall","scope_time_error_rate","citation_precision","completion_rate","abstention_rate"):m[k]=mean([r[k] for r in rr])
        m["source_support_micro"]=ratio(m["n_supported"],m["n_facts"]);m["answered_count"]=sum(r["completion_rate"] or 0 for r in rr);m["abstained_count"]=sum(r["abstention_rate"] or 0 for r in rr)
        summary["arms"][arm]={**prev,"metrics":m}
    summary.update(primary_contrast=pair_ci(rows,"O-R1","B1-R1","source_support"),factor_interaction=interaction_ci(rows,"source_support"),secondary_contrasts=[pair_ci(rows,left,right,k) for left,right in (("O-R1","B1-R1"),("O-R0","B1-R0"),("O-R1","O-R0"),("B1-R1","B1-R0")) for k in ("source_support","required_fact_recall","completion_rate","abstention_rate","scope_time_error_rate")],changed_reference_bindings=sum(changes.values()),affected_case_arm_outputs=len(affected),changed_by_field_arm={"|".join(k):n for k,n in sorted(changes.items())},additional_checks_not_used_for_rescore=dict(qualifiers))
    summary["failures"]=[{"case_id":r["case_id"],"arm":r["arm"],"code":"unmet_task","detail":"필수 근거 또는 기획·보류 요건 미충족"} for r in rows if r["completion_rate"]==0 or r["abstention_rate"]==0][:20]
    pref="pilot_" if split=="pilot" else "";write(RES/(pref+"summary_unit_audit.json"),summary)
    with (RES/(pref+"case_metrics_unit_audit.csv")).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(sorted(rows,key=lambda x:(x["case_id"],x["arm"])))
    print("changed source bindings",sum(changes.values()),"affected case-arm outputs",len(affected),"denominator/dimension",dict(qualifiers))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("split",choices=["heldout","pilot"]);analyze(ap.parse_args().split)
