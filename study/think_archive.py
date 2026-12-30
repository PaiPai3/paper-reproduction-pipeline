"""按作者 HumanEval 判题拼接方式，对四组原始输出单独重测。"""
import csv
import io
from collections import Counter
from repro.store import key, save, cached
from repro.think_prompt import COMMIT, ARMS, extract
from .data import ROOT, human, blob
from .evaluate import BOOT, IMAGE, execute

OUT = ROOT / "runs" / "think_archive"


def check(model, tasks):
    path = f"results/{model}/generation_humaneval.csv"
    rows = list(csv.DictReader(io.StringIO(blob("cot-llm-probing", COMMIT, path).decode())))
    if len(rows) != len(tasks) or set(tasks) != {r["id"] for r in rows}:
        raise ValueError("题号不符")
    summary = {}
    for arm in ARMS:
        programs, original = [], []
        for row in rows:
            case = tasks[row["id"]]
            code = extract(row[arm+"_output"], case)
            entry = case["entry_point"]
            if f"def {entry}" not in code:
                code = case["prompt"] + code
            programs.append(code + "\n" + case["test"] + f"\ncheck({entry})")
            original.append({"True": True, "False": False}[row[arm+"_pass"]])
        values, tag, reused = cached(OUT / "tests", [BOOT, IMAGE, 5, programs], lambda: execute(programs, 5))
        diff = [r["id"] for r, expected, actual in zip(rows, original, values, strict=True) if expected != (actual=="pass")]
        summary[arm] = dict(original=sum(original), retested=values.count("pass"), mismatch=diff,
                            tag=tag, n=len(rows), status=Counter(v.split(":")[0] for v in values))
        print(model, arm, sum(original), values.count("pass"), diff, "cached", reused, flush=True)
    return summary


if __name__ == "__main__":
    tasks = {r["task_id"]: r for r in human()}
    models = ["qwen_coder", "qwen_coder_instruct", "deepseek_coder", "deepseek_coder_instruct"]
    stats = {model: check(model, tasks) for model in models}
    save(OUT / "summary.json", dict(commit=COMMIT, benchmark=key(tasks), results=stats))
