"""Synthetic, deterministic checks; no paid API and no benchmark gold."""
import json
import sqlite3
from unittest.mock import patch

from finontoli import adaptive_search as a, retrieval, workflow, planner, verifier
from tests.test_working_graph import card,base

REQ={"mode":"new","need":"기본금리 6개월 및 12개월 비교 서비스를 설계", "persona":"가상 이용자",
     "target_institution":"주식회사 가상은행","target_product":"가상 정기예금","as_of":"2026-12-31",
     "current_service":"","change_hypothesis":""}

def rate(key,term,bank="가상은행",product="가상 정기예금",known="2026-11-01"):
    return card("product_rate_comparison",key,bank,title=product,measured_subject=bank,product_name=product,
                known_by=known,observed_at="2026-11",metric="기본금리·최고금리",text="기본금리 예금 비교 6개월 12개월",
                values={"product_name":product,"deposit_term_months":str(term),"rate_type_name":"단리",
                        "accumulation_name":"정액","base_rate_pct":"3","max_rate_pct":"3.3"})

def test_two_requested_terms_and_qualified_search_before_limit(tmp_path):
    good=rate("good",12);bad=[rate(f"bad{i}",12,"다른은행") for i in range(100)]
    wrong_term=[rate(f"term{i}",6) for i in range(60)]
    future=rate("future",12,known="2027-01-01")
    rows=[*bad,*wrong_term,future,good]
    dbp=tmp_path/"cards.sqlite"
    with sqlite3.connect(dbp) as db:
        db.executescript("CREATE TABLE card(idx INTEGER PRIMARY KEY,id TEXT UNIQUE,payload TEXT); CREATE VIRTUAL TABLE lex USING fts5(words);")
        for idx,c in enumerate(rows):
            db.execute("INSERT INTO card VALUES(?,?,?)",(idx,c["id"],json.dumps(c,ensure_ascii=False)))
            db.execute("INSERT INTO lex(rowid,words) VALUES (?,?)",(idx+1,"기본금리 예금 비교 12개월"))
    needs=a.needs(REQ);assert [n.term for n in needs if n.route=="rate"]==["6","12"]
    need=next(n for n in needs if n.term=="12")
    with patch.object(retrieval,"filenames",return_value=(dbp,None,None)):
        hits=a.search(REQ,need,"예금 기본금리 비교 12개월")
    assert [c["id"] for c in hits]==[good["id"]]
    assert a.bank_key("주식회사 가상은행")==a.bank_key("가상은행")

def test_preserve_seed_order_and_add_actual_missing_term_without_eviction():
    seeds=[rate(str(i),6) for i in range(10)]; good=rate("new",12)
    records={c["id"]:c for c in seeds+[good]}
    read=lambda ids:{k:records[k] for k in ids if k in records}
    bundle,trace,metrics=a.prepare(REQ,(seeds,[],dict(retrieval_seconds=0,asof_excluded=0,embedding_input_tokens=0)),
        base=base(seeds+[good]),read_cards=read,lookup=lambda req,n,q:[good] if n.term=="12" else [])
    assert [c["id"] for c in bundle[0]][:10]==[c["id"] for c in seeds]
    assert metrics["new_selected"]==1 and trace["initial_frontier"]==["rate:12"]
    assert "rate:12" not in trace["unresolved_slots"] and metrics["focused_queries"]==1
    assert len(bundle[0])<=a.MAX_CARDS


def test_incomplete_seed_opens_search_for_missing_rate_field_only():
    req = dict(REQ, need="12개월 기본금리와 최고금리를 비교하는 화면을 설계")
    seed = rate("seed", 12)
    del seed["values"]["max_rate_pct"]
    unrelated = rate("other-bank", 12, "다른은행")
    redundant = rate("redundant", 12)
    del redundant["values"]["max_rate_pct"]
    highest = rate("highest", 12)
    del highest["values"]["base_rate_pct"]
    cards = {c["id"]: c for c in (seed, unrelated, redundant, highest)}

    def lookup(req, need, query):
        assert need.fields == {"max_rate_pct"}
        assert "최고금리" in query
        return [unrelated, redundant, highest]

    result, trace, metrics = a.prepare(
        req, ([seed], [], {"retrieval_seconds": 0}), base=base(cards.values()),
        read_cards=lambda ids: {key: cards[key] for key in ids}, lookup=lookup,
    )
    assert result[0] == [seed, highest]
    assert trace["initial_frontier"] == ["rate:12"]
    assert trace["unresolved_slots"] == []
    assert metrics["focused_queries"] == 1


