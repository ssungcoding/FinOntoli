"""Synthetic-only tests; never call a model or read personal financial records."""
from collections import defaultdict
from copy import deepcopy
from unittest.mock import patch

import pytest

from finontoli import corpus, retrieval, service, verifier, workflow, working_graph as wg

REQ={"mode":"new","need":"앱 만족도와 상품 가입 조건","persona":"가상 고객","target_institution":"가상은행","as_of":"2026-12-31"}

def card(kind,key,bank="가상은행",**changes):
    _,cls,scope,_=corpus.SPECS[kind]
    c=dict(id=f"sem_{kind}:{key}",key=key,view="sem_"+kind,rdf_class=cls,
           dataset_id="D",title="앱 만족도" if kind=="published_indicators" else "가입 조건",
           scope=scope,known_by="2026-12-03",observed_at="2026-11",snapshot_id="f"*64,
           locator="row:"+key,source_url="https://example.org/survey",source_file_id="F",
           measured_subject=bank,text="앱 만족도 · 상품 가입",metric="만족도",value="80",unit="%",
           denominator="50",product_name="",product_id="",effective_from="",effective_to="",
           published_at="2026-12-03",limit="해당 관측만",strength="DIRECT",
           values={"indicator_name":"앱 만족도","population":"가상은행 응답자","sample_n":"50",
                   "denominator_scope":"전체 응답자","measured_value":"80"} if kind=="published_indicators" else {"join_way":"앱"})
    c.update(changes)
    return c

def base(cards):
    ns=retrieval.NS+"id/";d=ns+"Dataset/D"
    nodes={};classes={d:"Dataset"};labels={d:"자료묶음"};edges=defaultdict(list)
    for c in cards:
        row=ns+c["rdf_class"]+"/"+c["key"];nodes[c["key"]]=[row]
        classes[row]=c["rdf_class"];labels[row]=c["title"]
        edges[row]=[("hasDataset",d)]
    return nodes,classes,labels,edges,{},{},{}

def fixture():
    a=card("product_versions","a"); b=card("published_indicators","b")
    records={c["id"]:c for c in (a,b)}
    read=lambda ids:{k:records[k] for k in ids if k in records}
    seed=([a],[],{"retrieval_seconds":0.,"embedding_input_tokens":0,"asof_excluded":0})
    return a,b,read,seed,base([a,b])

def test_graph_changes_next_search_and_planner_selection_only_when_read():
    a,b,read,seed,ontology=fixture();original=deepcopy(ontology)
    def search(slot,q):
        assert "만족도" in q
        return [b] if slot=="survey" else []
    dynamic,trace,metrics=wg.prepare(REQ,seed,mode="dynamic",base=ontology,read_cards=read,lookup=search)
    inert,inert_trace,cost=wg.prepare(REQ,seed,mode="record_only",base=ontology,read_cards=read,
                                    lookup=lambda *_:pytest.fail("record-only did retrieval"))
    assert "survey" in trace["initial_frontier"] and "survey" not in trace["unresolved_slots"]
    assert [c["id"] for c in dynamic[0]]==[a["id"],b["id"]]
    assert inert[:2]==seed[:2] and "survey" in inert_trace["unresolved_slots"]
    assert 0<metrics["focused_queries"]<=wg.MAX_SEARCHES and cost["focused_queries"]==0
    assert [e["seq"] for e in trace["events"]]==list(range(1,len(trace["events"])+1))
    assert ontology==original

