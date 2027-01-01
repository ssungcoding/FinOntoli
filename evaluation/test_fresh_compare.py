"""No benchmark inputs or network calls required."""
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from . import fresh_compare as f


class FreshScoring(unittest.TestCase):
    def test_separate_cohort_leaves_original_intact_and_rejects_reused_questions(self):
        from . import scoring as sc
        with tempfile.TemporaryDirectory() as tmp:
            original=Path(tmp)/"holdout"
            next_cohort=original.with_name("holdout_next")
            tasks=[{"id":f"{stratum}{i}","input":{"need":f"질문 {stratum}{i}"}} for stratum in "NRU" for i in range(8)]
            gold=[{"id":task["id"],"stratum":task["id"][0]} for task in tasks]
            sc.write(original/"cases.json",[{"input":{"need":"이전 질문"}}])
            sc.write(next_cohort/"cases.json",tasks)
            sc.write(next_cohort/"gold.json",gold)
            sc.write(next_cohort/"manifest.json",{"cases_sha":sc.digest(next_cohort/"cases.json"),"gold_sha":sc.digest(next_cohort/"gold.json")})
            with patch.object(f,"PRIVATE",original),patch.object(f.old,"objects",return_value=([],{})):
                self.assertEqual(f.cases("fresh","next")[0],tasks)
                sc.write(original/"cases.json",[{"input":{"need":" 질문 \n N0 "}}])
                with self.assertRaisesRegex(RuntimeError,"repeated tasks"):
                    f.cases("fresh","next")

    def test_preregistered_alternate_field(self):
        answer={"atomic_claims":[{"id":"a","kind":"fact","field":"f","evidence_ids":["alt"]}]}
        gold={"anchors":[{"card":"orig","field":"f","accepted_sources":[{"card":"orig","field":"f"},{"card":"alt","field":"f"}]}]}
        j={"facts":[{"claim_id":"a","entailed":True,"scope_error":False,"time_error":False,"value_error":False}],"gold_facts":[{"i":0,"supported":True,"claim_ids":["a"]}]}
        with patch.object(f,"by_field",return_value=[("alt",True)]):
            self.assertEqual(f.strict_recall(answer,j,gold,{},"2026-12-31"),(1,1))
            j["facts"][0]["time_error"]=True
            self.assertEqual(f.strict_recall(answer,j,gold,{},"2026-12-31"),(0,1))

    def test_nonlisted_source_does_not_count_in_strict_check(self):
        answer={"atomic_claims":[{"id":"a","kind":"fact","field":"f","evidence_ids":["different"]}]}
        gold={"anchors":[{"card":"orig","field":"f"}]}
        j={"facts":[{"claim_id":"a","entailed":True,"scope_error":False,"time_error":False,"value_error":False}],"gold_facts":[{"i":0,"supported":True,"claim_ids":["a"]}]}
        with patch.object(f,"by_field",return_value=[("different",True)]):
            self.assertEqual(f.strict_recall(answer,j,gold,{},"2026-12-31"),(0,1))

    def test_combined_budget_and_no_payload_leak(self):
        from .scoring import read
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp); lease=out/"lease";lease.touch()
            usage=[]
            def fake_guard(client,usage,stage,journal):
                def create(**kw):
                    usage.append({"status":"completed","estimate_usd":.001})
                    return object()
                return lambda:SimpleNamespace(responses=SimpleNamespace(create=create))
            with patch.object(f,"OUT",out), patch.object(f,"dc_original_guard",fake_guard), \
                 patch.object(f.dc,"LEASE",lease), patch.object(f,"TOTAL_ESTIMATED_CAP",0.002):
                client=f.metered_guard(None,usage,["service"],out/"private.json")
                client().responses.create(model="m",input="private",max_output_tokens=1)
                with self.assertRaises(f.dc.StopRun):
                    client().responses.create(model="m",input="private",max_output_tokens=5000)
                self.assertEqual(len(read(out/"budget.json")),1)
                self.assertNotIn("private",(out/"budget.json").read_text())
