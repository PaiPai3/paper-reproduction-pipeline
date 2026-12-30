"""批任务的逐单元缓存。相同公开输入和阶段依赖才可复用。"""
import logging
import os
import subprocess
import time

from .store import ROOT, encode, key, read


class Stages:
    def __init__(self, root, version):
        self.folder = root / "stages"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.version = version
        self.events = []

    def collect(self, worker, python, name, backend, jobs):
        items = []
        pending = []
        for public in jobs:
            job = dict(public, model=name, backend=backend, version=self.version, worker=worker)
            tag = key(job)
            path = self.folder / "entries" / (tag + ".json")
            items.append((tag, path))
            if not path.exists():
                pending.append(dict(tag=tag, job=job))
        if len(set(items)) != len(items):
            raise ValueError("批次包含重复任务")
        event = dict(worker=worker, model=name, requested=len(items), new=len(pending),
                     tags=[tag for tag, _ in items])
        self.events.append(event)
        start = time.monotonic()
        if pending:
            request = dict(folder=str(self.folder.resolve()), jobs=pending, model=name)
            logging.info("启动阶段 %s %s %d", worker, name, len(pending))
            try:
                subprocess.run([python, "-B", "-X", "utf8", "-m", worker], cwd=ROOT, input=encode(request),
                               env=dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DY_TRIAL="trial1"),
                               timeout=240 + 180 * sum(j["job"].get("samples", 1) for j in pending),
                               check=True)
            except subprocess.SubprocessError as exc:
                raise RuntimeError(f"批量推理进程失败 {name}，已完成的任务可复用") from exc
        results = []
        for tag, path in items:
            record = read(path)
            if key(record["job"]) != tag or record["digest"] != key([tag, record["value"]]):
                raise ValueError(f"阶段缓存损坏 {path}")
            results.append(dict(record["value"], tag=tag))
        event.update(seconds=time.monotonic()-start)
        return results