def test_no_substitution_or_fake_provenance():
    a,b,read,seed,ontology=fixture()
    for changes in ({"known_by":"2027-01-01"},{"known_by":"2026-00-00"},{"snapshot_id":""},
                    {"scope":"은행별 앱 만족도라고 임의 재해석"},{"rdf_class":"ProductVersion"}):
        g=wg.WorkingGraph(REQ,ontology)
        assert not g.accept(dict(b,**changes)) and not g.cards
    g=wg.WorkingGraph(REQ,ontology); other=dict(b,measured_subject="타은행")
    assert g.accept(other) and "survey" in g.frontier()
    assert not wg.relevant(dict(b,metric="공시",title="비교공시시스템",values={"indicator_name":"시스템 만족도"}),REQ,"survey")
    assert not wg.relevant(b,dict(REQ,target_product="가상적금"),"survey")
    assert not wg.relevant(b,dict(REQ,need="2025년 앱 만족도"),"survey")
    # A search result carrying a made-up ID is never a source.
    selected,_,_=wg.prepare(REQ,seed,mode="dynamic",base=ontology,read_cards=read,
                            lookup=lambda *_:[dict(b,id="invented-id")])
    assert [c["id"] for c in selected[0]]==[a["id"]]
    clean=wg.WorkingGraph(REQ,ontology)
    assert not clean.cards and len(clean.records)==0

def test_same_grain_conflict_not_merged_but_other_period_not_conflict():
    a=card("published_indicators","a"); b=card("published_indicators","b",value="81")
    b["values"]["measured_value"]="81"
    c=card("published_indicators","c",observed_at="2026-10",value="79")
    g=wg.WorkingGraph(REQ,base([a,b,c]));assert g.accept(a)
    assert "survey" not in g.frontier()
    assert g.accept(b) and "survey" in g.frontier() and g.conflicted=={a["id"],b["id"]}
    assert g.accept(c) and "survey" not in g.frontier() and c["id"] not in g.conflicted
    assert c["id"] not in wg.WorkingGraph(REQ,base([c])).cards

def test_absent_schema_or_navigation_only_graph_fails_closed():
    a,b,_,_,ontology=fixture()
    assert not wg.WorkingGraph(REQ,None).accept(a)
    ontology[3].clear()
    assert not wg.WorkingGraph(REQ,ontology).accept(a)
    assert not ontology[3]  # isolated nodes cannot mutate the cached base defaultdict
    assert not wg.relevant(dict(a,effective_from="2027-01-01"),REQ,"product")

def test_dynamic_graph_used_by_public_workflow_before_planner():
    a,b,read,seed,ontology=fixture()
    def planned(req,arm,**kwargs):
        given=kwargs.get("retrieved")
        result=workflow.no_evidence(req,arm)
        result["trace"]["initial_retrieved_ids"]=[c["id"] for c in given[0]] if given else []
        return result
    # Seed retrieval is mocked, but actual compiled workflow, RDF and downstream
    # verification nodes run. Canonical fake source is independent of search hits.
    real_prepare=wg.prepare
    def prepared(*args,**kwargs):
        return real_prepare(*args,lookup=lambda slot,q:[b] if slot=="survey" else [],**kwargs)
    with patch.object(workflow,"v2_graph",return_value=ontology),patch.object(workflow,"read_cards",side_effect=read),patch.object(retrieval,"retrieve",return_value=seed) as search,patch.object(service,"plan",side_effect=planned),patch.object(wg,"prepare",side_effect=prepared):
        baseline=workflow.run_workflow(REQ,config={"working_graph":"static","trace_metrics":False})
        assert search.call_count==0
        dynamic=workflow.run_workflow(REQ,config={"working_graph":"dynamic_v1","trace_metrics":False})
        assert search.call_count==1 and dynamic["trace"]["initial_retrieved_ids"]==[a["id"],b["id"]]
    assert not baseline["trace"].get("working_graph")
    assert baseline["telemetry"]["working_graph"]["mode"]=="static"
    assert "working_graph" in [n["node"] for n in dynamic["workflow_trace"]] and dynamic["telemetry"]["working_graph"]["mode"]=="dynamic_v1"
    assert dynamic["verification"]["version"]==baseline["verification"]["version"]==verifier.VERSION

def test_review_cannot_reintroduce_quarantined_card():
    a,b,read,_,ontology=fixture()
    assert [c["id"] for c in wg.review_gate(REQ,[a,b],ontology,read,{"conflict_ids":[a["id"]]})]==[b["id"]]

