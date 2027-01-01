"""Independent adversarial evidence verifier QA. All inputs are synthetic, no model calls."""
import copy
import json
import sqlite3
from finontoli import verifier as v, planner

REQ={"mode":"new","as_of":"2026-12-31","persona":"가상 고객","need":"가입 안내"}

def card(cid="sem_product_rate_comparison:test", subject="가상은행", title="A상품", base="3.5", term="12", dataset="SYNTH-A"):
    return {"id":cid,"view":"sem_product_rate_comparison","key":cid,"rdf_class":"RateOption",
            "source_url":"https://example.org/official","locator":"synthetic row","snapshot_id":"synthetic-hash",
            "source_file_id":"synthetic-file","dataset_id":dataset,"known_by":"2026-12-31",
            "observed_at":"2026-12","published_at":"2026-12-31","effective_from":"","effective_to":"",
            "measured_subject":subject,"scope":"상품 버전별 금리 옵션","title":title,"text":title,
            "unit":"%","denominator":"","limit":"synthetic scope only","strength":"DIRECT",
            "values":{"product_name":title,"base_rate_pct":base,"deposit_term_months":term,"join_way":"앱","description":"가"*420}}

def atom(statement,kind="fact",**kw):
    a={"statement":statement,"kind":kind,"subject":"","scope":"","period":"","field":"","metric":"","value":"","unit":""}
    a.update(kw);return a

def row(statement,kind="fact",**kw):
    s={"segment_id":"synthetic-segment","section":"summary","field_path":"summary","statement":statement,"structured":None}
    return v.ledger_row(s,atom(statement,kind,**kw))

def vote(r,proof,status="supported"):
    return {"decisions":[{"claim_id":r["claim_id"],"status":status,"reason_code":"supported_by_context","evidence":[proof]}],"bank_name":"","bank_evidence_ids":[]}

def test_extraction_cannot_hide_fact_after_safe_proposal():
    text="가입 안내를 제안하며 실제 고객 만족도가 95% 향상되었다."
    seg=v.segments({"summary":text})
    assert len(seg)==1
    output={"segments":[{"segment_id":seg[0]["segment_id"],"atoms":[atom("가입 안내를 제안",kind="proposal")]}]}
    rows,ok=v.extraction_rows(seg,output)
    assert not ok or any("95%" in x["statement"] for x in rows), "Omitted factual text must fail coverage or be explicitly verified"

def test_proof_cannot_use_different_field():
    c=card()
    r=row("가상은행 A상품 12개월 기본금리는 3.5%다",subject="가상은행",scope=c["scope"],period=c["observed_at"],field="base_rate_pct",value="3.5",unit="%")
    r["candidate_ids"]=[c["id"]]
    assert not v.proof_valid(r,{"card_id":c["id"],"field":"join_way","quote":"앱"},{c["id"]:c},REQ)
    assert v.proof_valid(r,{"card_id":c["id"],"field":"base_rate_pct","quote":"3.5"},{c["id"]:c},REQ)

def test_proof_rejects_wrong_subject_even_if_field_is_unknown():
    c=card(subject="다른은행")
    r=row("가상은행의 상품 가입 경로는 앱이다",subject="가상은행")
    r["candidate_ids"]=[c["id"]]
    assert not v.proof_valid(r,{"card_id":c["id"],"field":"join_way","quote":"앱"},{c["id"]:c},REQ)

def test_proof_does_not_truncate_fabricated_quote_suffix():
    c=card()
    r=row("합성 문서 내용")
    r["candidate_ids"]=[c["id"]]
    assert not v.proof_valid(r,{"card_id":c["id"],"field":"description","quote":"가"*420+"존재하지 않는 내용"},{c["id"]:c},REQ)

def test_malformed_adjudication_fails_closed_not_exception():
    c=card()
    r=row("가입 경로는 앱")
    r["candidate_ids"]=[c["id"]];r["hard"]=False
    proposal=vote(r,{"card_id":c["id"],"field":"join_way","quote":"앱"})
    proposal["decisions"][0]["claim_id"]=[]
    rows,ok=v.apply_adjudication([r],proposal,{c["id"]:c},REQ)
    assert not ok and rows[0]["status"]!="supported"