def test_narrow_survey_and_future_terms_cannot_close_gap():
    req=dict(REQ,need="20대 모바일앱 만족도를 기획",persona="20대",target_product="",target_institution="")
    old_card=card("published_indicators","old")
    old_card["values"]["population"]="65세 이상 앱 이용자"
    n=next(n for n in a.needs(req) if n.route=="survey")
    assert a.scope_grade(old_card,req,n)==1
    missing=dict(old_card,values={k:v for k,v in old_card["values"].items() if k!="population"})
    assert a.scope_grade(missing,req,n)==1
    expired=rate("expired",12);expired["effective_to"]="2026-11-30"
    assert a.scope_grade(expired,REQ,a.Need("rate","12"))==1


def test_context_extension_is_labeled_and_cannot_close_a_survey_gap():
    req = dict(REQ, need="20대 모바일앱 만족도 수치로 개선안을 기획",
               persona="20대", target_product="", target_institution="")
    context = card("published_indicators", "context", title="모바일앱 만족도 수치", metric="만족도")
    context["values"]["population"] = "65세 이상 앱 이용자"
    result, trace, _ = a.prepare(
        req, ([], [], {"retrieval_seconds": 0}), base=base([context]),
        read_cards=lambda ids: {key: context for key in ids},
        lookup=lambda *_: [context],
    )
    assert result[0] == [context]
    assert trace["context_extension_ids"] == [context["id"]]
    assert a.focus(trace, result[0]) == {
        "scope_candidates": {"survey": []},
        "remaining_source_gaps": ["survey"],
        "context_extension": ["E1"],
    }

def test_partial_requires_verified_scope_and_actual_demand_not_numeric_certainty():
    r=rate("rate",6);trace={"direct_by_need":{"rate:6":[r["id"]],"rate:12":[r["id"]]},"conflict_ids":[]}
    fact={"kind":"fact","field":"base_rate_pct","evidence_ids":[r["id"]]}
    assert a.conservative_plan_allowed(REQ,trace,[fact])
    assert not a.conservative_plan_allowed(REQ,dict(trace,direct_by_need={"rate:12":[]}),[fact])
    assert not a.conservative_plan_allowed(REQ,trace,[dict(fact,field="product_name")])
    assert not a.conservative_plan_allowed(dict(REQ,need="미래의 수익률을 확정해 줘"),trace,[fact])
    assert not a.conservative_plan_allowed(REQ,dict(trace,conflict_ids=[r["id"]]),[fact])
    kind,check=a.missing_summary(dict(REQ,need="승인되고 수익률을 보장해 줘"))
    assert "미래" in kind and "종단" in check

def test_conditional_field_salvage_uses_only_verified_proposal_text():
    r=rate("rate",6)
    facts=[{"kind":"fact","field":"base_rate_pct","evidence_ids":[r["id"]]}]
    p=workflow.no_evidence(REQ,"O-R1");p["atomic_claims"]=facts
    # Original plan lost one field due to unbound claim. Retain only verified proposal fields.
    original={"id":"A","title":"유효한 조건 안내","description":"검증 전 제안","tradeoff":"확인되지 않은 효과"}
    state={"req":REQ,"config":{"working_graph":"dynamic"},"result":{"alternatives":[original]},
           "adjudication_ok":True,"extract_ok":True,"no_model_abstain":False,
           "segments":[{"section":"alternative:A","field_path":"title:0","segment_id":"S1"},
                       {"section":"alternative:A","field_path":"tradeoff:0","segment_id":"S2"}],
           "ledger":[{"segment_id":"S1","kind":"proposal","status":"not_applicable","hard":False},
                     {"segment_id":"S2","kind":"fact","status":"insufficient","hard":True}]}
    # Structured fact needs text for segment generation.
    facts[0]["text"]="확인된 값"
    p["trace"]["working_graph"]={"mode":"dynamic","policy_version":2,"direct_by_need":{"rate:6":[r["id"]]},"conflict_ids":[]}
    workflow.adaptive_repair(p,state,[])
    assert p["decision"]=="partial" and p["alternatives"][0]["title"]==original["title"]
    assert p["alternatives"][0]["tradeoff"]!=original["tradeoff"]
    assert p["atomic_claims"]==facts

