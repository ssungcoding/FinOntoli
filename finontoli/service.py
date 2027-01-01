"""Public synchronous API for the FinOntoli web UI, CLI and blinded benchmark."""
import datetime as dt
import hashlib
import json
import os
import time
import uuid
from . import corpus as co, planner, retrieval

ARMS=("B1-R0","B1-R1","O-R0","O-R1")
FIELDS=("persona","need","current_service","change_hypothesis","target_institution","target_product")
def normalize(request):
    if not isinstance(request,dict):raise ValueError("입력은 구조화된 기획 요청이어야 합니다.")
    mode=request.get("mode","new")
    if mode not in {"new","redesign"}:raise ValueError("신규 기획 또는 기존 서비스 개선을 선택해 주세요.")
    asof=str(request.get("as_of",""))
    try:
        if dt.date.fromisoformat(asof).isoformat()!=asof:raise ValueError("ISO date required")
    except ValueError:raise ValueError("기준일은 YYYY-MM-DD로 입력하세요.") from None
    out={"mode":mode,"as_of":asof}
    for k in FIELDS:
        v=request.get(k,"") or ""
        if not isinstance(v,str) or len(v)>2000:raise ValueError("각 입력은 2,000자 이하의 텍스트로 입력하세요.")
        out[k]=co.public_text(v,2000)
    if not out["persona"] or not out["need"]:raise ValueError("가상의 고객군과 기획 목적을 입력해 주세요.")
    if mode=="redesign" and not (out["current_service"] and out["change_hypothesis"]):raise ValueError("개선할 서비스와 변경 가설을 입력하세요.")
    return out
def status():
    db,v,m=retrieval.filenames()
    info=json.loads(m.read_text()) if m.is_file() else {}
    ready=bool(db.is_file() and v.is_file() and info and co.ONTOLOGY.is_file())
    return {"ready":ready,"index_ready":bool(db.is_file() and v.is_file() and info),"ontology_ready":co.ONTOLOGY.is_file(),"model_id":planner.MODEL,"model_live_verified":False,"model_state":"설정된 모델 · 요청 시 실호출","embedding_model":retrieval.EMBED,"index":info,"card_count":info.get("card_count",0),"arms":list(ARMS),"ontology_validation":"data/ontology/final_validation.json","trace_policy":"집계 지표만 선택 전송"}
def trace_metrics(arm,req,telemetry,decision):
    if os.getenv("FINONTOLI_TRACE_METRICS","").lower() not in {"1","true","yes"}:return "disabled"
    if not os.getenv("LANGSMITH_API_KEY"):return "missing_key"
    try:
        from langsmith import Client
        client=Client(api_url="https://api.smith.langchain.com",api_key=os.environ["LANGSMITH_API_KEY"],auto_batch_tracing=False,hide_inputs=True)
        now=dt.datetime.now(dt.timezone.utc)
        client.create_run(name="finontoli.plan.metrics",run_type="chain",inputs={},outputs={"arm":arm,"mode":req["mode"],"decision":decision,"model":telemetry["model_id"],"input_tokens":telemetry["tokens"]["input"],"output_tokens":telemetry["tokens"]["output"],"elapsed_s":telemetry["latencies_s"]["total"]},id=uuid.uuid4(),start_time=now-dt.timedelta(seconds=telemetry["latencies_s"]["total"]),end_time=now,project_name="FinOntoli")
        return "sent"
    except Exception:return "unavailable"
def ui_card(c):
    return {k:v for k,v in c.items() if k not in ("snapshot_url","rdf_class","key")}