def test_malformed_nested_proof_does_not_approve():
    c=card()
    r=row("가입 경로는 앱")
    r["candidate_ids"]=[c["id"]];r["hard"]=False
    rows,ok=v.apply_adjudication([r],vote(r,{"card_id":[],"field":"join_way","quote":"앱"}),{c["id"]:c},REQ)
    assert not ok or rows[0]["status"]!="supported"

def test_same_bank_other_product_is_not_hard_contradiction():
    c=card(title="B상품",base="3.0")
    r=row("가상은행 A상품의 12개월 기본금리는 4.0%다",subject="가상은행",scope=c["scope"],period=c["observed_at"],field="base_rate_pct",value="4.0",unit="%")
    b=v.bind_claims([r],{c["id"]:c},REQ)[0]
    assert not (b["hard"] and "wrong_value" in b["reason_codes"]), "Another product's value cannot contradict A product"

def test_exact_valid_structured_fact_retained_and_bad_period_rejected():
    c=card()
    d={"decision":"abstain","atomic_claims":[{"kind":"fact","text":"","card_id":"E1","field":"base_rate_pct","quote":"3.5"}]}
    good=planner.audit(d,[c],REQ)[0][0]
    good_rows=v.structured_ledger({"atomic_claims":[good]})
    valid=v.bind_claims(good_rows,{c["id"]:c},REQ)[0]
    assert not valid["hard"] and valid["status"]=="supported"
    bad=copy.deepcopy(good);bad["period"]="2027-01"
    invalid=v.bind_claims(v.structured_ledger({"atomic_claims":[bad]}),{c["id"]:c},REQ)[0]
    assert invalid["hard"] and "wrong_period" in invalid["reason_codes"]


def draft(c,*,unsafe=False,decision="propose"):
    fact=planner.audit({"decision":"abstain","atomic_claims":[{"kind":"fact","text":"","card_id":"E1","field":"base_rate_pct","quote":c["values"]["base_rate_pct"]}]},[c],REQ)[0][0]
    return {"mode":"new","as_of":REQ["as_of"],"arm":"O-R1","decision":decision,
            "summary":"가상은행 고객 만족도 95% 향상이 입증되었다." if unsafe else "가입 안내 개선을 제안한다.",
            "atomic_claims":[fact],"alternatives":[{"id":"A","title":"가입 안내","description":"가입 안내를 개선하자.","tradeoff":"검증 필요"},{"id":"B","title":"문서 안내","description":"문서 안내를 제안한다.","tradeoff":"검증 필요"}],
            "selected":"A","selection_reason":"후속 검증을 제안한다.","experiment":{"hypothesis":"개선 가능성","method":"모의 실험","kpi":"성공률","success_criterion":"실험 전에 기준을 고정한다."},
            "limitations":[],"abstention_reason":"가상 고객 만족도가 95% 향상되었다." if unsafe and decision=="abstain" else "",
            "evidence_cards":[copy.deepcopy(c)],"trace":{"retrieved_ids":[c["id"]],"events":[],"graph_paths":[]},
            "telemetry":{"model_id":planner.MODEL,"model_called":True,"tokens":{"input":10,"output":4,"query_embedding_input":0},"latencies_s":{"generation":1,"total":1},"generation_calls":1,"attempts":1,"call_usage":[]}}

def fake_extract(result,seg=None):
    seg=v.segments(result) if seg is None else seg
    rows=[]
    for s in seg:
        if (s.get("structured") or {}).get("kind")=="fact":
            rows.append(v.from_structured(s))
        else:
            text=s["statement"]
            rows.append(v.ledger_row(s,atom(text,"fact" if "95%" in text else "proposal")))
    return rows,True,None

