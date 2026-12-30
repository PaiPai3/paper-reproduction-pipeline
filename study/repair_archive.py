"""重算 How Many Tries 主表。记录只包含判定，无法从这里重跑代码。"""
import json
import re

from repro.howmany_review import COMMIT
from repro.store import ROOT, read
from .data import blob
from .gain import paired

REPO = "iterative-code-repair"
MODELS = ("Llama-3.1-8B", "Llama-3.3-70B", "Llama-4-Scout-17B", "Llama-4-Maverick-17B",
          "Qwen3-32B", "Gemini-2.5-Flash", "Gemini-2.5-Pro")


def outcomes(records, name, n):
    result = {}
    calls = 0
    for record in records:
        tid, trace = record["task_id"], record["rounds"]
        if (tid in result or record["model"] != name or not 1 <= len(trace) <= 5
                or record["total_rounds"] != len(trace)):
            raise ValueError("题目、模型或轮次异常")
        for step, entry in enumerate(trace):
            if (entry["round"] != step or type(entry["passed"]) is not bool
                    or entry["error_type"] == "api_error" or (entry["passed"] and step != len(trace)-1)):
                raise ValueError("发现缺失调用或停止条件异常")
        final = trace[-1]["passed"]
        if (record["final_passed"] is not final or (not final and len(trace) != 5)
                or record["rounds_to_pass"] != (len(trace)-1 if final else -1)):
            raise ValueError("轮次与终局不一致")
        result[tid] = trace[0]["passed"], final
        calls += len(trace)
    if len(result) != n:
        raise ValueError("题数不符")
    return result, calls


def archive():
    paper = read(ROOT / "papers/howmany.json")
    if paper["commit"] != COMMIT:
        raise ValueError("论文登记与归档版本不符")
    text = blob(REPO, COMMIT, "README.md").decode()
    data = {}
    for bench, n, suffix in [("HumanEval", 164, ""), ("MBPP Sanitized", 257, "_mbpp")]:
        table = text.split(f"### {bench} ({n} problems)", 1)[1].split("\n#", 1)[0]
        tasks, metrics = {}, {}
        for model in MODELS:
            folder = "vertex/" if model.startswith("Gemini") else ""
            path = f"results/{folder}{model}{suffix}.json"
            rows, calls = outcomes(json.loads(blob(REPO, COMMIT, path)), model, n)
            if bench == "HumanEval" and set(rows) != {f"HumanEval/{i}" for i in range(n)}:
                raise ValueError("HumanEval 题号不完整")
            if bench == "MBPP Sanitized" and not all(re.fullmatch(r"Mbpp/\d+", t) for t in rows):
                raise ValueError("MBPP 题号异常")
            tasks[model] = rows
            base, final = map(sum, zip(*rows.values()))
            label = model.replace("-", " ")
            line, = [s for s in table.splitlines() if s.startswith("| " + label + " ")]
            reported = [float(s) for s in re.findall(r"(\d+\.\d+)(?:%| pp)", line)]
            recomputed = [round(100*x/n, 1) for x in (base, final, final-base)]
            if recomputed != reported:
                raise ValueError((model, reported, recomputed))
            metrics[model] = dict(path=path, calls=calls, base=base, final=final,
                                  gain_pp=recomputed[2], repaired_fraction=(final-base)/(n-base) if n>base else None)
        # 同系列的两组横截面对照。模型规模、架构也在变化，不能当作时间效应。
        pairs = {f"{a} / {b}": paired(tasks[a], tasks[b]) for a,b in [(MODELS[0], MODELS[1]),
                                                                    (MODELS[2], MODELS[3])]}
        if any(rows.keys() != tasks[MODELS[0]].keys() for rows in tasks.values()):
            raise ValueError("模型间题集不一致")
        data[bench] = dict(n=n, models=metrics, pairs=pairs)
    return dict(commit=COMMIT, source=paper["repository"], level="archived_verdicts",
                feedback="scoring_tests", cross_year=False, benchmarks=data)
