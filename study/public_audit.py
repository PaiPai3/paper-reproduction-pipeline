"""在独立评测进程用参考解核验公开示例。只导出题号和状态。"""
from collections import Counter

from repro.feedback_review import examples
from repro.store import ROOT, cached, key, save
from .data import human
from .evaluate import BOOT, IMAGE, execute


def validate(cases, executor=None):
    programs, parsed, outcomes = [], [], {}
    for case in cases:
        task = {k: case[k] for k in ("task_id", "entry_point", "prompt")}
        tid = task["task_id"]
        try:
            checks = examples(task)
        except (ValueError, SyntaxError, IndexError):
            outcomes[tid] = "unsupported"
            continue
        parsed.append(tid)
        source = task["prompt"] + case["canonical_solution"] + "\n" + "\n".join(checks)
        programs.append("exec(" + repr(source) + ", {})")
    if programs:
        identity = [BOOT, IMAGE, 3, programs]
        verdicts, _, _ = cached(ROOT / "runs/public_controls", identity, lambda: (executor or execute)(programs, 3))
        for tid, result in zip(parsed, verdicts, strict=True):
            outcomes[tid] = result
    return dict(dataset_digest=key(cases), evaluator=IMAGE, counts=dict(Counter(outcomes.values())),
                outcomes=outcomes)


def require_verified(tasks):
    outcomes = validate(human())["outcomes"]
    rejected = {t.key: outcomes[t.key] for t in tasks if outcomes[t.key] != "pass"}
    if rejected:
        raise ValueError(f"公开示例未通过参考解校验，不能用于反馈 {rejected}")


def main():
    result = validate(human())
    save(ROOT / "runs/public_examples.json", result)
    print(result["counts"])
    print([k for k,v in result["outcomes"].items() if v not in ("pass", "unsupported")])


if __name__ == "__main__":
    main()
