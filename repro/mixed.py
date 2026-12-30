"""同一批处理协议支持本地与 API，保留原有纯本地实验的缓存身份。"""
import sys
from types import SimpleNamespace

from . import howmany_review
from .api import endpoint
from .batch_run import BatchPlan
from .live_human import HumanEvalBatch
from .prompt_catalog import MODULES, module_for
from .prompt_chain import PromptChain
from .repair import Repair
from .store import key


class RemoteStages:
    def __init__(self, stages):
        self.stages = stages

    def collect(self, worker, python, name, backend, jobs):
        if worker == "repro.repair_worker":
            jobs = [dict(j, group=[j["task"]]) for j in jobs]
        elif worker != "repro.prompt_worker":
            raise ValueError("该工作进程未接入 API")
        return self.stages.collect("repro.api_worker", python, name, backend, jobs)


class Mixed:
    def __init__(self, adapter, models, repair):
        self.remote = {name for name,m in models.items() if m.get("provider") == "chat"}
        local = {k:v for k,v in models.items() if k not in self.remote}
        self.method = Repair(adapter, local) if repair else PromptChain(adapter, local)
        self.method.models = models
        clients = self.method.processes if repair else self.method.clients
        clients.update({name: SimpleNamespace(python=sys.executable) for name in self.remote})

    def prepare(self, stages, tasks):
        return self.method.prepare(stages, tasks)

    def generate(self, stages, tasks, name, context):
        target = RemoteStages(stages) if name in self.remote else stages
        return self.method.generate(target, tasks, name, context)


def build_mixed(spec, paper, models):
    repair = paper["id"] == "howmany"
    a = howmany_review if repair else module_for(paper["id"])
    if (paper["commit"] != a.COMMIT or spec["arms"] != a.ARMS or spec["roles"] != ["generator"]
            or spec["repeats"] != 1 or spec["retries"] or spec["evaluator"] != "he-prompt-3s-v1"
            or spec["calibration"].get("mode") != "exploratory" or set(spec["options"]) != {"tasks"}):
        raise ValueError("不支持的 API 实验条件")
    ids = spec["options"]["tasks"]
    if (not isinstance(ids, list) or not ids or any(type(i) != int or not 0 <= i < 164 for i in ids)
            or len(ids) != len(set(ids))):
        raise ValueError("题号无效")
    if len({m["name"] for m in models.values()}) != 2:
        raise ValueError("需要两个不同的模型")
    remote = [m for m in models.values() if m.get("provider") == "chat"]
    if not remote or any(set(m) != {"provider", "name"} for m in remote):
        raise ValueError("API 模型清单只接受 provider 和 name")
    for m in remote:
        m["endpoint_digest"] = key(endpoint())
    a.validate_sources()
    files = ("api.py", "api_worker.py", "mixed.py", "stages.py", "../study/batch.py",
             "prompt_chain.py", "prompt_worker.py", "prompt_text.py", "live_human.py")
    if repair:
        files += ("repair.py", "repair_worker.py", "review.py", "review_worker.py",
                  "howmany_review.py", "feedback_review.py", "../study/evaluate.py")
    else:
        files += (MODULES[paper["id"]] + ".py",)
    evidence = "模型替换试验 · " + paper["title"].split(":")[0] + " · " + " → ".join(
        models[m]["name"] for m in spec["models"])
    return BatchPlan(spec, paper, models, HumanEvalBatch(ids), Mixed(a, models, repair), evidence, files)
