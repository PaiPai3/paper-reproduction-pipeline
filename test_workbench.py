import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workbench import agent, search, runner
from workbench.__main__ import App
from workbench.storage import Store


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name))
        self.app = App(self.store)
        self.cfg = dict(role="inference",base="https://example.org/v1",model="model-a",secret="fake-value")
        self.app.api("settings", self.cfg)
        self.exp = dict(paper="thinkless",mode="builtin",tasks=[26],models=["a","b"],benchmark="HumanEval",
                        harness="Docker",resource="inference",cpu=1,memory=768,limit=512,budget=4,timeout=3)

    def test_identifiers(self):
        for query in ("https://arxiv.org/abs/2604.10508v1","https://arxiv.org/pdf/2604.10508.pdf",
                      "10.48550/arXiv.2604.10508","How Many Tries"):
            self.assertEqual(self.app.api("search",dict(query=query))[0]["id"],"howmany")
        known = self.app.api("search",dict(query="https://aclanthology.org/2026.acl-srw.13/"))
        self.assertEqual(known[0]["id"],"thinkless")

    def test_ingest(self):
        with patch("workbench.search.fetch",return_value={"message":{"items":[{
                "title":["A new paper"],"DOI":"10.1000/demo","abstract":"https://github.com/abc/xyz"}]}}):
            paper, = self.app.api("search",dict(query="unseen paper title"))
        self.assertEqual(paper["repository"],"https://github.com/abc/xyz")
        p = self.store.add(dict(paper,builtin="thinkless",id="thinkless"))
        self.assertNotIn("builtin",p)
        self.assertEqual(self.store.add(paper)["id"],p["id"])
        with self.assertRaises(ValueError):
            search.clean(dict(paper,repository="https://example.org/other"))

    def test_no_token_persistence_or_redirect(self):
        self.assertNotIn(self.cfg["secret"],json.dumps(self.app.api("state",{})))
        self.assertNotIn(self.cfg["secret"].encode(),self.store.path.read_bytes())
        self.app.api("settings",dict(self.cfg,base="https://another.example/v1",secret=""))
        with self.assertRaises(ValueError):
            self.app.services.get("inference")

    def test_stop_and_recover(self):
        job = self.app.api("queue",self.exp)
        self.store.change(job["id"],["queued"],"running")
        self.assertEqual(Store(self.store.path.parent).jobs()[0]["status"],"running")
        self.store.recover()
        self.assertEqual(self.store.jobs()[0]["status"],"interrupted")
        new = self.app.api("retry",dict(id=job["id"]))
        self.app.api("cancel",dict(id=new["id"]))
        self.assertFalse(self.store.change(new["id"],["running"],"done"))

    def test_batch_validates_every_paper_first(self):
        before = len(self.store.jobs())
        with self.assertRaises(ValueError):
            self.app.api("batch",dict(self.exp,additional=["storycoder","not-a-paper"]))
        self.assertEqual(len(self.store.jobs()),before)
        items = self.app.api("batch",dict(self.exp,additional=["storycoder"]))
        self.assertEqual([j["config"]["paper"] for j in items], ["thinkless","storycoder"])
        self.assertEqual(len(self.store.jobs()),before+2)

    def test_validation(self):
        for change in (dict(models=["x","x"]),dict(tasks=[4,4]),dict(tasks=[164]),dict(cpu=45),
                       dict(harness="shell"),dict(resource="secret"),dict(mode="agent")):
            with self.assertRaises(ValueError):
                self.app.api("queue",dict(self.exp,**change))

    def test_agent_prompts(self):
        p = dict(summary="x",limitations="y",stages=["plan {task}","code {task} {previous}"])
        self.assertEqual(agent.validate(p),p)
        for bad in (["no question"],["{task} {secret}"],["{task}","{task}"],["https://x {task}"]):
            with self.assertRaises(ValueError):
                agent.validate(dict(p,stages=bad))

    def test_rejected_control_never_calls_api(self):
        job = self.app.api("queue",self.exp)
        with patch("workbench.runner.execute",return_value=["pass","pass"]), \
             patch("workbench.runner.human",return_value=[{}]*26+[dict(prompt="",entry_point="x",test="",canonical_solution="")]), \
             patch("workbench.runner.module_for") as module,patch("workbench.runner.chat") as chat:
            module.return_value.COMMIT = job["config"]["commit"]
            with self.assertRaisesRegex(ValueError,"正负对照"):
                runner.run(job,self.store,self.app.services)
            chat.assert_not_called()

    def test_agent_end_to_end(self):
        p = self.store.paper("storycoder")
        p["draft"] = dict(commit=p["commit"],evidence_digest="e",plan=dict(
            summary="prompt",limitations="pilot",stages=["plan {task}", "code {task} {previous}"]))
        self.store.update(p)
        self.app.api("approve",dict(id=p["id"],proof="e",plan=p["draft"]["plan"]))
        item = self.app.api("queue",dict(self.exp,paper=p["id"],mode="agent",budget=6))
        self.store.change(item["id"],["queued"],"running")
        case = dict(task_id="HumanEval/26",entry_point="x",prompt="def x():\n",canonical_solution="    return 0",
                    test="SECRET_TEST")
        reply = dict(response="def x(): return 0",output_tokens=6)
        with patch("workbench.runner.human",return_value=[{}]*26+[case]), \
             patch("workbench.runner.execute",side_effect=[["pass","NotImplementedError"],["pass","pass"],["pass","pass"]]), \
             patch("workbench.runner.chat",return_value=reply) as chat:
            r = runner.run(item,self.store,self.app.services)
        self.assertEqual((r["n"],r["calls"],len(r["rows"])),(1,6,4))
        self.assertNotIn("SECRET_TEST",str(chat.call_args_list))