def fake_adjudicate(rows,seg,src,req):
    decisions=[]
    for r in rows:
        if hasattr(v,"should_adjudicate"):
            if not v.should_adjudicate(r):continue
        elif r.get("hard"):continue
        if r.get("original"):
            decisions.append({"claim_id":r["claim_id"],"status":"supported","reason_code":"supported_by_context",
                              "evidence":[{"card_id":r["evidence_ids"][0],"field":r["field"],"quote":r["original"]["source_quote"]}]})
        elif r["kind"]=="fact":
            decisions.append({"claim_id":r["claim_id"],"status":"insufficient","reason_code":"model_insufficient","evidence":[]})
        else:
            decisions.append({"claim_id":r["claim_id"],"status":"not_applicable","reason_code":"qualification_only","evidence":[]})
    return {"decisions":decisions,"bank_name":"","bank_evidence_ids":[]},None

def qa_mocks(monkeypatch,c):
    from finontoli import workflow as w
    monkeypatch.setattr(w,"read_cards",lambda ids:{c["id"]:c} if c["id"] in ids else {})
    monkeypatch.setattr(w,"v2_graph",lambda:None)
    monkeypatch.setattr(v,"extract_claims",fake_extract)
    monkeypatch.setattr(v,"adjudicate",fake_adjudicate)
    monkeypatch.setattr(v,"targeted_search",lambda *args:({},0,[]))
    def never(*args,**kwargs):raise AssertionError("Verification-only test must not call planner")
    monkeypatch.setattr(w.service,"plan",never)
    return w

def test_verification_only_rebinds_actual_display_source(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);p=draft(c)
    p["evidence_cards"][0]["source_url"]="https://example.org/incorrect"
    out=w.verify_existing(p,REQ,config={"max_iterations":0})
    assert out["decision"]=="propose"
    assert out["evidence_cards"][0]["source_url"]==c["source_url"]
    assert out["verification"]["final_reverified"]
    assert len(out["atomic_claims"])==1 and out["atomic_claims"][0]["kind"]=="fact"

def test_unavailable_reviewer_removes_unverified_proposal(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c)
    monkeypatch.setattr(v,"adjudicate",lambda *a:(None,None))
    out=w.verify_existing(draft(c,unsafe=True),REQ,config={"max_iterations":1})
    assert out["decision"]=="abstain" and not out["alternatives"]
    assert "95%" not in out["summary"] and out["verification"]["status"]=="unavailable"
    assert any(x["kind"]=="fact" for x in out["atomic_claims"]), "Valid canonical facts can survive safe abstention"

def test_bounded_search_rejudges_and_removes_unsupported_prose(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);calls=[];search=[]
    def judge(*args):
        calls.append(len(args[0]));return fake_adjudicate(*args)
    def retrieve(*args):
        search.append(True);return {},1,[]
    monkeypatch.setattr(v,"adjudicate",judge)
    monkeypatch.setattr(v,"targeted_search",retrieve)
    out=w.verify_existing(draft(c,unsafe=True),REQ,config={"max_iterations":99})
    nodes=[e["node"] for e in out["workflow_trace"]]
    assert len(calls)==2 and len(search)==1
    assert nodes.count("targeted_retrieval")==1 and nodes.count("bind_evidence")==2 and nodes.count("adjudicate_claims")==2
    assert out["verification"]["iterations"]==1 and out["verification"]["verifier_calls"]<=3
    assert out["verification"]["final_reverified"] and out["decision"] in {"partial","abstain"}
    assert "95%" not in out["summary"]
    assert any(x["kind"]=="fact" for x in out["atomic_claims"]), "Do not remove supported facts to inflate safety"
    assert "95%" not in str(out["workflow_trace"]), "Trace event text must not contain raw assertion"

