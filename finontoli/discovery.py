"""Snapshot-driven opportunity discovery; the ranking is evidence coverage, never market demand."""
import datetime as dt
import json
import sqlite3
from collections import defaultdict
from urllib.parse import quote
from . import corpus as co, retrieval, service, planner

# Only observed/public indicators and documented service feedback/events seed opportunities.
SIGNALS={
    "sem_published_indicators":5, "sem_survey_answer_distribution":3,
    "sem_survey_choice_distribution":3, "sem_customer_feedback":2,
    "sem_service_improvements":2, "sem_service_notices":3,
}
# Choose the field that best represents what was actually observed, not an inferred trend.
FIELDS={"sem_published_indicators":"measured_value","sem_survey_answer_distribution":"answer_record_share_pct",
        "sem_survey_choice_distribution":"choice_share_pct","sem_customer_feedback":"opinion_as_published",
        "sem_service_improvements":"description","sem_service_notices":"interpretation"}
def request(input):
    raw=dict(input);raw["mode"]="new"
    raw["persona"]="가상의 개인금융 서비스 이용 고객군. 구체적인 페르소나는 선택한 공공근거의 범위 안에서만 가정합니다."
    raw["need"]=raw.get("need") or "금융 소비자의 공개 관측·서비스 사례를 활용한 신규 기획"
    return service.normalize(raw)
def date_score(card,asof):
    observed=co.date_value(card.get("observed_at",""))
    if not observed or observed>asof:return 0.15
    years=max(0,(dt.date.fromisoformat(asof)-dt.date.fromisoformat(observed)).days)/365.25
    return 1/(1+years)
def signal_rows():
    path=retrieval.filenames()[0]
    if not path.is_file():raise RuntimeError("검색 인덱스가 준비되지 않았습니다.")
    args=tuple(SIGNALS)
    with sqlite3.connect(f"file:{path}?mode=ro",uri=True) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT payload FROM card WHERE json_extract(payload,'$.view') IN ("+",".join("?" for _ in args)+")",args)]
def find_opportunity(req, *, signal_cards=None, graph=None):
    """Select a topic using documented RDF routes and unique source coverage, not data-volume votes."""
    if not co.ONTOLOGY.is_file() and graph is None:raise RuntimeError("최종 온톨로지 파일이 없습니다.")
    gd=graph or retrieval.graph_data(str(co.ONTOLOGY),co.ONTOLOGY.stat().st_mtime_ns)
    _,classes,labels,edges,theme,links,personas=gd
    eligible=[c for c in (signal_rows() if signal_cards is None else signal_cards)
              if c.get("view") in SIGNALS and retrieval.eligible(c,req["as_of"])
              and c.get("source_url") and c.get("snapshot_id") and c.get("locator")]
    # A survey observation without matching field cannot inflate source coverage.
    eligible=[c for c in eligible if c.get("values",{}).get(FIELDS[c["view"]])]
    focus=set(retrieval.terms(req["need"]+" "+req.get("target_institution","")))
    groups=defaultdict(dict)
    for c in eligible:
        ds=retrieval.NS+"id/Dataset/"+quote(c["dataset_id"],safe="")
        for t in theme.get(ds,[]):
            actual=SIGNALS[c["view"]]*date_score(c,req["as_of"])
            focus_weight=min(4,len(focus&set(retrieval.terms(c["title"]))))*0.15
            # Optional bank is a planning preference, not an observed suitability fact.
            bank_weight=.15 if req["target_institution"] and req["target_institution"]==c.get("measured_subject") else 0
            weight=actual+focus_weight+bank_weight
            if ds not in groups[t] or (weight,c["id"])>(groups[t][ds][0],groups[t][ds][1]["id"]):
                groups[t][ds]=(weight,c)
    ranked=[]
    for t,datasets in groups.items():
        if classes.get(t)!="PlanningTopic":continue
        label=labels[t]
        # Restrict default opportunity discovery to retail services/channel/customer/consumer topics.
        if t.rsplit("/",1)[-1] in {"T10","T11"} and not ({"주택","노후","시장"} & focus):continue
        evidence=sorted(datasets.values(),key=lambda x:(-x[0],x[1]["id"]))[:5]
        direct=len({c["dataset_id"] for score,c in evidence if c.get("strength")=="DIRECT"})
        if not direct:continue
        # The score says which topic is better documented, not which financially outperforms.
        ranked.append((sum(s for s,c in evidence)+direct*.3+min(4,len(focus&set(retrieval.terms(label))))*.5,t,evidence,direct))
    if not ranked:return None
    ranked.sort(key=lambda x:(-x[0],x[1]))
    score,topic,ev,direct=ranked[0];cards=[c for score,c in ev];paths=[]
    for c in cards:
        ds=retrieval.NS+"id/Dataset/"+quote(c["dataset_id"],safe="")
        if ("topicRoutesDataset",ds) in edges[topic]:
            paths.append({"subject":labels[topic],"predicate":"topicRoutesDataset","object":labels.get(ds,c["dataset_id"]),"subject_iri":topic,"object_iri":ds,"type":"design_route_not_fact","card_id":c["id"]})
        link=links.get((topic,ds))
        if link and ("routeDataset",ds) in edges[link]:
            paths.append({"subject":labels[link],"predicate":"routeDataset","object":labels.get(ds,c["dataset_id"]),"subject_iri":link,"object_iri":ds,"type":"design_route_not_fact","card_id":c["id"]})
    # Choose a hypothetical persona from actual design routes, never a survey member.
    candidate_personas=sorted(personas.get(topic,[]),key=lambda p:(-len(focus&set(retrieval.terms(labels[p]))),p))
    person=labels[candidate_personas[0]] if candidate_personas else "개인금융 서비스 이용 고객"
    return {"topic":labels[topic],"topic_id":topic.rsplit("/",1)[-1],"hypothetical_persona":person,"cards":cards,"graph_paths":paths,
            "source_count":len(cards),"direct_source_count":direct,
            "considered_topics":[{"topic":labels[t],"evidence_sources":len(e),"direct_sources":d,"documentation_score":round(s,3)} for s,t,e,d in ranked],
            "method":"기준일 내 확인 가능한 공표 관측·은행 사례 / RDF 등록 탐색 경로 / 출처별 1개·최근성 가중",
            "trend_limit":"공개 스냅샷 기반의 기획 우선 검토 신호입니다. 동일 지표·대상·기간의 비교 시계열 없이 고객수요 증가나 실시간 추세를 주장하지 않습니다."}
