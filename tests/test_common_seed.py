"""Synthetic tests for the evaluation-only common seed implementation."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from evaluation import common_seed as seed


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.req = {"mode": "new", "as_of": "2026-01-01", "need": "sample"}
        self.card = {"id": "a", "known_by": "2025-01-01"}
        self.extra = {"id": "b", "known_by": "2025-01-01"}
        self.calls = []
        def original(req, graph=False, k=10):
            self.calls.append((req, graph, k))
            return "later"
        self.retrieval = types.SimpleNamespace(retrieve=original)
        self.service = types.SimpleNamespace(normalize=lambda r: {**r})
        self.context = patch.dict(sys.modules, {
            "finontoli": types.SimpleNamespace(retrieval=self.retrieval, service=self.service)})
        self.context.start()
        self.addCleanup(self.context.stop)
        self.record = {"request": self.req, "cards": [self.card], "paths": [],
                       "meta": {"static_extension_cards": [self.extra],
                                "retrieval_seconds": 0.5, "embedding_input_tokens": 10}}

    def test_only_initial_replaced(self):
        with seed.replay(self.record, mode="static"):
            cards, paths, meta = self.retrieval.retrieve(self.req, True)
            self.assertNotIn("static_extension_cards", meta)
            self.assertEqual(meta["embedding_input_tokens"], 0)
            self.assertEqual(meta["retrieval_seconds"], 0)
            cards[0]["id"] = "changed"
            self.assertEqual(self.retrieval.retrieve(self.req, True), "later")
        self.assertEqual(self.record["cards"][0]["id"], "a")
        self.assertEqual(len(self.calls), 1)

    def test_matched_only_gets_next_ranks(self):
        with seed.replay(self.record, mode="dynamic_v2_no_search"):
            cards, _, meta = self.retrieval.retrieve(self.req, True, static_extension=3)
            self.assertEqual(meta["static_extension_cards"], [self.extra])
            self.assertEqual(cards, [self.card])

    def test_reject_different_request(self):
        with self.assertRaises(RuntimeError):
            with seed.replay(self.record, mode="dynamic"):
                self.retrieval.retrieve({**self.req, "need": "drift"}, True)

    def test_reject_unused(self):
        with self.assertRaises(RuntimeError):
            with seed.replay(self.record, mode="dynamic"):
                pass

    def test_reject_discovery_and_invalid_trace(self):
        with self.assertRaises(RuntimeError):
            seed._case({"id": "x", "input": {**self.req, "mode": "discovery"}})
        with self.assertRaises(RuntimeError):
            seed.verify_answer(self.record, {"trace": {"initial_retrieved_ids": ["b"]}})
        seed.verify_answer(self.record, {"trace": {"initial_retrieved_ids": ["b"],
                                                  "working_graph": {"seed_ids": ["a"]}}})

    def test_sealed_file_tampering_and_partial_coverage(self):
        import json
        import hashlib
        class Sc:
            @staticmethod
            def write(p, obj):
                p.write_text(json.dumps(obj))
            @staticmethod
            def read(p):
                return json.loads(p.read_text())
            @staticmethod
            def digest(p):
                return hashlib.sha256(p.read_bytes()).hexdigest()
        protocol = {"credit_ceiling": 1}
        source = {"test": 1}
        t = {"id": "x", "input": self.req}
        r = {**self.record, "schema": 1, "case": "x",
             "source": source, "protocol_sha": seed._binding(protocol),
             "raw_sha": seed._hash(self.req), "usage": []}
        with tempfile.TemporaryDirectory() as d, patch.dict(sys.modules, {
                "evaluation": types.SimpleNamespace(scoring=Sc)}), patch.object(
                seed, "_source", return_value=source), patch.object(seed, "_validate_payload"):
            d = Path(d)
            Sc.write(d / "x.json", r)
            Sc.write(d / "x.usage.json", r["usage"])
            (d / "x.started").write_text(seed._hash(r))
            with self.assertRaises(RuntimeError):
                seed.seal_seeds(d, protocol, ["x", "y"])
            digest = seed.seal_seeds(d, protocol, ["x"])
            self.assertEqual(seed.load_seed(t, d, protocol, digest), r)
            with self.assertRaises(RuntimeError):
                seed.load_seed({"id": "x", "input": {**self.req, "need": "drift"}}, d, protocol, digest)
            (d / "x.usage.json").write_text("[1]")
            with self.assertRaises(RuntimeError):
                seed.load_seed(t, d, protocol, digest)
            (d / "x.usage.json").unlink()
            with self.assertRaises(RuntimeError):
                seed.load_seed(t, d, protocol, digest)

    def test_seal_binding_can_pin_manifest(self):
        self.assertEqual(seed._binding({"x": 1}), seed._binding({"x": 1, "seed_manifest_sha": "x"}))
        self.assertNotEqual(seed._binding({"x": 1}), seed._binding({"x": 2}))


if __name__ == "__main__":
    unittest.main()