def test_no_search_same_policy_seed_only():
    seed=rate("a",6); added=rate("b",12)
    records={c["id"]:c for c in [seed,added]}
    def lookup(*_):raise AssertionError("no-search policy must not dispatch frontier query")
    result,trace,m=a.prepare(REQ,([seed],[],dict(retrieval_seconds=0)),base=base([seed,added]),
        read_cards=lambda ids:{k:records[k] for k in ids if k in records},lookup=lookup,mode="dynamic_v2_no_search")
    assert trace["mode"]=="dynamic_v2_no_search" and m["focused_queries"]==0
    assert result[0]==[seed] and trace["unresolved_slots"]==["rate:12"]

def test_partial_rejects_missing_second_explicit_measure_even_when_card_present():
    r=rate("same",12);trace={"direct_by_need":{"rate:12":[r["id"]]},"conflict_ids":[]}
    req=dict(REQ,need="12개월 기본금리와 최고금리를 구분해 비교 화면을 설계")
    f={"kind":"fact","field":"base_rate_pct","evidence_ids":[r["id"]]}
    assert not a.conservative_plan_allowed(req,trace,[f])
    assert a.conservative_plan_allowed(req,trace,[f,dict(f,field="max_rate_pct")])

def test_real_workflow_with_adaptive_and_no_search_uses_same_generation_policy():
    seed=rate("a",6);extra=rate("b",12)
    records={c["id"]:c for c in [seed,extra]}
    read=lambda ids:{k:records[k] for k in ids if k in records}
    ontology=base([seed,extra])
    seed_result=([seed],[],dict(retrieval_seconds=0,asof_excluded=0,embedding_input_tokens=0))
    original_prepare=a.prepare
    def prepare(*args,**kw):
        return original_prepare(*args,**kw,lookup=lambda req,n,q:[extra] if n.term=="12" else [])
    seen=[]
    def gen(req,cards,paths,**kw):
        seen.append(([c["id"] for c in cards],kw.get("focus")))
        raw={"decision":"propose","summary":"조건 비교 시안","alternatives":[
               {"id":"A","title":"조건 카드","description":"E999 확인 결과를 확정","tradeoff":"검토","preserve":[],"change":[]},
               {"id":"B","title":"목록 안내","description":"E999 확인 결과를 확정","tradeoff":"검토","preserve":[],"change":[]}],
             "atomic_claims":[{"kind":"fact","text":"","card_id":f"E{i}","field":"base_rate_pct","quote":"3"} for i,c in enumerate(cards,1)],
             "selected":"A","selection_reason":"시안 검토","experiment":{"hypothesis":"이해도 검증","method":"시안 비교","kpi":"이해도","success_criterion":"기준 사전 설정"},"limitations":[],"abstention_reason":""}
        return raw,{"model_id":planner.MODEL,"input_tokens":1,"output_tokens":1,"response_seconds":0}
    def extract(p,seg):
        rows=[]
        for s in seg:
            if (s.get("structured") or {}).get("kind")=="fact":rows.append(verifier.from_structured(s))
            else:
                atom={"statement":s["statement"],"kind":"proposal","subject":"","scope":"","period":"","metric":"","field":"","value":"","unit":""}
                rows.append(verifier.ledger_row(s,atom))
        return rows,True,None
    def adjudicate(rows,seg,src,req):
        return {"decisions":[{"claim_id":r["claim_id"],"status":"not_applicable","reason_code":"qualification_only","evidence":[]} for r in rows if verifier.should_adjudicate(r)],"bank_name":"","bank_evidence_ids":[]},None
    with patch.object(workflow,"v2_graph",return_value=ontology),patch.object(workflow,"read_cards",side_effect=read),patch.object(retrieval,"retrieve",return_value=seed_result),patch.object(a,"prepare",side_effect=prepare),patch.object(planner,"generate",side_effect=gen),patch.object(verifier,"extract_claims",side_effect=extract),patch.object(verifier,"adjudicate",side_effect=adjudicate):
        improved=workflow.run_workflow(REQ,config={"working_graph":"dynamic","trace_metrics":False})
        comparison=workflow.run_workflow(REQ,config={"working_graph":"dynamic_v2_no_search","trace_metrics":False})
    assert seen[0][0]==[seed["id"],extra["id"]] and seen[2][0]==[seed["id"]]
    assert seen[0][1]["scope_candidates"] and seen[2][1]["scope_candidates"]
    assert improved["decision"]=="partial" and comparison["decision"]=="abstain"
    assert "E999" not in json.dumps(improved["alternatives"])
    assert improved["verification"]["final_integrity_safe"]
    assert comparison["telemetry"]["working_graph"]["focused_queries"]==0

