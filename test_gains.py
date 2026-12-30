"""跨年表格、归档、反馈回路与污染防线的离线验收。"""
import unittest
from unittest.mock import patch

from repro import howmany_review as a
from repro.registry import build
from repro.repair import verify_trace
from study.cross_year import published
from study.gain import contrast, paired
from study.interface_checks import ssd
from study.public_audit import require_verified
from study.repair_archive import outcomes


class Gains(unittest.TestCase):
    def test_catching_up_does_not_imply_loss(self):
        row = contrast(.5, .6, .8, .95)
        self.assertTrue(row["new_base_reaches_old_method"])
        self.assertFalse(row["shrank"])
        self.assertEqual(row["change_pp"], 5)
        with self.assertRaises(ValueError):
            contrast(0, 1, .8, 95)

    def test_paired_only(self):
        with self.assertRaises(ValueError):
            paired({"a": (0, 1)}, {"b": (1, 1)})
        same = paired({"a": (0, 0)}, {"a": (0, 0)})
        self.assertIsNone(same["change_bootstrap95_pp"])
        self.assertEqual(same["common_failure_n"], 1)

    def test_published_coverage(self):
        p = published()
        self.assertEqual(p["all_rows"]["total"], 18)
        self.assertEqual([p[k]["reduced"] for k in ("all_rows", "positive_and_up", "excluding_webapp")],
                         [6, 4, 3])
        self.assertEqual(p["positive_and_up"]["positive_to_nonpositive"], 2)

    def test_bad_trace_rejected(self):
        trace = [dict(round=0, passed=True, error_type="none")]
        record = dict(model="x", task_id="a", total_rounds=1, rounds=trace, final_passed=True, rounds_to_pass=0)
        self.assertEqual(outcomes([record], "x", 1)[1], 1)
        with self.assertRaises(ValueError):
            outcomes([record, record], "x", 2)
        trace[0]["error_type"] = "api_error"
        with self.assertRaises(ValueError):
            outcomes([record], "x", 1)

    def test_train_only(self):
        self.assertFalse(ssd()["training_run"])

    def test_holdout(self):
        tasks = build("howmany_holdout").bench.tasks()
        checked = build("howmany_checked").spec["options"]["tasks"]
        self.assertEqual(checked, build("feedback_checked").spec["options"]["tasks"])
        self.assertEqual([35 if t.key == "HumanEval/47" else t.public["index"] for t in tasks], checked)
        with patch("study.public_audit.validate",
                   return_value=dict(outcomes={"HumanEval/47": "AssertionError"})):
            with self.assertRaisesRegex(ValueError, "47"):
                require_verified([tasks[10]])

    def test_repairs_stop_and_history(self):
        t = [task.public["problem"] for task in build("howmany_live").bench.tasks()[:2]]
        seen = []
        def ask(indices, prompts, limit, step):
            self.assertEqual(indices, [1])
            seen.append(prompts[0])
            return ["fixed"]
        with patch.object(a, "execute", side_effect=[["pass", "error"], ["error"], ["pass"]]):
            replies, feedback = a.revise(t, ["good", "wrong"], ask)
        self.assertEqual(replies, ["good", "fixed"])
        self.assertEqual(list(map(len, seen)), [4, 6])
        self.assertEqual(feedback, [["pass"], ["error", "error", "pass"]])
        self.assertNotIn("canonical_solution", str(seen))
        out = dict(task=t[1]["task_id"], arm="repair4", calls=[dict(response="bad")],
                   response="bad", shared_first=True, feedback=["error"])
        with self.assertRaisesRegex(ValueError, "停止条件"):
            verify_trace(a, t[1], "repair4", out)

    def test_repair_cap(self):
        t = build("howmany_live").bench.tasks()[0].public["problem"]
        with patch.object(a, "execute", return_value=["error"]):
            _, feedback = a.revise([t], ["bad"], lambda *args: ["bad"])
        self.assertEqual(len(feedback[0]), 5)
