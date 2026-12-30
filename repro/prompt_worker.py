"""批量贪心推理，复用离线模型，在固定分组中保留每题每轮调用记录。"""
import json
import sys
import time
from pathlib import Path

from study.batch import Batch
from .prompt_catalog import module_for
from .store import key, save


def process(items, engine, folder, environment):
    jobs = [i["job"] for i in items]
    adapter = module_for(jobs[0]["paper"])
    arm = jobs[0]["arm"]
    limits = adapter.limits(arm)
    if any(j["arm"] != arm or j["paper"] != adapter.PAPER or j["commit"] != adapter.COMMIT
           or j["limits"] != limits or j["model"] != engine.which or key(j) != i["tag"]
           for j, i in zip(jobs, items)):
        raise ValueError("跨版本、条件或模型的推理请求")
    adapter.validate_sources()
    calls = [[] for _ in jobs]
    started = time.monotonic()
    for limit in limits:
        messages = [adapter.messages(j["task"], arm, [c["response"] for c in history])
                    for j, history in zip(jobs, calls)]
        traces = engine.generate(messages, limit)
        if len(traces) != len(jobs):
            raise ValueError("模型未返回全部结果")
        for msg, trace, history in zip(messages, traces, calls):
            history.append(dict(trace, messages=msg, input_hash=key(msg), limit=limit))
    for item, job, history in zip(items, jobs, calls):
        tag = item["tag"]
        value = dict(task=job["task"]["task_id"], arm=arm, calls=history, environment=environment,
                     batch_seconds=time.monotonic()-started)
        save(folder / "entries" / (tag+".json"), dict(job=job, value=value, digest=key([tag, value])))
    print(adapter.PAPER, engine.which, arm, len(jobs), "tasks", len(limits), "stages", flush=True)


def main():
    request = json.load(sys.stdin)
    folder = Path(request["folder"])
    engine = Batch(request["model"])
    engine.load()
    import transformers
    environment = dict(python=sys.version.split()[0], transformers=transformers.__version__,
                       torch=str(engine.torch.__version__), device=engine.torch.cuda.get_device_name(),
                       greedy=True, thinking=False, dtype="bfloat16")
    # 保留批次成员，续跑时不会把不同的组混到一起。
    groups = {}
    for item in request["jobs"]:
        job = item["job"]
        groups.setdefault((job["paper"], job["arm"], tuple(job["batch"])), []).append(item)
    for items in groups.values():
        process(items, engine, folder, environment)


if __name__ == "__main__":
    main()