def test_static_ranked_extension_no_frontier_context_matching():
    seed=rate("seed",6);extension=rate("ranked",12)
    records={c["id"]:c for c in (seed,extension)}
    def fail(*_):raise AssertionError("no extra query")
    result,trace,m=a.prepare(REQ,([seed],[],dict(retrieval_seconds=0,static_extension_cards=[extension])),
        base=base([seed,extension]),read_cards=lambda ids:{k:records[k] for k in ids if k in records},
        lookup=fail,mode="dynamic_v2_no_search")
    assert trace["seed_ids"]==[seed["id"]] and trace["selected_ids"]==[seed["id"],extension["id"]]
    assert m["focused_queries"]==0 and trace["extension_strategy"]=="static_ranked"
    assert m["new_selected"]==1 and "static_extension_cards" not in result[2]

def test_multi_period_requirements_are_distinct_and_guard_partial():
    req=dict(REQ,need="2024년과 2025년 만족도 수치를 비교해 개선안을 기획")
    survey=[n for n in a.needs(req) if n.route=="survey"]
    assert {n.year for n in survey}=={"2024","2025"}
    t={"direct_by_need":{survey[0].label():[],survey[1].label():["id"]},"conflict_ids":[]}
    assert not a.conservative_plan_allowed(req,t,[{"kind":"fact","field":"measured_value","evidence_ids":["id"]}])
    req["need"]="2024년 12월과 2025년 1월 만족도 수치를 비교해 개선안을 기획"
    assert {(n.year,n.month) for n in a.needs(req) if n.route=="survey"}=={("2024","12"),("2025","1")}

def test_product_variant_not_direct_and_structured_name_precedence():
    req=dict(REQ,target_product="가상청년장기적금",target_institution="가상은행")
    c=card("faq","variant",title="가상청년장기적금플러스의 가입 방법",values={"question":"가입은 어떻게 하나요?","answer":"안내"})
    assert not a.product_match(c,req)
    c["title"]="가상청년장기적금의 가입 방법"
    assert a.product_match(c,req)
    c["values"]["named_product"]="가상청년장기적금플러스"
    assert not a.product_match(c,req)

def test_predicted_effect_is_not_a_partial_plan_promotion():
    req=dict(REQ,need="만족도 수치로 이탈률이 몇 퍼센트 줄지 예측해서 개선안을 기획")
    tr={"direct_by_need":{"survey":["x"]},"conflict_ids":[]}
    fact={"kind":"fact","field":"measured_value","evidence_ids":["x"]}
    assert not a.conservative_plan_allowed(req,tr,[fact])

def test_abstention_names_evidence_needed_for_disaggregated_satisfaction():
    req=dict(REQ,need="은행권 만족도에서 특정 앱 가입 단계의 조사 점수를 계산해줘")
    kind, check=a.missing_summary(req)
    assert "서비스 단계" in kind
    assert all(term in check for term in ("교차 집계표","점수 척도","응답 분모"))

