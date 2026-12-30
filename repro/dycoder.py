"""复用本机已核对的 DyCoder 局部实现。公开输入与评价标签分开。"""
import importlib
import json
import sys
import zipfile

from .contracts import Task
from .store import DY, check, key

SOURCES = {
    "retrieve.py": "bde4a9286660e33fef6264ecd4e69b86c7e1f48bc387b8575d3a0c6238311c91",
    "common.py": "7c63341ff0b298964f281d9d5cd46fc004eedad569408b1e72d4ad9d4047986f",
    "core/generate.py": "da477ad771d0d9814ccfb4352ac7c55240eec4c0d5d3ca8cb915c1185cdf4eb6",
    "core/lab.py": "2135da5bf7b97009e2f87b5d326ef58956803e65661880effb08bbfd03ded714",
    "core/algorithm.py": "7d7117a41e3168f7ea22fc5eaa41175e9f84372b0e46d6b477d6d58e8c3576c3"
}


def local_search():
    for filename, sha in SOURCES.items():
        check(DY / filename, sha)
    sys.path.insert(0, str(DY))
    try:
        search = importlib.import_module("retrieve")
        if search.__file__ != str(DY / "retrieve.py") or search.records.__module__ != "common":
            raise ValueError("同名模块冲突")
        return search
    finally:
        sys.path.pop(0)


class FsPath:
    metric = "macro_recall@10"

    def __init__(self, paper):
        archive = DY / "DyCoder-main.zip"
        check(archive, paper["archive_sha256"])
        with zipfile.ZipFile(archive) as bundle:
            if bundle.comment.decode() != paper["commit"]:
                raise ValueError("数据归档提交不符")
        search = local_search()
        self.inputs, self.gold = [], {}
        labels = {r["namespace"]: r["dependency"]["intra_file"] for r in search.records("data")
                  if r["namespace"].startswith("fs.path.")}
        for name, row in sorted(search.prompts().items()):
            functions = search.pool(row)
            self.gold[name] = sorted({s.split(".")[-1] for s in labels[name]} & functions.keys())
            self.inputs.append(Task(name, {"query": row["input_code"], "pool": list(functions.items())}))
        self.labels = key(self.gold)
        self.excluded = [k for k, v in self.gold.items() if not v]

    def tasks(self):
        return [t for t in self.inputs if t.key not in self.excluded]

    def score(self, task, prediction):
        names = prediction["names"]
        if len(names) != 10 or len(set(names)) != 10 or not set(names) <= dict(task.public["pool"]).keys():
            raise ValueError("检索结果必须是十个不同的候选")
        expected = self.gold[task.key]
        return {"score": len(set(expected).intersection(names)) / len(expected), "status": "ok"}


class Search:
    def __init__(self):
        self.search = local_search()

    def predict(self, task, arm, models):
        query, pool = task.public["query"], dict(task.public["pool"])
        names = self.search.bm25(query, pool)
        calls = []

        def ask(prompt, limit):
            trace = models["retriever"].request(prompt=prompt, limit=limit)
            calls.append(trace)
            return trace["response"]

        if arm == "graph_first_10":
            graph = self.search.explore(query, pool, ask)
            names = list(dict.fromkeys(graph["related"] + names))[:10]
        elif arm != "bm25":
            raise ValueError(arm)
        return {"names": names, "calls": calls, "input_hash": key(names)}
