"""Unit tests use synthetic public cards and do not access API keys or financial data."""
import unittest
from unittest.mock import patch
from collections import defaultdict
from finontoli import workflow as w, discovery as d, planner

REQ={"mode":"new","persona":"가상 이용자","need":"가입 안내","as_of":"2026-12-31","target_institution":"","target_product":""}
def sample(id="sem_product_versions:synthetic",view="sem_product_versions",subject="가상은행",ds="DSX"):
    return {"id":id,"key":id,"view":view,"title":"합성 상품 가입 안내","scope":"공시 대상","source_url":"https://example.org/source","locator":"row:1","snapshot_id":"fixture","known_by":"2026-12-31","observed_at":"2026-12","published_at":"2026-12-31","effective_from":"","effective_to":"","measured_subject":subject,"unit":"","denominator":"","limit":"상품 가입 안내만","dataset_id":ds,"strength":"DIRECT","values":{"join_way":"앱","interpretation":"공개된 서비스 공지"}}
def fact(c):
    field="interpretation" if c["view"]=="sem_service_notices" else "join_way"
    draft={"decision":"abstain","atomic_claims":[{"kind":"fact","text":"ignored","card_id":"E1","field":field,"quote":c["values"][field]}]}
    return planner.audit(draft,[c],REQ)[0][0]
def outcome(c):
    return {"mode":"new","as_of":REQ["as_of"],"arm":"O-R1","decision":"propose","summary":"가입 안내 개선 제안","atomic_claims":[fact(c)],"alternatives":[{"id":"A","title":"A","description":"안내를 제안","tradeoff":"검증 필요"},{"id":"B","title":"B","description":"문서로 안내","tradeoff":"검증 필요"}],"selected":"A","selection_reason":"제안","experiment":{"hypothesis":"개선 가능성","method":"모의 실험","kpi":"성공률","success_criterion":"실험 전에 기준 고정"},"limitations":[],"abstention_reason":"","evidence_cards":[c],"trace":{"retrieved_ids":[c["id"]],"events":[],"graph_paths":[]},"telemetry":{"model_id":"gpt-6-luna","model_called":True,"tokens":{"input":10,"output":4},"latencies_s":{"generation":1,"total":1},"generation_calls":1,"attempts":1,"call_usage":[]}}
class WorkflowTests(unittest.TestCase):
    def test_independent_fact(self):
        c=sample();p=outcome(c)
        items,issues,removed=w.verify_claims(p,{c["id"]:c},REQ)
        self.assertEqual(items[0]["kind"],"fact");self.assertEqual(issues,[]);self.assertEqual(removed,[])
    def test_citation_id_only_not_enough(self):
        c=sample();p=outcome(c);p["atomic_claims"][0]["text"]="가상은행의 만족도 95%"
        items,issues,removed=w.verify_claims(p,{c["id"]:c},REQ)
        self.assertEqual(items[0]["kind"],"missing");self.assertEqual(len(removed),1)
    def test_asof_gate(self):
        c=sample();p=outcome(c);c["known_by"]="2027-01-01"
        self.assertTrue(w.verify_claims(p,{c["id"]:c},REQ)[2])
    def test_bank_gate_needs_two_direct_bank_sources(self):
        p=sample();b=sample("sem_service_notices:synthetic","sem_service_notices",ds="DSY")
        result=outcome(p);result["atomic_claims"].append(fact(b))
        review={"bank_name":"가상은행","bank_evidence_ids":[p["id"],b["id"]]}
        self.assertTrue(w.gate_bank(review,result,{p["id"]:p,b["id"]:b},{"topic":"가입"} )["supported"])
        b["measured_subject"]="다른은행"
        self.assertFalse(w.gate_bank(review,result,{p["id"]:p,b["id"]:b},{"topic":"가입"})["supported"])
        b["measured_subject"]="가상은행";b["strength"]="CASE"
        self.assertFalse(w.gate_bank(review,result,{p["id"]:p,b["id"]:b},{"topic":"가입"})["supported"])
    def test_no_evidence_no_paid_calls(self):
        with patch.object(d,"find_opportunity",return_value=None),patch.object(w.service,"plan",side_effect=AssertionError("unnecessary call")),patch.object(w,"semantic_review",side_effect=AssertionError("unnecessary call")):
            p=w.run_workflow({"mode":"discovery","as_of":REQ["as_of"]})
        self.assertEqual(p["decision"],"abstain");self.assertIsNone(p["planning_document"]);self.assertFalse(p["telemetry"]["model_called"])
    def test_graph_pass(self):
        c=sample();mock_usage={"model_id":"gpt-6-luna","input_tokens":3,"output_tokens":2,"response_seconds":1}
        with patch.object(w.service,"plan",return_value=outcome(c)),patch.object(w,"read_cards",return_value={c["id"]:c}),patch.object(w,"semantic_review",return_value=({"issues":[],"bank_name":"","bank_evidence_ids":[]},mock_usage)):
            p=w.run_workflow_v1(REQ)
        self.assertEqual(p["verification"]["status"],"passed");self.assertEqual(p["verification"]["verified_claim_count"],1)
        self.assertEqual(p["telemetry"]["generation_calls"],2);self.assertEqual(p["workflow_trace"][-2]["node"],"verify_evidence")
    def test_conditional_rewrite(self):
        c=sample()
        with patch.object(w.service,"plan",return_value=outcome(c)),patch.object(w,"read_cards",return_value={c["id"]:c}),patch.object(w,"semantic_review",return_value=({"issues":[{"section":"alternative:A","reason":"확정 오류"}],"bank_name":"","bank_evidence_ids":[]},None)):
            p=w.run_workflow_v1(REQ)
        self.assertEqual(p["decision"],"partial");self.assertEqual(p["selected"],"B")
        self.assertIn("revise_or_abstain",[e["node"] for e in p["workflow_trace"]])
    def test_unavailable_verifier_honest(self):
        c=sample()
        with patch.object(w.service,"plan",return_value=outcome(c)),patch.object(w,"read_cards",return_value={c["id"]:c}),patch.object(w,"semantic_review",return_value=(None,None)):
            p=w.run_workflow_v1(REQ)
        self.assertEqual(p["decision"],"partial");self.assertEqual(p["verification"]["status"],"unavailable")
    def test_discovery_graph_routes_and_cutoff(self):
        ns=d.retrieval.NS+"id/";t=ns+"PlanningTopic/T04";ds=ns+"Dataset/DSX"
        e=defaultdict(list,{t:[("topicRoutesDataset",ds)]});g=({}, {t:"PlanningTopic"}, {t:"디지털 가입",ds:"공개데이터"},e,{ds:[t]}, {},{})
        c=sample("sem_service_notices:s","sem_service_notices");c["values"]["interpretation"]="공개 공지"
        op=d.find_opportunity(REQ,signal_cards=[c,c],graph=g)
        self.assertEqual(op["source_count"],1);self.assertEqual(op["graph_paths"][0]["type"],"design_route_not_fact")
        c["known_by"]="2027-01-01";self.assertIsNone(d.find_opportunity(REQ,signal_cards=[c],graph=g))
if __name__=="__main__":unittest.main()