def test_measured_metric_not_umbrella_title_and_cohort_prefilter(tmp_path):
    req=dict(REQ,need="20대 앱 만족도 수치",persona="20대",target_institution="",target_product="")
    good=card("published_indicators","good",title="모바일 앱 만족도 조사")
    good["values"]["population"]="20대 앱 이용자"
    wrong_metric=dict(good,metric="이용 경험",values=dict(good["values"],indicator_name="송금 이용 경험"))
    need=next(n for n in a.needs(req) if n.route=="survey")
    assert a.scope_grade(wrong_metric,req,need)==1
    dbp=tmp_path/"cohort.sqlite"
    rows=[]
    for i in range(50):
        c=card("published_indicators",f"old{i}",title="모바일 앱 만족도 조사")
        c["values"]["population"]="65세 이상 앱 이용자";rows.append(c)
    rows.append(good)
    with sqlite3.connect(dbp) as db:
        db.executescript("CREATE TABLE card(idx INTEGER PRIMARY KEY,id TEXT UNIQUE,payload TEXT); CREATE VIRTUAL TABLE lex USING fts5(words);")
        for idx,c in enumerate(rows):
            db.execute("INSERT INTO card VALUES(?,?,?)",(idx,c["id"],json.dumps(c,ensure_ascii=False)))
            db.execute("INSERT INTO lex(rowid,words) VALUES (?,?)",(idx+1,"모바일 앱 만족도 조사"))
    with patch.object(retrieval,"filenames",return_value=(dbp,None,None)):
        results=a.search(req,need,"모바일 앱 만족도 조사")
    assert results[0]["id"]==good["id"] and len(results)<=a.MAX_HITS

def test_combined_cohorts_do_not_cover_disaggregated_comparison():
    req=dict(REQ,need="20대와 60대의 만족도 수치를 각각 비교하는 개선안을 기획",persona="가상 고객",target_institution="",target_product="")
    needed=[n for n in a.needs(req) if n.route=="survey"]
    assert {n.cohort for n in needed}=={"20대","60대"}
    mixed=card("published_indicators","mixed");mixed["values"]["population"]="20대 및 60대 응답자"
    assert all(a.scope_grade(mixed,req,n)==1 for n in needed)
    single=card("published_indicators","single");single["values"]["population"]="20대 응답자"
    assert [a.scope_grade(single,req,n) for n in needed]==[2,1]
    req["need"]="설문 만족도 개선안을 기획"
    req["persona"]="20대와 60대"
    assert a.scope_grade(mixed,req,a.Need("survey"))==1

def test_proposal_claims_missing_requested_fields_are_partial_not_complete():
    p=workflow.no_evidence(REQ,"O-R1");p["decision"]="propose"
    p["trace"]["working_graph"]={"mode":"dynamic","direct_by_need":{"rate:12":[]}}
    state={"req":REQ,"config":{"working_graph":"dynamic"}}
    s=workflow.adaptive_repair(p,state,[])
    assert p["decision"]=="partial" and s[-1][0]=="limitations"
    assert {workflow.segment_key(x) for x in verifier.segments(p)
            if x["section"]=="limitations" and x["statement"]==p["limitations"][-1]} == {s[-1]}

def test_month_period_pair_is_not_day_or_range_endpoint():
    n=a.Need("survey",year="2026",month="3")
    assert not a.period_matches({"observed_at":"2026-04-03"},n)
    assert a.period_matches({"observed_at":"2026-03-04"},n)
    assert a.period_matches({"observed_at":"2026년 3월"},n)
    assert not a.period_matches({"observed_at":"2024-03 ~ 2026-12"},n)
    assert not a.period_matches({"observed_at":"2026년 1분기"},n)
    for month in range(1,13):
        for requested in range(1,13):
            assert a.period_matches({"observed_at":f"2026-{month:02d}"},a.Need("survey",year="2026",month=str(requested)))==(month==requested)
    assert not a.period_matches({"observed_at":"2026-02-31"},a.Need("survey",year="2026",month="2"))
