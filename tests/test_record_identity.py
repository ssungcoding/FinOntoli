"""Counterexamples use invented names, no benchmark data or API."""
import pytest
from finontoli import adaptive_search as a, planner, verifier
from tests.test_adaptive_search import REQ,rate
from tests.test_working_graph import card,base

@pytest.mark.parametrize("kind,route,identity,field,prompt",[
 ("legal_provisions","rule","law_name","provision_text","「바른법」 제7조 조문을 확인"),
 ("faq","faq","question","answer","FAQ “바른문의” 가입 안내를 확인"),
 ("complaint_observations","complaint","category_path","value_raw","민원 '바른항목' 건수를 확인")])
def test_collision_does_not_close_source_gap(kind,route,identity,field,prompt):
    name={"rule":"바른법","faq":"바른문의","complaint":"바른항목"}[route]
    req=dict(REQ,need=prompt,target_product="",target_institution="")
    def make(i,record,known="2026-01-01"):
        return card(kind,i,known_by=known,title=record+" 가입 민원 조문",text=prompt,values={identity:record,field:"가입 근거", "article_number":"제7조"})
    wrong,ok,future=make("wrong","다른기록"),make("witness",name),make("future",name,"2027-01-02")
    items={c["id"]:c for c in (wrong,ok,future)}; n=next(n for n in a.needs(req) if n.route==route)
    assert a.scope_grade(wrong,req,n)==1 and a.scope_grade(ok,req,n)==2
    result,tr,m=a.prepare(req,([wrong],[],{"retrieval_seconds":0}),base=base(items.values()),
        read_cards=lambda ids:{k:items[k] for k in ids},lookup=lambda *args:[future,ok])
    assert [c["id"] for c in result[0]]==[wrong["id"],ok["id"]]
    assert tr["direct_by_need"][n.label()]==[ok["id"]] and m["focused_queries"]==1

def test_number_suffix_and_multiple_names_do_not_collapse():
    req=dict(REQ,need="「가상법」 제7조의2와 「다른법」 제8조 조문",target_product="",target_institution="")
    slots=a.needs(req)
    assert len({n.label() for n in slots})==2  # explicitly bound pairs must not become phantom cross-pairs
    n=next(n for n in slots if n.record=="가상법" and n.article=="제7조의2")
    doc=card("legal_provisions","law",values={"law_name":"가상법","article_number":"제7조","provision_text":"원문"})
    assert a.scope_grade(doc,req,n)==1

def test_context_fidelity_and_real_target_fidelity_remain_distinct():
    req=dict(REQ,need="12개월 기본금리 비교",target_product="가상 정기예금")
    good,other=rate("good",12),rate("other",6)
    draft={"decision":"abstain","atomic_claims":[{"kind":"fact","card_id":"E1","field":"base_rate_pct","quote":"3","text":""}]}
    gd,_=planner.audit(draft,[good],req,qualified_records=True); od,_=planner.audit(draft,[other],req,qualified_records=True)
    assert "직접 관측값으로 확인되지 않음" not in gd[0]["text"]
    assert "직접 관측값으로 확인되지 않음" in od[0]["text"]
    assert all(z["kind"]=="fact" for z in [*gd,*od])
    orig=od[0];row=verifier.structured_ledger({"atomic_claims":[orig]})[0]
    assert not verifier.exact_codes(row,{other["id"]:other},req)[0]
    orig["text"]=orig["text"].split("] ",1)[-1]
    assert "wrong_statement" in verifier.exact_codes(row,{other["id"]:other},req)[0]

def test_historical_service_is_not_current_approval():
    req=dict(REQ,need="2020년 Luma S 지정 기록으로 현재 영업 중인지 확정",target_institution="",target_product="")
    n=next(n for n in a.needs(req) if n.route=="designation")
    event=card("regulatory_designations","x",observed_at="2020-07-10",values={"service_name":"Luma S 서비스(시범)","designation_date":"2020-07-10","interpretation":"공개 지정 기록"})
    assert a.scope_grade(event,req,n)==2
    wrong=dict(event,values=dict(event["values"],service_name="Luma Plus 서비스"))
    assert a.scope_grade(wrong,req,n)==1
    trace={"direct_by_need":{n.label():[event["id"]]}}
    facts=[dict(kind="fact",field="designation_date",evidence_ids=[event["id"]])]
    assert a.uncovered_requirements(req,trace,facts)==["현재 상태의 독립 관측"]



def test_actual_outline_uses_integer_article_and_separate_branch_without_cross_reference_guessing():
    from finontoli.record_identity import article_identity
    def actual(text,**v):
        return {"view":"sem_legal_provisions","values":{"article_number":"7","provision_text":text,**v}}
    assert article_identity(actual("제7조(제목) 본문 및 제2조 참조")) == "제7조"
    assert article_identity(actual("제7조의2(제목) 본문 및 제7조 참조")) == "제7조의2"
    assert article_identity(actual("다른 조문 제7조를 준용한다.")) == ""
    assert article_identity(actual("표제 없는 본문",branch_number="2")) == "제7조의2"
    assert article_identity(actual("표제 없는 본문",branch_number="")) == "제7조"
    assert article_identity(actual("제8조(다른 조문)")) == ""
