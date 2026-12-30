"""离线验收。不启动模型，不修改论文项目。"""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock

from repro.registry import build, screen, catalog
from repro.report import analyze, report
from repro.runner import run
from repro.store import read, save


class PipelineTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_filter_keeps_reason(self):
        paper = catalog()["dycoder"]["paper"]
        self.assertEqual(screen(paper)[0], "candidate")
        self.assertEqual(screen(paper | {"repository": None})[0], "excluded")
        self.assertEqual(screen(paper | {"commit": ""})[0], "pending")
        self.assertEqual(screen(paper | {"exclusion": "缺代码"}), ("excluded", "缺代码"))

    def test_four_cells_and_missing_task(self):
        plan = build("deveval")
        rows = []
        for model in plan.spec["models"]:
            backend = plan.connect(model)
            for task in plan.bench.tasks():
                for arm in plan.spec["arms"]:
                    output = plan.method.predict(task, arm, {"generator": backend})
                    rows.append(dict(model=model, arm=arm, task=task.key, repeat=0,
                                     **plan.bench.score(task, output)))
        tasks = [t.key for t in plan.bench.tasks()]
        result = analyze(plan.spec, tasks, rows)
        self.assertEqual(result["n"], 264)
        self.assertEqual(list(result["missing"]), ["D0273"])
        self.assertAlmostEqual(result["change_pp"], -100 / 264)
        with self.assertRaisesRegex(ValueError, "重复"):
            analyze(plan.spec, tasks, rows + rows[:1])

    def test_repeats_are_paired_before_averaging(self):
        spec = dict(models=["old", "new"], arms=["base", "method"], repeats=2)
        rows = [dict(task="t", model=m, arm=a, repeat=r, score=int((m, a, r) == ("old", "method", 0)))
                for m in spec["models"] for a in spec["arms"] for r in range(2)]
        self.assertEqual(analyze(spec, ["t"], rows)["change_pp"], -50)
        self.assertIsNone(analyze(spec, ["t"], rows[:-1])["change_pp"])

    def test_gate_stops_new_model(self):
        plan = build("codereval")
        plan.spec["calibration"]["expected_pct"] = [0, 0]
        plan.connect = Mock(wraps=plan.connect)
        folder, _ = run(plan, self.root)
        result = report(folder)
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("change_pp", result)
        plan.connect.assert_called_once_with("coder")

    def test_resume_and_rescore(self):
        plan = build("codereval")
        original = plan.method.predict
        plan.method.predict = Mock(side_effect=[original(plan.bench.tasks()[0], "no_hop",
            {"generator": plan.connect("coder")}), RuntimeError("中断")])
        with self.assertLogs(level="ERROR"):
            folder, _ = run(plan, self.root, smoke=2)
        self.assertEqual(report(folder)["status"], "interrupted")
        plan.method.predict = original
        folder, counts = run(plan, self.root, smoke=2)
        self.assertEqual(counts["predicted"], 7)
        self.assertEqual(report(folder)["status"], "smoke")
        self.assertEqual(run(plan, self.root, smoke=2)[1], dict(predicted=0, scored=0))
        plan.spec["evaluator"] = "local-pytest-v2"
        other, counts = run(plan, self.root, smoke=2)
        self.assertNotEqual(folder, other)
        self.assertEqual(counts["predicted"], 0)
        self.assertGreater(counts["scored"], 0)

    def test_cache_tamper_detected(self):
        plan = build("codereval")
        run(plan, self.root, smoke=1)
        path = next((self.root / "predictions").glob("*/*.json"))
        save(path, read(path) | {"value": {"archived": "pass", "tampered": True}})
        with self.assertRaisesRegex(ValueError, "缓存损坏"):
            run(plan, self.root, smoke=1)

    def test_retrieval_baseline_is_model_free(self):
        plan = build("retrieval")
        tasks = plan.bench.tasks()
        self.assertEqual((len(tasks), len(plan.bench.excluded)), (8, 7))
        predictions = [plan.method.predict(t, "bm25", {}) for t in tasks]
        self.assertTrue(all(not p["calls"] for p in predictions))
        self.assertEqual(sum(plan.bench.score(t, p)["score"] for t, p in zip(tasks, predictions)) / 8, .5625)
        self.assertTrue(all("gold" not in t.public for t in tasks))


if __name__ == "__main__":
    unittest.main()
