"""SolidCoder 局部提示试验。只读取固定作者源码，无模型或候选执行。"""
import json
import unittest
from unittest.mock import patch

from repro import solid_prompt as solid
from study.data import ROOT, blob, human


class SolidPromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        solid.validate_sources()
        cls.tasks = human()
        cls.spec = json.loads((ROOT / "experiments/solid_live.json").read_bytes())

    def test_task_alignment(self):
        raw = blob("SolidCoder", solid.COMMIT, "data/HumanEval/HumanEval.jsonl")
        rows = {r["task_id"]: r for r in map(json.loads, raw.splitlines())}
        self.assertEqual(self.spec["arms"], solid.ARMS)
        self.assertEqual(self.spec["paper"], solid.PAPER)
        self.assertEqual(self.spec["calibration"]["mode"], "exploratory")
        for i in self.spec["options"]["tasks"]:
            task = self.tasks[i]
            original = rows[task["task_id"]]
            self.assertEqual(original["entry_point"], task["entry_point"])
            self.assertEqual(original["prompt"].strip(), task["prompt"].strip())

    def test_direct_and_planning_use_prompt_only(self):
        task = dict(self.tasks[26], test="private-test", canonical_solution="private-code")
        direct = solid.messages(task, "direct", [])
        self.assertEqual(direct, [dict(role="user", content=task["prompt"].strip() +
                                      "\n\nGenerate Python3 code to solve the above mentioned problem:")])
        plan = solid.messages(task, "shift_left", [])[0]["content"]
        self.assertIn("## Killer Edge Cases", plan)
        output = solid.messages(task, "shift_left", ["### Plan old\n### Plan final"])[0]["content"]
        self.assertIn("### Plan final", output)
        self.assertNotIn("### Plan old", output)
        self.assertIn("### Plan\n\nbare", solid.messages(task, "shift_left", ["bare"])[0]["content"])
        for text in (plan, output):
            self.assertIn(task["prompt"].strip(), text)
            self.assertNotIn("private-", text)

    def test_extract_and_bounds(self):
        task = self.tasks[30]
        response = "<think>ignore</think>\n" + chr(96)*3 + "python\ndef get_positive(l): return l\n" + chr(96)*3
        self.assertEqual(solid.extract(response, task), "def get_positive(l): return l")
        self.assertEqual(solid.extract("raw", task), "raw")
        self.assertEqual([solid.limits(a) for a in solid.ARMS], [[256], [160, 256]])
        for arm in solid.ARMS:
            with self.assertRaises(ValueError):
                solid.messages(task, arm, ["done"] * len(solid.limits(arm)))
        with self.assertRaises(ValueError):
            solid.limits("unregistered")

    def test_digest_rejects_modified_source(self):
        with patch.object(solid, "blob", return_value=b"pass"), self.assertRaisesRegex(ValueError, "审核版本"):
            solid.source("promptings/Direct")
