"""No secrets, no live API calls and no private source data in tests."""
import unittest
from unittest.mock import patch
from finontoli import service, corpus, planner, retrieval
R={"mode":"new","as_of":"2026-12-31","persona":"가상 고객","need":"기획"}
def card():
    return {"id":"sem_survey_answer_distribution:synthetic","key":"synthetic","view":"sem_survey_answer_distribution","rdf_class":"SurveyObservation","title":"합성 문항","text":"합성 자료","source_url":"https://example.org/source","locator":"row:2","snapshot_id":"abc","observed_at":"2025","known_by":"2026-12-30","scope":"조사 응답자","measured_subject":"합성 조사","scope_id":"example","values":{"answer_raw":"긍정","answer_record_share_pct":"25","nonblank_answer_record_count":"40"},"unit":"건","denominator":"40","product_id":"","product_name":"","dataset_id":"DS0","limit":"다른 기관의 고객이 아님"}
def draft():
    return {"decision":"partial","summary":"가설입니다.","atomic_claims":[{"kind":"fact","text":"아무 기관이나 가능","card_id":"E1","field":"answer_record_share_pct","quote":"25"}],"alternatives":[{"id":"A","title":"앱 도움말","preserve":["조건"],"change":["도움말"]},{"id":"B","title":"방문 상담","preserve":["조건"],"change":["분기"]}],"selected":"A","selection_reason":"검증 우선","experiment":{"kpi":"이해도"},"limitations":[],"abstention_reason":""}
class CoreTests(unittest.TestCase):
    def test_asof_format(self):
        for value in ["2026-02-30","20261230","bad"]:
            with self.assertRaises(ValueError):service.normalize(dict(R,as_of=value))
    def test_request_drops_private_fields(self):
        normalized=service.normalize(dict(R,persona="가상 010-1234-5678",gold=[123],api_key="S"))
        self.assertNotIn("gold",normalized);self.assertNotIn("api_key",normalized);self.assertNotIn("1234",normalized["persona"])
    def test_redesign_form(self):
        with self.assertRaises(ValueError):service.normalize(dict(R,mode="redesign"))
    def test_roles(self):
        with self.assertRaises(TypeError):service.plan(R, arm="B1-R0")
        with self.assertRaises(ValueError):service.plan(R,config={"working_graph":"dynamic"})
    def test_scoped_exact_claim(self):
        facts,flags=planner.audit(draft(),[card()],R)
        self.assertFalse(flags);self.assertEqual(facts[0]["unit"],"%");self.assertEqual(facts[0]["denominator"],"40")
        self.assertIn("긍정",facts[0]["text"]);self.assertNotIn("아무 기관",facts[0]["text"]);self.assertEqual(facts[0]["scope_limit"],"다른 기관의 고객이 아님")
    def test_ungrounded_fact_downgraded(self):
        for col,val in [("quote","99"),("card_id","E42"),("field","unknown")]:
            x=draft();x["atomic_claims"][0][col]=val
            claims,flags=planner.audit(x,[card()],R)
            self.assertEqual(claims[0]["kind"],"missing");self.assertTrue(flags)
    def test_public_url(self):
        self.assertEqual(retrieval.safe_url("https://drive.google.com/file/fake"),"")
        self.assertEqual(retrieval.safe_url("https://a.example/?no=7&authKey=hidden#secret"),"https://a.example/?no=7")
    def test_temporal_visibility(self):
        for known in ["",None,"2027-01-01"]:self.assertFalse(retrieval.eligible(dict(card(),known_by=known),R["as_of"]))
    def test_period_end(self):
        self.assertEqual(corpus.date_value("202402"),"2024-02-29");self.assertEqual(corpus.date_value("2026"),"2026-12-31")
    def test_eligibility_prevents_api_generation(self):
        with patch.object(retrieval,"retrieve",return_value=([],[],{"candidate_count":1,"asof_excluded":1,"retrieval_seconds":0,"embedding_input_tokens":0})),patch.object(planner,"generate",side_effect=AssertionError("must not generate")):
            p=service.plan(R,config={"trace_metrics":False})
        self.assertEqual(p["decision"],"abstain");self.assertFalse(p["telemetry"]["model_called"]);self.assertFalse(p["evidence_cards"])
    def test_no_private_links_in_public_cards(self):
        c=card();c["snapshot_url"]="https://drive.google.com/private"
        self.assertNotIn("snapshot_url",service.ui_card(c))
    def test_resolved_real_paths_injected_not_fabricated(self):
        from collections import defaultdict
        c=card();n="urn:obs";d=retrieval.NS+"id/Dataset/DS0";q="urn:q"
        ed=defaultdict(list,{n:[("hasDataset",d),("surveyQuestion",q)]})
        data=({c["id"]:[n]},{n:"SurveyObservation"},{n:"obs",d:"ds",q:"문항"},ed,{}, {},{})
        p=retrieval.paths_for(c,data,set());self.assertIn(("surveyQuestion",q),[(a["predicate"],a["object_iri"]) for a in p])
        c["dataset_id"]="OTHER";self.assertEqual(retrieval.paths_for(c,data,set()),[])
    def test_schema_strict_object(self):
        self.assertEqual(planner.SCHEMA["type"],"object");self.assertFalse(planner.SCHEMA["additionalProperties"]);self.assertEqual(set(planner.SCHEMA["required"]),set(planner.SCHEMA["properties"]))
if __name__=="__main__":unittest.main()

