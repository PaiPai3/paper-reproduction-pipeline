"""分别汇总已发表表格、作者归档、组件验收及本地预测，禁止跨层合并样本量。"""
import random

from repro.registry import build
from repro.store import ROOT, read, save
from .cross_year import published
from .data import human
from .gain import paired
from .interface_checks import ssd
from .multi_audit import audit
from .public_audit import validate
from .repair_archive import archive


def local(name, tests, verified):
    result = audit(name, tests, [])
    folder = ROOT / result["folder"]
    spec = read(folder / "manifest.json")["experiment"]
    rows = read(folder / "execution.json")["rows"]
    scores, tokens = {}, {}
    for m in spec["models"]:
        subset = [r for r in rows if r["model"] == m]
        cells = {(r["task"], r["arm"]): r["score"] for r in subset}
        scores[m] = {tid: tuple(cells[tid, a] for a in spec["arms"]) for tid, _ in cells}
        tokens[m] = {a: sum(r["output_tokens"] for r in subset if r["arm"] == a) for a in spec["arms"]}
    left, right = [scores[m] for m in spec["models"]]
    invalid = sorted(k for k in left if verified[k] != "pass")
    valid = [{k:v for k,v in side.items() if k not in invalid} for side in (left, right)]
    costs = {m:round(tokens[m][spec["arms"][1]] / tokens[m][spec["arms"][0]], 3)
             for m in spec["models"] if tokens[m][spec["arms"][0]]}
    return dict(result, level="local_exploratory", cross_year=False, invalid=invalid, output_tokens=tokens,
                output_token_ratio=costs,
                original=paired(left, right), verified_only=paired(*valid))


def main():
    cases = human()
    tests = {t["task_id"]:t for t in cases}
    examples = validate(cases)
    outcomes = examples["outcomes"]
    pilot = build("howmany_live").spec["options"]["tasks"]
    pool = [i for i in range(len(cases)) if i not in pilot and outcomes[f"HumanEval/{i}"] != "unsupported"]
    draw = random.Random(2026).sample(pool, 17)
    original = sorted(draw[:16])
    checked = [i if outcomes[f"HumanEval/{i}"] == "pass" else draw[16] for i in original]
    if len(set(checked)) != 16 or any(outcomes[f"HumanEval/{i}"] != "pass" for i in checked):
        raise ValueError("替补不满足公开示例校验")
    names, unavailable = ["howmany_live"], []
    for method in ("howmany", "feedback"):
        for split, ids in (("holdout", original), ("checked", checked)):
            name = f"{method}_{split}"
            if build(name).spec["options"]["tasks"] != ids:
                raise ValueError("抽样清单不符 " + name)
            if split == "holdout" and not any((ROOT / "runs" / name).glob("*/execution.json")):
                unavailable.append(name)
            else:
                names.append(name)
    results = dict(published=published(), archive=archive(), interface=ssd(),
                   examples=examples["counts"], draw=draw, unavailable_history=unavailable,
                   experiments={name:local(name, tests, outcomes) for name in names})
    save(ROOT / "runs/evidence.json", results)
    print("published", results["published"]["positive_and_up"])
    for name, run in results["experiments"].items():
        print(name, run["passed"], "invalid", run["invalid"], "tokens", run["output_tokens"])


if __name__ == "__main__":
    main()
