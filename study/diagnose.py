"""复核三个实验的调度、原始评分与分支。只将诊断报告写到新路径。"""
import json
import math
import re
from collections import Counter
from unittest.mock import patch
from uuid import uuid4

from repro import registry, runner, store
from repro.human import Evidence, HumanEval
from repro.report import analyze
from repro.store import read
from .audit import solid
from .data import ROOT, DATA, SAMPLE
from .helper_probe import MODELS
from .route_probe import REASON


def missing_input(name, file):
    """模拟单个输入不存在，不修改磁盘。"""
    path = DATA / file
    digest = store.digest

    def without_one(target):
        if path == target:
            raise FileNotFoundError(str(path))
        return digest(target)

    with patch.object(store, "digest", without_one):
        try:
            registry.build(name)
        except FileNotFoundError as exc:
            if str(exc) != str(path):
                raise
            return True
    return False


def replay(name):
    files = read(ROOT / "study/inputs.json")[name]
    blocked = [f for f in files if missing_input(name, f)]
    plan = registry.build(name)
    # 真实的调度和缓存读取逻辑，使用不存在的运行目录，写入留在内存。
    root = ROOT / "runs" / uuid4().hex
    output = {}
    with (patch.object(store, "save", lambda *_: None),
          patch.object(runner, "save", lambda path, obj: output.update({path.name: obj})),
          patch.object(Evidence, "request", autospec=True, side_effect=Evidence.request) as lookup,
          patch.object(HumanEval, "score", autospec=True, side_effect=HumanEval.score) as score,
          patch("subprocess.Popen", side_effect=AssertionError("调度时请求了外部进程"))):
        _, counts = runner.run(plan, root)
    execution = output["execution.json"]
    rows = execution["rows"]
    report = analyze(plan.spec, output["manifest.json"]["tasks"], rows)
    if report["missing"]:
        raise ValueError("存在未配对的结果")
    raw_counts = {}
    for model in plan.spec["models"]:
        totals = []
        for arm in plan.spec["arms"]:
            raw = read(DATA / f"{plan.spec['method']}_{model}_{arm}.json")["verdicts"]
            actual = {r["task"]: r["status"] for r in rows if r["model"] == model and r["arm"] == arm}
            if actual != {"HumanEval/" + i: v for i, v in raw.items()}:
                raise ValueError("逐题映射不符")
            totals.append(sum(v == "pass" for v in raw.values()))
        raw_counts[model] = totals
        if not math.isclose(report["models"][model]["gain_pp"], 100*(totals[1]-totals[0])/len(raw),
                            abs_tol=1e-9):
            raise ValueError("汇总不符")
    return dict(required=len(files), blocked_when_missing=blocked, status=execution["status"],
                rows=len(rows), cache_misses=counts, evidence_lookups=lookup.call_count,
                score_lookups=score.call_count, passed_by_arm=raw_counts)


def label(text):
    # 作者 run_routing.py 的关闭思考模式要求冒号后有理由。
    match = re.match(r"(Easy|Medium|Hard)\s*[:：]\s*(.+)", text, re.I)
    return match[1].capitalize() if match else "Unknown"


def routing(model):
    old = read(DATA / model / "routing.json")
    control = read(DATA / model / "probe_medium.json")
    variant = read(DATA / model / "probe_easy.json")
    if not set(old) == set(control) == set(variant) == set(map(str, SAMPLE)):
        raise ValueError("路由样本错位")
    before = {i: label(v["response"]) for i, v in control.items()}
    after = {i: label(v["response"]) for i, v in variant.items()}
    return dict(identical_traces=sum(old[i]["route"] == control[i] for i in old),
                parser_disagreement=[i for i in old if before[i] != old[i]["label"]],
                copied_reason=sum(REASON in v["response"].splitlines()[0] for v in control.values()),
                original=Counter(before.values()), changed_example=Counter(after.values()),
                changed_branch=[i for i in SAMPLE if (before[str(i)] == "Easy") != (after[str(i)] == "Easy")])


def maven(model):
    legacy = read(DATA / f"maven_{model}_base.json")["verdicts"]
    absent = read(DATA / f"helpers_absent_{model}.json")["verdicts"]
    present = read(DATA / f"helpers_present_{model}.json")["verdicts"]
    if absent.keys() != present.keys() or any(legacy[i] != v for i, v in absent.items()):
        raise ValueError("对照组未重现旧结果")
    base = read(DATA / f"extended_base_only_{model}.json")["values"]
    if len(base) != 164 or len(legacy) != 164:
        raise ValueError("基础评分不完整")
    patched = {**legacy, **present}
    before, after = (read(DATA / f"{s}_{model}.json")["values"] for s in ("cross", "extended"))
    return dict(original_pass=list(legacy.values()).count("pass"),
                helper_recovered=[int(i) for i in absent if absent[i] != "pass" and present[i] == "pass"],
                with_helpers_pass=list(patched.values()).count("pass"), base_only_pass=base.count("pass"),
                base_vs_helpers_diff=[i for i, v in enumerate(base) if (v == "pass") != (patched[str(i)] == "pass")],
                plus_pass=[before.count("pass"), after.count("pass")])


def diagnose():
    return dict(runner={name: replay(name) for name in ("solidcoder", "routinggen", "mavencoder")},
                solid=solid(), routing={m: routing(m) for m in ("coder", "qwen3")},
                base_reference_pass=read(DATA / "extended_base_only_reference.json")["values"].count("pass"),
                maven={m: maven(m) for m in MODELS})


if __name__ == "__main__":
    summary = diagnose()
    store.save(DATA / "diagnosis.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
