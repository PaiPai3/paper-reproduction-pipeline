"""离线验收，真实读取作者代码与题面，模拟昂贵的 GPU 和 Docker 调用。"""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from repro.__main__ import main
from repro.batch_run import verify_matrix
from repro.registry import build
from repro.report import report
from repro.runner import run
from repro.store import ROOT, key, read, save
from study.draft_routing import RoutingDraftAuthor, AuthorRequest


def simulate_worker(command, *, input, **kwargs):
    request = json.loads(input)
    for item in request["jobs"]:
        job, tag = item["job"], item["tag"]
        task, arm = job["task"], job["arm"]
        assert set(task) <= {"prompt", "task_id", "entry_point", "routing_label"}
        n = job.get("samples", 1)
        long = arm == "routing" and task["routing_label"] != "Easy"
        value = dict(task=task["task_id"], label="Medium", reason="test", calls=[{}]*(1+n if long else 1),
                     solutions=[f"    return {index}" for index in range(n)],
                     approach="icot" if long else "fewshot", ideas=["plan"]*n if long else [])
        save(Path(request["folder"]) / "entries" / (tag + ".json"),
             dict(job=job, value=value, digest=key([tag, value])))


def fake_grades(programs, seconds):
    return ["NotImplementedError" if "raise NotImplementedError" in p else "pass" for p in programs]


class LiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = build("routinggen_live")
        cls.branches = build("routinggen_branches")

    def setUp(self):
        folder = TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_input_roles_and_warm_cache(self):
        with patch("repro.stages.subprocess.run", side_effect=simulate_worker) as gpu, \
             patch("repro.live_human.execute", side_effect=fake_grades) as docker:
            out, counts = run(self.live, self.root)
            self.assertEqual(report(out)["n"], 4)
            self.assertEqual(counts["predicted"], 32)
            jobs = [json.loads(c.kwargs["input"]) for c in gpu.call_args_list]
            self.assertEqual([j["model"] for j in jobs], ["qwen3", "coder", "qwen3"])
            self.assertEqual([len(j["jobs"]) for j in jobs], [4, 8, 8])
            self.assertTrue(all(i["job"]["arm"] == "router" for i in jobs[0]["jobs"]))
            for step in jobs[1:]:
                for i in step["jobs"]:
                    j = i["job"]
                    if j["arm"] == "routing":
                        self.assertEqual(j["task"]["routing_label"], "Medium")
                    else:
                        self.assertNotIn("routing_label", j["task"])
            gpu.reset_mock()
            docker.reset_mock()
            self.assertEqual(run(self.live, self.root)[1], dict(predicted=0, scored=0))
            gpu.assert_not_called()
            docker.assert_not_called()
            self.assertEqual(len(list((out / "history").glob("*.json"))), 2)
            other, counts = run(self.branches, self.root)
            self.assertNotEqual(other, out)
            self.assertEqual(counts["predicted"], 8)
            self.assertEqual(gpu.call_count, 2)
            for c in gpu.call_args_list:
                self.assertEqual([i["job"]["task"]["routing_label"] for i in json.loads(c.kwargs["input"])["jobs"]],
                                 ["Easy", "Hard"])

    def test_restart_after_partial_generation(self):
        def interrupted(cmd, *, input, **kwargs):
            batch = json.loads(input)
            simulate_worker(cmd, input=json.dumps(dict(batch, jobs=batch["jobs"][:1])))
            raise subprocess.CalledProcessError(1, cmd)

        with patch("repro.stages.subprocess.run", side_effect=interrupted), \
             patch("repro.live_human.execute", side_effect=fake_grades), \
             self.assertLogs(level="ERROR"), self.assertRaises(RuntimeError):
            run(self.live, self.root)
        failure = read(next(self.root.glob("routinggen_live/*/execution.json")))
        self.assertEqual((failure["phase"], failure["status"]), ("prepare", "interrupted"))
        with patch("repro.stages.subprocess.run", side_effect=simulate_worker) as gpu, \
             patch("repro.live_human.execute", side_effect=fake_grades):
            out, _ = run(self.live, self.root)
            self.assertEqual(len(json.loads(gpu.call_args_list[0].kwargs["input"])["jobs"]), 3)
            self.assertEqual(report(out)["status"], "exploratory")
            path = next((self.root/"stages/entries").glob("*.json"))
            save(path, read(path) | {"value": {"solutions": ["tampered"]}})
            with self.assertLogs(level="ERROR"), self.assertRaisesRegex(ValueError, "损坏"):
                run(self.live, self.root)

    def test_reject_missing_and_duplicate_candidates(self):
        task = self.live.bench.tasks()[0]
        rows = [dict(task=task.key, arm=a, model="coder", repeat=i, code="") for a in ("fewshot", "routing")
                for i in range(2)]
        verify_matrix(self.live.spec, [task], "coder", rows)
        for bad in (rows[:-1], rows[:-1]+rows[:1], rows+rows[:1]):
            with self.assertRaises(ValueError):
                verify_matrix(self.live.spec, [task], "coder", bad)

    def test_bad_controls_stop_inference(self):
        with patch("repro.live_human.execute", return_value=["pass"]*8), \
             patch.object(self.live.method, "prepare") as start, \
             self.assertLogs(level="ERROR"), self.assertRaisesRegex(ValueError, "对照"):
            run(self.live, self.root)
        start.assert_not_called()

    def test_invalid_experiment_does_not_cancel_other_plans(self):
        stream = io.StringIO()
        args = ["repro", "plan", "--keep-going", "missing_config", "routinggen_live"]
        with patch.object(sys, "argv", args), patch("logging.basicConfig"), \
             patch("repro.__main__.RotatingFileHandler"), self.assertLogs(level="ERROR"), \
             contextlib.redirect_stdout(stream):
            self.assertEqual(main(), 1)
        self.assertIn("routinggen_live", stream.getvalue())
        self.assertIn("missing_config", stream.getvalue())

    def test_review_only(self):
        req = AuthorRequest(self.live.paper, ROOT/"sources/RoutingGen", self.live.spec, ("BatchMethod",))
        draft = RoutingDraftAuthor().propose(req)
        body = json.loads(draft.files["routing_drafts.json"])
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["summary"], dict(same_function_tree=4, task_fields_change=2,
                                               body_change=2, other_entry=4))
        self.assertTrue(all(p["review"] for p in body["pairs"]))