def plan(request,arm="O-R1",*,config=None,retrieved=None,review_gate=None,evidence_limit=None,working_focus=None,review_selector=None):
    """No gold labels, prompts, or external URLs are accepted from the caller."""
    start=time.monotonic();req=normalize(request);cfg=config or {}
    if arm not in ARMS:raise ValueError("알 수 없는 평가 조건입니다.")
    isgraph=arm.startswith("O-");review=arm.endswith("-R1");matched=bool(cfg.get("matched_calls",cfg.get("match_calls",False)))
    cards,paths,ret=retrieval.retrieve(req,isgraph) if retrieved is None else retrieved
    events=[{"step":"retrieve","strategy":"RDF+hybrid" if isgraph else "hybrid","count":len(cards),"asof_excluded":ret["asof_excluded"]}]
    calls=[];allflags=[];qcost=ret["embedding_input_tokens"];retrieval_s=ret["retrieval_seconds"];old_ids=[c["id"] for c in cards]
    limit=evidence_limit or retrieval.K
    extra=lambda pool:{"focus":working_focus(pool)} if working_focus else {}
    if not cards:
        draft={"decision":"abstain","summary":"이 기준일까지 확인할 수 있는 자료를 찾지 못했습니다.","alternatives":[],"selected":"","selection_reason":"","experiment":{"hypothesis":"기준일까지 공개된 직접 근거가 있는지 확인합니다.","method":"대상 기관의 원문 공표일과 관측 시점을 확보해 같은 질문을 다시 검증하세요.","kpi":"날짜와 모집단을 확인한 근거 수","success_criterion":"요구한 대상과 시점의 직접 근거를 한 건 이상 확인"},"limitations":["공표되지 않은 자료나 다른 모집단의 관측을 대입하지 않습니다."],"abstention_reason":"기준일 내 적격 근거 없음"}
        claims=[{"id":"C1","kind":"missing","text":draft["summary"],"evidence_ids":[]}];flags=[]
    else:
        draft,call=planner.generate(req,cards,paths,**extra(cards));calls.append(call);claims,flags=planner.audit(draft,cards,req);allflags.extend(flags)
        events.append({"step":"generate","model":call["model_id"],"count":len(claims)})
        if review:
            missing=[c["text"] for c in claims if c["kind"]=="missing"]
            focused=dict(req);focused["need"]=co.public_text(req["need"]+" "+" ".join(missing[:2])+" 대상 시점 조건 분모 원문 확인",1600)
            more,p2,r2=retrieval.retrieve(focused,isgraph);qcost+=r2["embedding_input_tokens"];retrieval_s+=r2["retrieval_seconds"]
            # Keep previously used evidence resolvable even if a revision discovers new material.
            used={e for c in claims for e in c["evidence_ids"]};old=cards
            pool=old+more if working_focus else [c for c in old if c["id"] in used]+old[:5]+more+old
            pool=list({c["id"]:c for c in pool}.values())
            if review_selector is not None:
                cards=review_selector(pool,used,limit)
            else:
                cards=(review_gate(pool) if review_gate else pool)[:limit]
            aliases={c["id"]:f"E{i}" for i,c in enumerate(cards,1)}
            for claim in draft["atomic_claims"]:
                old_alias=claim["card_id"]
                if old_alias.startswith("E") and old_alias[1:].isdigit():
                    ix=int(old_alias[1:])-1
                    claim["card_id"]=aliases.get(old[ix]["id"],"") if 0<=ix<len(old) else ""
            allowed=set(aliases)
            allpaths={ (p["subject_iri"],p["predicate"],p["object_iri"],p["card_id"]):p for p in paths+p2 if p["card_id"] in allowed}
            paths=list(allpaths.values())[:45]
            events.append({"step":"review_retrieve","count":len(cards),"flags":len(flags),"scope_checks":["대상","시점","단위","분모","출처"]})
        if review or matched:
            draft,call=planner.generate(req,cards,paths,prior=draft,issues=flags,format_only=not review,**extra(cards));calls.append(call);claims,flags=planner.audit(draft,cards,req);allflags.extend(flags)
            events.append({"step":"review_revision" if review else "format_only","model":call["model_id"],"remaining":len(flags)})
        if flags and draft["decision"]!="abstain":
            draft["decision"]="partial" if any(a["kind"]=="fact" for a in claims) else "abstain"
            draft["limitations"]=list(draft["limitations"])+list(dict.fromkeys(flags))
            if draft["decision"]=="abstain":draft["abstention_reason"]="확인 가능한 사실이 남지 않아 보류했습니다."
    final=draft["decision"]
    tele={"model_id":calls[-1]["model_id"] if calls else planner.MODEL,"model_called":bool(calls),"call_usage":[dict(ordinal=i,**c) for i,c in enumerate(calls,1)],"tokens":{"input":sum(c["input_tokens"] for c in calls),"output":sum(c["output_tokens"] for c in calls),"query_embedding_input":qcost},"latencies_s":{"retrieval":round(retrieval_s,3),"generation":round(sum(c["response_seconds"] for c in calls),3),"total":round(time.monotonic()-start,3)},"attempts":len(calls),"generation_calls":len(calls),"cost_usd":None,"arm":arm,"matched_calls":matched,"trace":"disabled"}
    if cfg.get("trace_metrics",True):tele["trace"]=trace_metrics(arm,req,tele,final)
    result={k:v for k,v in draft.items() if k!="atomic_claims"}
    result.update({"mode":req["mode"],"as_of":req["as_of"],"arm":arm,"atomic_claims":claims,"evidence_cards":[ui_card(c) for c in cards],"trace":{"retrieved_ids":[c["id"] for c in cards],"initial_retrieved_ids":old_ids,"graph_paths":paths,"review_flags":list(dict.fromkeys(allflags)),"events":events},"telemetry":tele})
    return result