def planner_request(req,op):
    result=dict(req)
    if not op:return result
    result["persona"]="가상 "+op["hypothetical_persona"]+" (실측 대상자가 아님)"
    lines=[c["title"]+" ("+(c["observed_at"] or "시점 미상")+")" for c in op["cards"]]
    result["need"]=co.public_text(req["need"]+" | 우선 검토 주제: "+op["topic"]+" | 공개 탐색 신호: "+"; ".join(lines)+" | 근거 범위 안에서 금융 서비스 하나를 최종 선정하고, 시행 전 검증 가설과 계획을 작성. 은행 특정 근거 부족 시 업권 수준.",1800)
    return result
def add_signals(result,op,req):
    if not op:return result
    all_cards={c["id"]:c for c in result["evidence_cards"]}
    for c in op["cards"]:
        all_cards.setdefault(c["id"],service.ui_card(c))
    result["evidence_cards"]=list(all_cards.values())
    fact_keys={(c["evidence_ids"][0],c.get("field")) for c in result["atomic_claims"] if c.get("evidence_ids")}
    # Deterministic source-card facts from the selected observation, not LLM-inferred trends.
    for c in op["cards"]:
        fld=FIELDS[c["view"]]
        if (c["id"],fld) in fact_keys:continue
        value=c["values"][fld]
        d={"decision":"abstain","atomic_claims":[{"kind":"fact","text":"","card_id":"E1","field":fld,"quote":co.public_text(value,340)}]}
        claims,_=planner.audit(d,[c],req)
        if claims and claims[0]["kind"]=="fact":
            claims[0]["id"]="D"+str(len(result["atomic_claims"])+1)
            result["atomic_claims"].extend(claims)
    trace=result["trace"]
    trace["retrieved_ids"]=list(all_cards)
    trace["graph_paths"]=trace.get("graph_paths",[])+op["graph_paths"]
    trace["events"].insert(0,{"step":"opportunity_discovery","topic":op["topic"],"source_count":op["source_count"],"direct_source_count":op["direct_source_count"]})
    result["mode"]="discovery"
    return result
def discover(request,arm="O-R1",*,config=None):
    """Convenient public entry point; actual orchestration is the LangGraph workflow."""
    from .workflow import run_workflow
    return run_workflow(dict(request,mode="discovery"),arm,config=config)

