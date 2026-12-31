"""Regression for the separately reported unit-typing sensitivity, not the frozen primary scorer."""
import unittest
from .unit_sensitivity import by_field,field_unit
from .scoring import exact_refs
class TestFieldUnit(unittest.TestCase):
    def test_unit_changes_only(self):
        card=dict(unit="건",values={"choice_share_pct":"12.5"},scope="synthetic group",measured_subject="test institution",observed_at="2001",source_url="https://example.org",locator="row 1",snapshot_id="source-sha",known_by="2001-12-31")
        claim=dict(field="choice_share_pct",source_quote="12.5",value="12.5",evidence_ids=["x"],scope=card["scope"],unit="%",measured_subject=card["measured_subject"],period="2001")
        self.assertEqual(exact_refs(claim,{"x":card},"2002-01-01"),[("x",False)])
        self.assertEqual(by_field(claim,{"x":card},"2002-01-01"),[("x",True)])
        self.assertEqual(by_field({**claim,"unit":"건"},{"x":card},"2002-01-01"),[("x",False)])
        self.assertEqual(by_field({**claim,"value":"12.50"},{"x":card},"2002-01-01"),[("x",False)])
        self.assertEqual(by_field(claim,{"x":card},"2000-01-01"),[("x",False)])
    def test_whole_card_unit_only_for_source_value(self):
        c={"unit":"percent"}
        self.assertEqual([field_unit(c,k) for k in ["measured_value","population","sample_n","deposit_term_months","choice_answer_count","base_rate_pct"]],["percent","","명","개월","건","%"])