def test_scoped_review_keeps_existing_verdicts_when_search_finds_nothing(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);calls=[]
    def judge(*args):
        calls.append(args[0])
        return fake_adjudicate(*args)
    monkeypatch.setattr(v,"adjudicate",judge)
    monkeypatch.setattr(v,"search_claim_gaps",lambda *args:({},1,[]))

    result=w.verify_existing(draft(c,unsafe=True),REQ,config={"scoped_review":True})

    assert len(calls)==1
    assert result["verification"]["verifier_calls"]==2
    assert result["verification"]["history"][0]["claims"]==result["verification"]["history"][1]["claims"]
    assert result["verification"]["final_reverified"]
    assert result["decision"]=="partial" and len(result["alternatives"])==2
    assert "95%" not in result["summary"]

def test_scoped_review_only_sends_changed_candidates_and_fails_closed(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);calls=[]
    extra=card(cid="sem_published_indicators:survey",subject="다른기관",title="고객 만족도 향상")
    extra["text"]="고객 만족도 향상 조사"
    def judge(rows,*args):
        calls.append(rows)
        if len(calls)==1:return fake_adjudicate(rows,*args)
        return None,None
    monkeypatch.setattr(v,"adjudicate",judge)
    monkeypatch.setattr(v,"search_claim_gaps",lambda *args:({extra["id"]:extra},1,[]))

    result=w.verify_existing(draft(c,unsafe=True),REQ,config={"scoped_review":True})

    assert len(calls)==2
    assert [r["statement"] for r in calls[1]]==["가상은행 고객 만족도 95% 향상이 입증되었다."]
    assert result["decision"]=="partial" and len(result["alternatives"])==2
    assert "95%" not in result["summary"]
    assert result["verification"]["final_reverified"]
    assert result["verification"]["semantic_review"]=="unavailable"

def test_claim_gap_search_filters_scope_before_the_lexical_limit(tmp_path,monkeypatch):
    db=tmp_path/"cards.sqlite"
    valid=card(cid="sem_product_rate_comparison:valid",title="청년예금")
    wrong=[card(cid=f"sem_product_rate_comparison:other-{i}",title="다른예금") for i in range(55)]
    future=dict(valid,id="sem_product_rate_comparison:future",known_by="2027-01-01")
    with sqlite3.connect(db) as con:
        con.executescript("CREATE TABLE card(idx INTEGER PRIMARY KEY,payload TEXT); CREATE VIRTUAL TABLE lex USING fts5(words);")
        for i,item in enumerate([*wrong,future,valid]):
            con.execute("INSERT INTO card VALUES(?,?)",(i,json.dumps(item,ensure_ascii=False)))
            con.execute("INSERT INTO lex(rowid,words) VALUES(?,?)",(i+1,"청년예금 기본금리"))
    monkeypatch.setattr(v.retrieval,"filenames",lambda:(db,None,None))
    r=row("청년예금 12개월 기본금리 3.5%",subject="청년예금",period="2026년 12월",field="base_rate_pct")
    r["hard"]=False

    added,searches,events=v.search_claim_gaps([r],REQ,{},None)

    assert searches==1
    assert list(added)==events[0]["source_ids"]==[valid["id"]]

def test_period_normalization_preserves_precision_and_month_12():
    assert v.period_key("2026-12")==v.period_key("2026년 12월")=="2026-12"
    assert v.period_key("2026-12-01")==v.period_key("2026년 12월 1일")=="2026-12-01"
    assert v.period_key("2026년")=="2026"
    assert v.period_key("2026년 1월 2일")!="2026-12"

def test_abstaining_input_does_not_leak_unsafe_prose_or_call_model(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c)
    def never(*args,**kwargs):raise AssertionError("Abstaining source check should use no semantic API")
    monkeypatch.setattr(v,"extract_claims",never);monkeypatch.setattr(v,"adjudicate",never)
    out=w.verify_existing(draft(c,unsafe=True,decision="abstain"),REQ,config={"max_iterations":1})
    assert out["decision"]=="abstain" and not out["alternatives"]
    assert "95%" not in out["summary"] and "95%" not in out["abstention_reason"]

