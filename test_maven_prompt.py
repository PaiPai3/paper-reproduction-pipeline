"""MavenCoder 只读接口验收，不调用模型或执行生成的代码。"""
import unittest
from unittest.mock import patch

from repro import maven_prompt as adapter
from repro.store import ROOT, read


class MavenPromptTests(unittest.TestCase):
    task = dict(task_id="HumanEval/sample", prompt="def example(x):\n    '''Identity.'''\n",
                entry_point="example")

    def test_author_prompts_and_limits(self):
        paper = read(ROOT / "papers/mavencoder.json")
        config = read(ROOT / "experiments/maven_live.json")
        self.assertEqual((paper["commit"], config["paper"], config["arms"]),
                         (adapter.COMMIT, adapter.PAPER, adapter.ARMS))
        self.assertEqual([adapter.limits(arm) for arm in adapter.ARMS], [[256], [160, 256]])
        direct = adapter.messages(self.task, "direct", [])
        planning = adapter.messages(self.task, "easy_plan", [])
        planned = adapter.messages(self.task, "easy_plan", ["the new plan"])
        self.assertEqual(direct[0], planned[0])
        self.assertIn(self.task["prompt"].strip(), direct[1]["content"])
        self.assertIn(self.task["prompt"].strip(), planning[1]["content"])
        self.assertIn("Avoid overthinking", planning[1]["content"])
        self.assertNotIn("### Approach:", direct[1]["content"])
        self.assertEqual(planned[1]["content"], direct[1]["content"]+"### Approach:\nthe new plan\n\n")

    def test_reject_invalid_input_and_silent_fallback(self):
        with self.assertRaises(ValueError):
            adapter.messages(dict(self.task, test="hidden"), "direct", [])
        with self.assertRaises(ValueError):
            adapter.messages(self.task, "easy_plan", [" "])
        with self.assertRaises(ValueError):
            adapter.messages(self.task, "direct", ["extra"])

    def test_author_extraction(self):
        code = "def example(x):\n    return x"
        raw = f"intro\n```python\n{code}\nassert example(1) == 1\n```\n"
        result = adapter.extract(raw, self.task)
        self.assertTrue(result.endswith(code))
        self.assertIn("from typing import *", result)
        self.assertNotIn("intro", result)

    def test_only_approved_source(self):
        adapter.author.cache_clear()
        self.addCleanup(adapter.author.cache_clear)
        with patch.object(adapter, "blob", wraps=adapter.blob) as get:
            adapter.validate_sources()
            self.assertCountEqual([c.args for c in get.call_args_list],
                                  [("MavenCoder", adapter.COMMIT, path) for path in adapter.FILES])
        with patch.object(adapter, "blob", return_value=b"wrong"):
            with self.assertRaisesRegex(ValueError, "版本"):
                adapter.checked("src/constant.py")
