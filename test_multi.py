"""跨论文接口验收。仅加载固定源码、公开题面与模拟反馈。"""
import unittest
from unittest.mock import patch
from repro import feedback_review, pair_review, story_prompt, think_prompt
from repro.registry import build
from study.data import human


class MultiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = human()
        cls.tasks = [{k: data[i][k] for k in ("task_id", "entry_point", "prompt")} for i in [26,30,57,61]]

    def test_think_prefix(self):
        a,b = [think_prompt.messages(self.tasks[1], arm, [])[0]["content"] for arm in think_prompt.ARMS]
        self.assertEqual(b.replace("# Let's think step by step\n", ""), a)
        self.assertNotEqual(a,b)
        self.assertEqual(think_prompt.extract("   pass", self.tasks[1]), "    pass")

    def test_reformulation(self):
        t = self.tasks[0]
        one = story_prompt.messages(t, "story", [])
        two = story_prompt.messages(t, "story", ["test narrative"])
        self.assertIn(t["prompt"], one[0]["content"])
        self.assertIn("test narrative", two[-1]["content"])
        self.assertIn("def "+t["entry_point"], two[-1]["content"])
        self.assertNotIn(t["prompt"], two[-1]["content"])

    def test_pair_branch(self):
        def ask(ids, msgs, limit, step):
            if step == "review":
                return ["[NOERROR]", "wrong sign"]
            self.assertEqual(list(ids), [1])
            self.assertIn("wrong sign", msgs[0][-1]["content"])
            return ["new code"]
        answers = ["a", "b"]
        revised, _ = pair_review.revise(self.tasks[:2], answers, ask)
        self.assertEqual(revised, ["a", "new code"])
        self.assertEqual(answers, ["a","b"])

    def test_public_only(self):
        self.assertEqual([len(feedback_review.examples(t)) for t in self.tasks],[1,2,3,4])
        with self.assertRaises(ValueError):
            feedback_review.examples(dict(self.tasks[0],prompt=">>> other([])\nFalse\n"))
        def ask(ids, msgs, limit, step):
            self.assertEqual(ids,[0])
            self.assertIn("AssertionError",msgs[0][-1]["content"])
            return ["new"]
        with patch.object(feedback_review, "execute", return_value=["AssertionError","pass"]) as sandbox:
            outputs, _ = feedback_review.revise(self.tasks[:2], ["old","same"], ask)
        for p in sandbox.call_args.args[0]:
            self.assertNotIn("def check(", p)
        self.assertEqual(outputs,["new","same"])

    def test_all_configs(self):
        for name in ("story","think","pair","feedback","solid","maven"):
            plan = build(name+"_live")
            self.assertEqual(plan.spec["calibration"]["mode"],"exploratory")
            self.assertEqual([t.public["problem"] for t in plan.bench.tasks()],self.tasks)