def test_invalid_mode_rejected_before_any_retrieval():
    with pytest.raises(ValueError):workflow.run_workflow(REQ,config={"working_graph":"remote"})
    with pytest.raises(ValueError):workflow.run_workflow(REQ,"B1-R1",config={"working_graph":"dynamic"})

def test_cohort_mismatch_or_unknown_is_open_and_graph_search_includes_cohort():
    req=dict(REQ,need="이용자 앱 만족도",persona="모바일뱅킹을 이용하는 20대")
    a=card("published_indicators","old");a["values"]["population"]="65세 이상 앱 이용자"
    b=card("published_indicators","young");b["values"]["population"]="20대 앱 이용자"
    g=wg.WorkingGraph(req,base([a,b]));g.accept(a)
    assert "survey" in g.frontier() and "20대" in g.query("survey")
    assert not wg.relevant(dict(a,values={}),req,"survey")
    assert not wg.relevant(dict(a,values={"population":"20대 포함 전체 앱 이용자"}),req,"survey")
    assert g.accept(b) and "survey" not in g.frontier()
    # A graph that read b but dropped it at the prompt's K cap has not routed it to the planner.
    assert "survey" in g.frontier([a["id"]]) and "survey" not in g.frontier([b["id"]])

def test_quarantine_survives_r1_new_discovery_and_verifier_targeted_retrieval():
    a=card("published_indicators","a")
    b=card("published_indicators","b",value="81");b["values"]["measured_value"]="81"
    c=card("product_versions","product")
    records={v["id"]:v for v in [a,b,c]}
    source=lambda ids:{k:records[k] for k in ids if k in records}
    ontology=base([a,b,c])
    trace={"mode":"dynamic","seen_ids":[a["id"]],"conflict_ids":[],"events":[]}
    # b disagrees with a even when a is not retained in the R1 candidate pool.
    assert wg.review_gate(REQ,[b,c],ontology,source,trace)==[c]
    assert set(trace["conflict_ids"])=={a["id"],b["id"]}
    result=workflow.no_evidence(REQ,"O-R1")
    result["trace"]["working_graph"]=trace
    result["telemetry"]["working_graph"]={}
    state={"result":result,"source":{c["id"]:c},"ledger":[],"req":REQ,"iteration":0,"config":{"working_graph":"dynamic"}}
    with patch.object(workflow,"read_cards",side_effect=source),patch.object(workflow,"v2_graph",return_value=ontology),patch.object(verifier,"targeted_search",return_value=({a["id"]:a},1,[{"source_ids":[a["id"]]}])):
        out=workflow.retrieve_counterevidence(state)
    assert set(out["source"])=={c["id"]} and not out["retrieval_events"][0]["source_ids"]
    assert workflow.has_working_conflict(out["result"])
    assert out["result"]["trace"]["working_graph"]["events"][-1]["stage"]=="targeted_verification"
    assert out["result"]["telemetry"]["working_graph"]["conflicts"]==2
    # If the contradiction arrives for the first time at verification, remove both.
    result["trace"]["working_graph"]={"mode":"dynamic","seen_ids":[a["id"]],"conflict_ids":[],"events":[]}
    state["source"]={a["id"]:a,c["id"]:c}
    with patch.object(workflow,"read_cards",side_effect=source),patch.object(workflow,"v2_graph",return_value=ontology),patch.object(verifier,"targeted_search",return_value=({b["id"]:b},1,[{"source_ids":[b["id"]]}])):
        late=workflow.retrieve_counterevidence(state)
    assert set(late["source"])=={c["id"]} and workflow.has_working_conflict(late["result"])
    # Repair does not present a recommendation based on a contested point estimate.
    with patch.object(workflow,"v2_graph",return_value=ontology):
        fixed=workflow.repair_v2(dict(late,req=REQ,arm="O-R1",ledger=[],config={"working_graph":"dynamic"},segments=[],adjudication_ok=True,extract_ok=True))
    assert fixed["result"]["decision"]=="abstain" and "상충" in fixed["result"]["summary"]
