"""按阶段执行作者项目，共用单题调度器的校准、配对和报告。"""
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from .contracts import BatchBenchmark, BatchMethod
from .stages import Stages
from .store import digest, key, save


@dataclass
class BatchPlan:
    spec: dict
    paper: dict
    models: dict
    bench: BatchBenchmark
    method: BatchMethod
    evidence: str
    adapter_files: tuple[str, ...]


def verify_matrix(spec, tasks, name, predictions):
    expected = {(t.key, arm, r) for t in tasks for arm in spec["arms"] for r in range(spec["repeats"])}
    actual = {(p["task"], p["arm"], p["repeat"]) for p in predictions}
    if (actual != expected or len(predictions) != len(expected) or
            any(p["model"] != name or not isinstance(p["code"], str) for p in predictions)):
        raise ValueError("批次有缺失、重复或错配的预测")


def run_batch(plan, root, smoke):
    from .runner import calibrate, implementation_id
    spec = plan.spec
    tasks = plan.bench.tasks()[:smoke or None]
    if not tasks or len({t.key for t in tasks}) != len(tasks):
        raise ValueError("题目清单为空或重复")
    version = implementation_id(plan)
    stages = Stages(root, key([version, plan.paper["commit"]]))
    manifest = dict(experiment=spec, paper=plan.paper, models=plan.models, smoke=smoke,
                    metric=plan.bench.metric, evidence=plan.evidence, excluded=plan.bench.excluded,
                    implementation=version, label_digest=plan.bench.labels,
                    scheduler=digest(Path(__file__)), tasks={t.key: key(t.public) for t in tasks})
    out = root / spec["id"] / key(manifest)[:16]
    save(out / "manifest.json", manifest)
    counts = dict(predicted=0, scored=0)
    execution = dict(status="interrupted", rows=[], stages=stages.events,
                     calibration=dict(passed=False, reason="未完成"), counts=counts)
    start = time.monotonic()
    try:
        execution["phase"] = "controls"
        execution["controls"] = plan.bench.controls(root, tasks)
        execution["phase"] = "prepare"
        context = plan.method.prepare(stages, tasks)
        execution["context"] = context
        for index, name in enumerate(spec["models"]):
            execution["phase"] = "generate/" + name
            first = len(stages.events)
            predictions = plan.method.generate(stages, tasks, name, context)
            verify_matrix(spec, tasks, name, predictions)
            counts["predicted"] += sum(e["new"] for e in stages.events[first:]) * spec["repeats"]
            execution["phase"] = "score/" + name
            rows, fresh = plan.bench.score_many(root, predictions)
            counts["scored"] += fresh
            execution["rows"].extend(rows)
            if index == 0:
                gate = dict(passed=None, reason="冒烟测试") if smoke else calibrate(rows, spec)
                execution["calibration"] = gate
                if gate["passed"] is False:
                    execution["status"] = "blocked"
                    break
        else:
            execution["status"] = "smoke" if smoke else "exploratory" if gate["passed"] is None else "complete"
        execution["phase"] = "done"
    except Exception as exc:
        logging.exception("批次中止 %s %s", spec["id"], execution["phase"])
        execution["error"] = str(exc)
        raise
    finally:
        execution["seconds"] = time.monotonic()-start
        save(out / "execution.json", execution)
        save(out / "history" / f"{time.time_ns()}.json", execution)
    return out, counts