def test_final_gate_rejects_new_uncertified_sentence(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);original=w.repair_v2
    def inject(state):
        result=original(state)
        result["result"]["summary"]="최종 수정에서 새로 95% 향상을 주장한다."
        return result
    monkeypatch.setattr(w,"repair_v2",inject)
    out=w.verify_existing(draft(c),REQ,config={"max_iterations":0})
    assert out["decision"]=="abstain" and "95%" not in out["summary"]
    assert any("final_integrity_failed" in x.get("reason_codes",[]) for x in out["verification"]["issues"])

def test_final_gate_rejects_transfer_between_design_fields(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);original=w.repair_v2
    def relocate(state):
        result=original(state)
        alternative=result["result"]["alternatives"][0]
        alternative["description"]=alternative["title"]
        return result
    monkeypatch.setattr(w,"repair_v2",relocate)
    out=w.verify_existing(draft(c),REQ,config={"max_iterations":0})
    assert out["decision"]=="abstain"
    assert any("final_integrity_failed" in x.get("reason_codes",[]) for x in out["verification"]["issues"])

def test_partial_design_keeps_verified_fields_with_one_uncovered_rate(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);original=w.repair_v2
    proposal=draft(c)
    proposal["trace"]["working_graph"]={"mode":"dynamic","conflict_ids":[],
                                       "direct_by_need":{"rate:12":[c["id"]]}}
    unsafe="만족도가 95% 향상되었다."
    proposal["alternatives"][0]["tradeoff"]=unsafe
    proposal["alternatives"][0]["change"]=[unsafe,"두 금리의 안내 항목을 분리한다."]
    proposal["alternatives"][1]["tradeoff"]=unsafe
    request=dict(REQ,need="12개월 기본금리와 최고금리를 비교하는 화면을 기획해줘.")
    def use_graph_repair(state):
        return original(dict(state,config=dict(state["config"],working_graph="dynamic")))
    monkeypatch.setattr(w,"repair_v2",use_graph_repair)

    out=w.verify_existing(proposal,request,config={"max_iterations":0})

    assert out["decision"]=="partial" and [a["id"] for a in out["alternatives"]]==["A","B"]
    assert out["alternatives"][0]["change"]==["두 금리의 안내 항목을 분리한다."]
    assert all("95%" not in str(a) for a in out["alternatives"])
    assert out["alternatives"][1]["description"]==proposal["alternatives"][1]["description"]
    assert out["verification"]["final_reverified"]
    assert not any("final_integrity_failed" in x.get("reason_codes",[]) for x in out["verification"]["issues"])

def test_actual_stategraph_has_bounded_retrieval_and_reverification_edges():
    from finontoli import workflow as w
    graph=w.build_workflow(verify_only=True).get_graph()
    edges={(e.source,e.target) for e in graph.edges}
    for pair in [("__start__","extract_claims"),("extract_claims","bind_evidence"),("bind_evidence","adjudicate_claims"),
                 ("adjudicate_claims","targeted_retrieval"),("targeted_retrieval","bind_evidence"),
                 ("adjudicate_claims","repair_or_abstain"),("repair_or_abstain","reverify_final"),
                 ("reverify_final","finalize"),("finalize","__end__")]:
        assert pair in edges, pair
    assert v.MAX_ITERATIONS==1 and v.MAX_RETRIEVALS==4 and v.MAX_VERIFIER_CALLS==3


def test_same_bank_different_product_same_value_is_not_proof():
    c=card(title="B상품",base="3.5")
    r=row("가상은행 A상품의 12개월 기본금리는 3.5%다",subject="가상은행",scope=c["scope"],period=c["observed_at"],field="base_rate_pct",value="3.5",unit="%")
    r["candidate_ids"]=[c["id"]]
    assert not v.proof_valid(r,{"card_id":c["id"],"field":"base_rate_pct","quote":"3.5"},{c["id"]:c},REQ)
    a=card(title="A상품",base="3.5")
    assert v.proof_valid(r,{"card_id":a["id"],"field":"base_rate_pct","quote":"3.5"},{a["id"]:a},REQ)

