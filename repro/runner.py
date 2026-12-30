"""单写者任务调度。新模型受旧模型校准门槛约束。"""
import logging
import platform
import time
from pathlib import Path
from statistics import fmean

from .store import cached, digest, key, save


def implementation_id(plan):
    folder = Path(__file__).parent
    return key([digest(folder / f) for f in plan.adapter_files] + [platform.python_version()])


def calibrate(rows, spec):
    if spec["calibration"].get("mode") == "exploratory":
        return dict(passed=None, reason=spec["calibration"]["reason"])
    values = []
    for arm in spec["arms"]:
        matched = [r for r in rows if r["arm"] == arm and r["score"] is not None]
        if len(matched) != spec["calibration"]["n"] * spec["repeats"]:
            return {"passed": False, "reason": "校准题数不符"}
        values.append(100 * fmean(r["score"] for r in matched))
    target = spec["calibration"]["expected_pct"]
    errors = [v - t for v, t in zip(values, target, strict=True)]
    worst = max(abs(errors[0]), abs(errors[1]), abs(errors[1] - errors[0]))
    return {"passed": worst <= spec["calibration"]["tolerance_pp"] + 1e-9,
            "measured_pct": values, "expected_pct": target, "max_error_pp": worst}


def run(plan, root, smoke=0):
    from .batch_run import BatchPlan, run_batch
    if isinstance(plan, BatchPlan):
        if plan.spec["paper"] in ("howmany", "feedback") and plan.spec["benchmark"] == "humaneval":
            from study.public_audit import require_verified
            require_verified(plan.bench.tasks()[:smoke or None])
        return run_batch(plan, root, smoke)
    spec = plan.spec
    tasks = plan.bench.tasks()
    if smoke:
        tasks = tasks[:smoke]
    if not tasks or len({t.key for t in tasks}) != len(tasks):
        raise ValueError("题目清单为空或重复")
    implementation = implementation_id(plan)
    manifest = dict(experiment=spec, paper=plan.paper, models=plan.models, smoke=smoke,
                    metric=plan.bench.metric, evidence=plan.evidence, excluded=plan.bench.excluded,
                    implementation=implementation, label_digest=plan.bench.labels,
                    tasks={t.key: key(t.public) for t in tasks})
    out = root / spec["id"] / key(manifest)[:16]
    save(out / "manifest.json", manifest)
    rows, counts = [], dict(predicted=0, scored=0)
    gate = {"passed": False, "reason": "未校准"}
    failures = 0
    for position, name in enumerate(spec["models"]):
        model = plan.connect(name)
        try:
            for repeat in range(spec["repeats"]):
                for index, task in enumerate(tasks):
                    for arm in spec["arms"][::(-1 if (index + repeat) % 2 else 1)]:
                        unit = dict(model=name, arm=arm, task=task.key, repeat=repeat)
                        identity = dict(unit, method=spec["method"], paper=plan.paper["commit"],
                                        benchmark=spec["benchmark"], roles=spec["roles"],
                                        backend=plan.models[name], inputs=key(task.public),
                                        implementation=implementation)
                        if "options" in spec:
                            identity["options"] = spec["options"]
                        row = dict(unit, score=None, status="error")
                        for attempt in range(1, spec["retries"] + 2):
                            start = time.monotonic()
                            try:
                                pred, tag, reused = cached(root / "predictions", identity,
                                    lambda: plan.method.predict(task, arm, {r: model for r in spec["roles"]}))
                                counts["predicted"] += int(not reused)
                                score_key = [spec["benchmark"], spec["evaluator"], plan.bench.labels,
                                             task.key, key(task.public), key(pred)]
                                result, grade, loaded = cached(root / "scores", score_key,
                                    lambda: plan.bench.score(task, pred))
                                counts["scored"] += int(not loaded)
                                value = result["score"]
                                if value is not None and not 0 <= value <= 1:
                                    raise ValueError("分数越界")
                                calls = pred.get("calls")
                                row.update(result, prediction=tag, grade=grade, input_hash=pred.get("input_hash"),
                                           input_tokens=None if calls is None else sum(c["input_tokens"] for c in calls),
                                           output_tokens=None if calls is None else sum(c["output_tokens"] for c in calls))
                                logging.info("%s attempt=%d prediction_cached=%s score_cached=%s seconds=%.3f",
                                             unit, attempt, reused, loaded, time.monotonic() - start)
                                break
                            except (OSError, RuntimeError) as exc:
                                logging.exception("%s attempt=%d", unit, attempt)
                                model.close()
                                if attempt == spec["retries"] + 1:
                                    failures += 1
                                    row.update(reason=str(exc))
                        rows.append(row)
                        if row["status"] == "error":
                            break
                    if failures:
                        break
                if failures:
                    break
        finally:
            model.close()
        if failures:
            break
        if position == 0:
            gate = {"passed": None, "reason": "冒烟测试跳过校准"} if smoke else calibrate(rows, spec)
            if gate["passed"] is False:
                break
    status = ("interrupted" if failures else "blocked" if gate["passed"] is False
              else "smoke" if smoke else "exploratory" if gate["passed"] is None else "complete")
    save(out / "execution.json", dict(status=status, calibration=gate, rows=rows))
    return out, counts
