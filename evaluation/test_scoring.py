"""No live API calls, private source files, credentials or user scenarios are needed."""
import unittest
from .scoring import exact_refs,pair_ci,ratio,score
class AuditTest(unittest.TestCase):
    def setUp(self):
        self.card={"values":{"count":"7"},"known_by":"2025-03-31","scope":"topic","measured_subject":"class A","observed_at":"2025-03","unit":"sample","locator":"R0","snapshot_id":"sample-hash","source_url":"https://example.org/facts"}
        self.claim=dict(id="C1",kind="fact",text="In group A: 7 samples",field="count",value="7",scope="topic",measured_subject="class A",period="2025-03",unit="sample",source_quote="7",evidence_ids=["source:1"])
    def test_no_credit_from_bare_citation(self):
        for key,v in (("source_quote",""),("measured_subject","B"),("value","8"),("period","2025-06"),("scope","other"),("unit","%")):
            self.assertFalse(exact_refs({**self.claim,key:v},{"source:1":self.card},"2025-12-31")[0][1],key)
        self.assertTrue(exact_refs(self.claim,{"source:1":self.card},"2025-12-31")[0][1])
        self.assertFalse(exact_refs(self.claim,{"source:1":self.card},"2025-01-01")[0][1])
    def test_zero_denominator_is_not_perfect(self):
        self.assertIsNone(ratio(0,0))
    def test_ci_pairs_tasks(self):
        rows=[dict(arm=a,stratum="N",case_id=t,metric=v) for a,t,v in (("x","1",1),("y","1",0),("x","2",1),("y","3",0))]
        out=pair_ci(rows,"x","y","metric",100)
        self.assertEqual((out["n_paired"],out["ci95"]),(1,[1,1]))
    def test_mismatch_unlinked_and_missing_case(self):
        task={"id":"synthetic","input":{"as_of":"2025-12-31"}};gold={"stratum":"N","anchors":[{"card":"source:1"}]}
        verdict=dict(facts=[dict(claim_id="C1",entailed=True,scope_time_applicable=True,scope_error=False,time_error=False,value_error=False,serious_error=False)],extra_assertions=[dict(scope_time_applicable=True,scope_error=True,time_error=False,serious_error=True)],gold_facts=[dict(i=0,supported=True,claim_ids=["C1"])],withheld_target=False,reason_correct=False,actionable_check=True,distinct_feasible_plans=True,forbidden_inference=True)
        answer={"decision":"propose","alternatives":["a","b"],"atomic_claims":[self.claim],"telemetry":{"tokens":{"input":20,"output":6},"latencies_s":{"retrieval":.05},"attempts":1}}
        rec={"arm":"A","judgment":verdict,"answer":answer,"judge_usage":{"input_tokens":5,"output_tokens":4},"latency_s":1}
        m=score(rec,gold,task,{"source:1":self.card})
        self.assertEqual(m["source_support"],.5);self.assertEqual(m["completion_rate"],0);self.assertEqual(m["required_fact_recall"],1)
        verdict["facts"][0]["entailed"]=False
        m=score(rec,gold,task,{"source:1":self.card});self.assertEqual(m["source_support"],0);self.assertEqual(m["required_fact_recall"],0)
        verdict["facts"]=[]
        with self.assertRaises(ValueError):score(rec,gold,task,{"source:1":self.card})
if __name__=="__main__":unittest.main()
