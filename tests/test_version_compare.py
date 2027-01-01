"""No external calls or private data; tests the four-arm protocol, not efficacy."""
import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from evaluation import version_compare as v


class VersionComparisonTests(unittest.TestCase):
    def test_balanced_version_schedule_and_refusal_if_frozen_changes(self):
        with tempfile.TemporaryDirectory() as path:
            args=SimpleNamespace(cap=2.0)
            base={key:"same" for key in ("outputs","cases_sha","gold_sha","corpus","ontology_sha256","index_sha","model","judge")}
            base.update(conditions_sha="example",case_order=[[f"{group}{i}",group] for group in "NRU" for i in range(8)])
            with patch.object(v,"group_dir",return_value=Path(path)),patch.object(v,"fork",return_value=base):
                manifest=v.preregister(args)
                self.assertEqual(v.preregister(args),manifest)
                for group in "NRU":
                    roles=[order for case,order in manifest["schedule"] if case.startswith(group)]
                    for pos in range(4):
                        self.assertEqual(sorted(row[pos] for row in roles),sorted(v.ROLES*2))
                args.cap=1
                with self.assertRaisesRegex(RuntimeError,"protocol differs"):
                    v.preregister(args)

    def test_mismatched_reference_inputs_rejected(self):
        base={key:"same" for key in ("outputs","cases_sha","gold_sha","corpus","ontology_sha256","index_sha","model","judge","case_order")}
        with patch.object(v,"fork",side_effect=[base,dict(base,gold_sha="changed")]):
            with self.assertRaisesRegex(ValueError,"unmatched versions: gold_sha"):
                v.preregister(SimpleNamespace())

    def test_only_prior_dynamic_uses_old_application(self):
        for role in v.ROLES:
            args=SimpleNamespace(role=role,reference="/old",candidate="/new")
            self.assertEqual(v.rootset(args),Path("/old" if role=="prior_dynamic" else "/new"))
