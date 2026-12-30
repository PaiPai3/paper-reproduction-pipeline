"""核验新接入的三个实验，只读已生成数据。"""
import unittest
from collections import Counter

from repro.registry import build
from repro.runner import calibrate
from repro.report import analyze
from repro.store import read
from study.data import DATA, SAMPLE, SOLID
from study.evaluate import dataset


def records(plan):
    rows = []
    for model in plan.spec["models"]:
        for task in plan.bench.tasks():
            for arm in plan.spec["arms"]:
                prediction = plan.method.predict(task, arm, {"generator":plan.connect(model)})
                rows.append(dict(task=task.key, arm=arm, model=model, repeat=0,
                                 **plan.bench.score(task, prediction)))
    return rows


class StudyTests(unittest.TestCase):
    def test_maven_extended_is_secondary(self):
        from study.plus import cases
        self.assertEqual(len(cases()), 164)
        result = read(DATA / "audit.json")["maven"]
        self.assertEqual(result["reference_failures"], [32])
        for model, stats in result["by_model"].items():
            initial = read(DATA / f"cross_{model}.json")["values"]
            final = read(DATA / f"extended_{model}.json")
            self.assertEqual(164, len(final["values"]))
            self.assertEqual(163, stats["valid_n"])
            for i, value in enumerate(initial):
                if value != "timeout":
                    self.assertEqual(final["values"][i], value)

    def test_solid_published_labels(self):
        plan = build("solidcoder")
        rows = records(plan)
        self.assertEqual(len(rows), 656)
        for model in plan.spec["models"]:
            for arm in plan.spec["arms"]:
                path = f"results/HumanEval/{arm}/{model}/Python3-0-0.95-1/Run-1/Results.jsonl"
                expected = {r["task_id"]:r["is_solved"] for r in dataset("SolidCoder", SOLID, path)}
                actual = {r["task"]:bool(r["score"]) for r in rows if r["model"] == model and r["arm"] == arm}
                self.assertEqual(actual, expected)
        self.assertTrue(calibrate(rows[:328], plan.spec)["passed"])

    def test_controls(self):
        for suite in ["base","solid"]:
            ref = read(DATA / (suite+"_reference.json"))["verdicts"]
            stub = read(DATA / (suite+"_stub.json"))["verdicts"]
            self.assertEqual(len(ref),164)
            self.assertEqual(ref.keys(),stub.keys())
            self.assertTrue(all(s=="pass" for s in ref.values()))
            self.assertFalse(any(s=="pass" for s in stub.values()))

    def test_local_pairs(self):
        for name in ("routinggen","mavencoder"):
            with self.subTest(name=name):
                plan = build(name)
                rows = records(plan)
                self.assertEqual(len(rows),64)
                tids = [f"HumanEval/{i}" for i in SAMPLE]
                result = analyze(plan.spec, tids, rows)
                self.assertEqual((result["n"],result["missing"]), (16,{}))
                self.assertIsNone(calibrate(rows[:32], plan.spec)["passed"])

    def test_routing_exposure(self):
        for m in ["coder","qwen3"]:
            data = read(DATA/m/"routing.json")
            for row in data.values():
                if row["label"]=="Easy":
                    self.assertEqual(row["routing"], row["fewshot"])
                    self.assertIsNone(row["idea"])
                else:
                    self.assertIsNotNone(row["idea"])
            self.assertEqual(Counter(x["label"] for x in data.values())["Easy"],0)

    def test_no_mixing_conditions(self):
        plan = build("routinggen")
        first, second = plan.bench.tasks()[:2]
        pred = plan.method.predict(first, "routing", {"generator":plan.connect("coder")})
        with self.assertRaises(ValueError):
            plan.bench.score(second,pred)


if __name__ == "__main__":
    unittest.main()
