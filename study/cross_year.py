"""PairCoder++ 表 1 的全部 pass@1 跨年代对照。只分析汇总，不推断逐题成绩。"""
import ast
from collections import Counter

from repro.store import ROOT, read
from .data import blob
from .gain import contrast

RUNNERS = {"LiveCodeBench": "lcb", "BigCodeBench": "bcb", "DS-1000": "ds",
           "HumanEval-X C++": "hex", "HumanEval-X Java": "hex", "HumanEval-X JS": "hex",
           "WebApp1K": "webapp", "VerilogEval": "verilog", "RTLLM": "rtllm"}
MODELS = ["doubao-1.5-lite", "doubao-seed-2.0-mini", "deepseek-v3.2", "deepseek-v4-flash"]


def grouping(rows):
    return dict(total=len(rows), baseline_up=sum(r["baseline_up"] for r in rows),
                positive_old=sum(r["old_positive"] for r in rows),
                reduced=sum(r["shrank"] for r in rows),
                increased=sum(r["change_pp"] > 0 for r in rows),
                positive_to_nonpositive=sum(r["old_positive"] and r["new_nonpositive"] for r in rows),
                new_base_reaches_old_method=sum(r["new_base_reaches_old_method"] for r in rows))


def published():
    table = read(ROOT / "study/paircoderplus_table1.json")
    paper = read(ROOT / "papers/paircoderplus.json")
    if (table["commit"] != paper["commit"] or table["paper"] != paper["id"]
            or table["models"] != MODELS or table["arms"] != ["single", "paircoder"]
            or table["metric"] != "pass@1" or table["thinking"] is not False
            or table["evidence"] != "published_aggregate"
            or Counter(r[0] for r in table["rows"]) != Counter(RUNNERS.keys())):
        raise ValueError("论文、协议或表头不一致")
    sources = {}
    for runner in sorted(set(RUNNERS.values())):
        path = f"reproduction/run_{runner}.py"
        tree = ast.parse(blob("PairCoder", table["commit"], path))
        names = [n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        if not {"paper_solve", "single_baseline"} <= set(names):
            raise ValueError("仓库缺少配对入口 " + path)
        if runner == "webapp" and names.count("run_tests") < 3:
            raise ValueError("WebApp1K 反馈入口变化")
        sources[runner] = path
    rows = []
    for bench, *values in table["rows"]:
        if len(values) != 8:
            raise ValueError("缺少一组完整分数")
        for start in [0, 4]:
            rows.append(dict(benchmark=bench, models=MODELS[start//2:start//2+2],
                             runner=sources[RUNNERS[bench]], scoring_feedback=bench=="WebApp1K",
                             **contrast(*values[start:start+4])))
    eligible = [r for r in rows if r["baseline_up"] and r["old_positive"]]
    return dict(level=table["evidence"], source=table["source"], commit=paper["commit"],
                arms=table["arms"], metric=table["metric"], rows=rows,
                all_rows=grouping(rows), positive_and_up=grouping(eligible),
                excluding_webapp=grouping([r for r in eligible if not r["scoring_feedback"]]),
                old_gain_over_1pp=grouping([r for r in eligible if r["old_gain_pp"] > 1]))