def test_single_character_negation_cannot_be_omitted():
    text="가입 안 한다"
    seg=v.segments({"summary":text})
    raw={"segments":[{"segment_id":seg[0]["segment_id"],"atoms":[atom("가입","proposal"),atom("한다","proposal")]}]}
    rows,ok=v.extraction_rows(seg,raw)
    assert not ok or any("안" in x["statement"] for x in rows), "Negation omitted by extraction changes the meaning"

def test_zero_facts_not_exposed_as_verified_success(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);d=draft(c,decision="abstain")
    d["atomic_claims"]=[];d["evidence_cards"]=[]
    out=w.verify_existing(d,REQ,config={"max_iterations":0})
    assert out["decision"]=="abstain"
    assert out["verification"]["verified_claim_count"]==0
    assert out["verification"]["status"]!="passed"
    assert not out["verification"]["final_reverified"], "Vacuous all([]) must not imply verification of evidence"

def test_dangling_alias_is_not_retained_in_final_prose(monkeypatch):
    c=card();w=qa_mocks(monkeypatch,c);d=draft(c)
    d["summary"]="근거 E999를 참고해 가입 안내를 개선할 것을 제안한다."
    out=w.verify_existing(d,REQ,config={"max_iterations":0})
    assert out["decision"] in {"partial","abstain"} and "E999" not in out["summary"]


def test_cross_ledger_same_observation_slice_conflict_blocks_single_conclusion(monkeypatch):
    from finontoli import workflow as w
    a=card("sem_product_rate_comparison:a",title="A상품",base="3.5",dataset="SRC-A")
    b=card("sem_product_rate_comparison:b",title="A상품",base="4.0",dataset="SRC-B")
    d=draft(a)
    raw={"decision":"abstain","atomic_claims":[
        {"kind":"fact","text":"","card_id":"E1","field":"base_rate_pct","quote":"3.5"},
        {"kind":"fact","text":"","card_id":"E2","field":"base_rate_pct","quote":"4.0"}]}
    facts=planner.audit(raw,[a,b],REQ)[0]
    assert len(facts)==2 and len({x["id"] for x in facts})==2
    d["atomic_claims"]=facts;d["evidence_cards"]=[a,b]
    source={a["id"]:a,b["id"]:b}
    qa_mocks(monkeypatch,a)
    monkeypatch.setattr(w,"read_cards",lambda ids:{k:source[k] for k in ids if k in source})
    out=w.verify_existing(d,REQ,config={"max_iterations":0})
    assert out["decision"] in {"partial","abstain"}
    assert "상충" in out["summary"] or any("source_discrepancy" in x.get("reason_codes",[]) for x in out["verification"]["issues"])
    assert len([x for x in out["atomic_claims"] if x["kind"]=="fact"])==2, "Keep valid source observations but do not assert one conclusion"

def test_bank_selected_pair_must_use_independent_sources():
    from finontoli import workflow as w
    a=card("sem_product_rate_comparison:a",dataset="SRC-A")
    a["title"]="가입절차안내"; a["text"]="가입절차안내"
    b=card("sem_service_notices:b",dataset="SRC-A")
    b["view"]="sem_service_notices"; b["title"]="가입절차안내"; b["text"]="가입절차안내"
    c=card("sem_regulatory_design_review:c",dataset="SRC-B")
    c["view"]="sem_regulatory_design_review";c["title"]="가입절차안내";c["text"]="가입절차안내"
    source={x["id"]:x for x in (a,b,c)}
    result={"atomic_claims":[{"kind":"fact","evidence_ids":[x["id"]]} for x in (a,b,c)],
            "alternatives":[{"id":"A","title":"가입절차안내","description":"가입절차안내"}],"selected":"A"}
    review={"bank_name":"가상은행","bank_evidence_ids":list(source)}
    assert not w.gate_bank_v2(review,result,source,{"topic":"가입절차안내"})["supported"]
    b["dataset_id"]="SRC-B"
    assert w.gate_bank_v2(review,result,source,{"topic":"가입절차안내"})["supported"]
