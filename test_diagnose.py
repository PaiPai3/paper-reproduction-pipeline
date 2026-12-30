"""诊断回归。只核对已有实验，不启动 GPU 或容器。"""
import unittest

from repro.store import read
from study.data import DATA, SAMPLE, human
from study.diagnose import maven, routing
from study.helper_probe import MODELS, preamble
from study.plus import cases
from study.route_probe import requests


class DiagnosisTests(unittest.TestCase):
    def test_helper_scope(self):
        helpers = {i: prefix for i, c in enumerate(human()) if (prefix := preamble(c))}
        self.assertEqual(set(helpers), {10, 32, 38, 50})
        self.assertIn("def encode_cyclic", helpers[38])
        self.assertNotIn("def decode_cyclic", helpers[38])
        self.assertIn("def encode_shift", helpers[50])
        self.assertNotIn("def decode_shift", helpers[50])

    def test_helper_pairing(self):
        for model in MODELS:
            self.assertEqual(maven(model)["helper_recovered"], [38] if model == MODELS[0] else [38, 50])

    def test_base_phase(self):
        self.assertTrue(all(r["base_input"] for r in cases()))
        for model in ("reference", *MODELS):
            base = read(DATA / f"extended_base_only_{model}.json")["values"]
            combined = read(DATA / f"extended_{model}.json")["values"]
            self.assertEqual(len(base), 164)
            if model == "reference":
                self.assertEqual(base.count("pass"), 164)
            for single, both in zip(base, combined, strict=True):
                if both != "timeout":
                    self.assertEqual(single == "pass", both == "pass" or both.startswith("AssertionError: extra/"))

    def test_route_pairing(self):
        for model in ("coder", "qwen3"):
            original = requests(model, "Medium")
            changed = requests(model, "Easy")
            for i in SAMPLE:
                self.assertEqual(original[i][:-1], changed[i][:-1])
                self.assertEqual(original[i][-1]["content"].replace("Medium: because", "Easy: because"),
                                 changed[i][-1]["content"])
            stats = routing(model)
            self.assertEqual(stats["identical_traces"], len(SAMPLE))
            self.assertFalse(stats["parser_disagreement"])
