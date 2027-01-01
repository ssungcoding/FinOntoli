"""Offline contract/rubric checks. No corpus or reverse-engineered benchmark answers."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from . import dynamic_compare as dc


def case(cid="t1", stratum="N"):
    return {"id": cid, "split": "pilot", "input": {"as_of": "2026-01-01"}}, {
        "id": cid, "stratum": stratum, "anchors": [{"card": "row"}]}


def envelope(mode):
    return dict(decision="abstain", atomic_claims=[], alternatives=[], trace={"retrieved_ids": [],
                **({"working_graph": {"mode": mode}} if mode != "static" else {})},
                verification={"final_reverified": False, "retrieval_count": 0, "status": "abstained"},
                workflow_trace=[{"node": "plan_service"}, {"node": "reverify_final"}],
                telemetry={"working_graph": {"mode": mode, "new_selected": 0}, "tokens": {"input": 0, "output": 0},
                           "latencies_s": {"retrieval": 0}, "attempts": 0})


def blind(*args):
    return dict(facts=[], extra_assertions=[], gold_facts=[dict(i=0, supported=False, claim_ids=[])],
                withheld_target=True, reason_correct=True, actionable_check=True, forbidden_inference=False,
                distinct_feasible_plans=False), dict(input_tokens=0, output_tokens=0)


class DynamicEvaluation(unittest.TestCase):
    def scratch(self):
        # No project files or network required by these tests.
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return Path(t.name)

    def test_balanced_stratum_order(self):
        items = [case(str(i), "NRU"[i // 2]) for i in range(6)]
        tasks, g = zip(*items)
        gold = {x["id"]: x for x in g}
        jobs = dc.schedule(tasks, gold, "pilot", "dynamic")
        self.assertEqual(len(jobs), 6)
        for s in ("N", "R", "U"):
            self.assertEqual(sorted(a[0] for t,g,a in jobs if g["stratum"] == s), ["dynamic", "static"])

    def test_frontier_gain_and_loss_distinct_from_final_citations(self):
        a = {"trace": {"working_graph": {"seed_ids": ["old", "other"], "selected_ids": ["new"]}},
             "atomic_claims": [{"kind": "fact", "evidence_ids": ["new"]}]}
        m = dc.frontier_metrics(a, {"anchors": [{"card": "old"}, {"card": "new"}]})
        self.assertEqual([m[k] for k in ("gold_seed_recall", "gold_planner_input_recall")], [.5,.5])
        self.assertEqual([m[k] for k in ("gold_added_before_planning", "gold_lost_before_planning",
                                         "frontier_additions_cited")], [1,1,1])

    def test_gate_checks_lease_and_records_only_metadata(self):
        here = self.scratch()
        l = here / "lease"
        api = MagicMock()
        mock = api.return_value.with_options.return_value.responses.create
        mock.return_value = SimpleNamespace(usage=SimpleNamespace(input_tokens=3, output_tokens=2),
                                            status="completed", model="same")
        calls = []
        client = dc.guarded(api, calls, ["service"], here / "usage.json")
        with patch.object(dc, "LEASE", l), patch.dict(dc.LIMIT, responses=1):
            with self.assertRaises(dc.StopRun):
                client().responses.create(model="same", input="do not log this", max_output_tokens=2)
            l.touch()
            client().responses.create(model="same", input="do not log this", max_output_tokens=2)
            with self.assertRaises(dc.StopRun):
                client().responses.create(model="same", input="do not log this", max_output_tokens=2)
        self.assertEqual(mock.call_count, 1)
        self.assertNotIn("do not log this", (here / "usage.json").read_text())
        self.assertEqual(calls[0]["input_tokens"], 3)

    def test_symmetric_source_audit_and_no_duplicate_call(self):
        from finontoli import workflow
        from . import judge
        here = self.scratch()
        lease = here / "lease"; lease.touch()
        tasks = [case("w"), case("x", "U")]
        def run(req, arm, config):
            self.assertNotIn("gold", req)
            self.assertEqual(arm, "O-R1")
            self.assertFalse(config["trace_metrics"])
            return envelope(config["working_graph"])
        with patch.object(dc, "LEASE", lease), patch.object(workflow, "v2_graph"), \
                patch.object(workflow, "run_workflow", side_effect=run) as app, \
                patch.object(judge, "judge", side_effect=blind), patch.object(dc.old, "official_cards", return_value={}):
            for t,g in tasks:
                for arm in ("static", "dynamic"):
                    self.assertEqual(dc.run_one(t, g, arm, here), "scored")
                    self.assertEqual(dc.run_one(t, g, arm, here), "cached")
            self.assertEqual(app.call_count, 4)
        s = dc.summarize(here, [(t,g,["static","dynamic"]) for t,g in tasks], "dynamic")
        self.assertEqual(s["complete_pairs"], 2)
        self.assertEqual(s["arms"]["static"]["counts"]["over_abstain"], 1)
        self.assertEqual(s["arms"]["dynamic"]["eligible_tasks"]["source_support"], 0)
        self.assertEqual(s["paired_effect_candidate_minus_static"]["required_fact_recall"]["estimate"], 0.)
        self.assertIsNone(s["paired_effect_candidate_minus_static"]["required_fact_recall"]["ci95"])
        self.assertEqual(s["arms"]["static"]["macro"]["abstention_rate"], 1.)

    def test_missing_mode_cannot_pass_as_dynamic_and_does_not_rerun(self):
        from finontoli import workflow
        here = self.scratch(); lease = here / "lease"; lease.touch()
        with patch.object(dc, "LEASE", lease), patch.object(workflow, "v2_graph"), \
                patch.object(workflow, "run_workflow", return_value=envelope("static")):
            t,g = case()
            self.assertEqual(dc.run_one(t, g, "dynamic", here), "failed:workflow:RuntimeError")
            self.assertEqual(dc.run_one(t, g, "dynamic", here), "incomplete; not retried")
        s = dc.summarize(here, [(t,g,["static","dynamic"])], "dynamic")
        self.assertEqual(s["complete_pairs"], 0)
        self.assertEqual(s["failures"][0]["stage"], "workflow")
