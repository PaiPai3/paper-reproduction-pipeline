"""同一初稿分出直接组和一次审阅组。仅传入公开任务。"""
import json
import sys
import time
from pathlib import Path

from .store import key, save
from study.batch import Batch
from . import pair_review, feedback_review

ADAPTERS = {a.PAPER: a for a in [pair_review, feedback_review]}


def process(engine, items, folder, environment):
    jobs = [i["job"] for i in items]
    a = ADAPTERS[jobs[0]["paper"]]
    if any(key(j) != i["tag"] or j["commit"] != a.COMMIT or j["model"] != engine.which or
           j["paper"] != a.PAPER or j["arm"] not in a.ARMS for j, i in zip(jobs, items)):
        raise ValueError("审阅批次绑定错误")
    a.validate_sources()
    tasks = jobs[0]["group"]
    calls = [[] for _ in tasks]

    def ask(indices, messages, limit, step):
        if not messages:
            return []
        traces = engine.generate(messages, limit)
        if len(traces) != len(messages) or len(traces) != len(indices):
            raise ValueError("模型返回样本数有误")
        for i, msg, trace in zip(indices, messages, traces):
            calls[i].append(dict(trace, messages=msg, limit=limit, step=step, input_hash=key(msg)))
        return [r["response"] for r in traces]

    initial = ask(range(len(tasks)), [a.start(t) for t in tasks], 256, "generate")
    revised, feedback = a.revise(tasks, initial, ask)
    if len(revised) != len(tasks) or len(feedback) != len(tasks):
        raise ValueError("审阅结果不完整")
    for item, job in zip(items, jobs):
        i = tasks.index(job["task"])
        direct = job["arm"] == "direct"
        value = dict(task=tasks[i]["task_id"], arm=job["arm"], calls=calls[i][:1] if direct else calls[i],
                     response=initial[i] if direct else revised[i], environment=environment,
                     feedback=None if direct else feedback[i], shared_first=True)
        tag = item["tag"]
        save(folder / "entries" / (tag+".json"), dict(job=job, value=value, digest=key([tag,value])))
    print(a.PAPER, engine.which, len(items), "slots", sum(map(len, calls)), "responses", flush=True)


def main():
    request = json.load(sys.stdin)
    engine = Batch(request["model"])
    engine.load()
    import transformers
    environment = dict(python=sys.version.split()[0], transformers=transformers.__version__,
                       torch=str(engine.torch.__version__), device=engine.torch.cuda.get_device_name(),
                       greedy=True, thinking=False, dtype="bfloat16")
    groups = {}
    for i in request["jobs"]:
        groups.setdefault(key(i["job"]["group"]), []).append(i)
    for items in groups.values():
        process(engine, items, Path(request["folder"]), environment)


if __name__ == "__main__":
    main()
