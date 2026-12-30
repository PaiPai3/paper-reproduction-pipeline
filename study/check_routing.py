"""用仓库原版 check_correctness 逐条交叉验证，作者评分函数及候选只在断网容器执行。"""
import argparse
import json
from collections import Counter
from pathlib import Path

from repro.report import analyze
from repro.store import cached, key, read, save
from .data import ROUTE, ROOT, blob, human
from .evaluate import BOOT, IMAGE, execute

EVALUATOR = "HumanEval/Qwen2.5-Coder-3B-Instruct/evaluate/human_eval/execution.py"


def evaluate(cases):
    source = blob("RoutingGen", ROUTE, EVALUATOR).decode()
    programs = []
    for problem, completion in cases:
        # 保留作者的超时、进程、异常判定和输入输出限制。外层超时仅防评分器本身卡死。
        programs.append(f"ns = {{}}\nexec({source!r}, ns)\n"
                        f"r = ns['check_correctness']({problem!r}, {completion!r}, 3.0)\n"
                        "if not r['passed']: raise ValueError('rejected')\n")
    def check():
        results = execute(programs, seconds=9)
        if any(v not in ("pass", "ValueError: rejected") for v in results):
            raise RuntimeError(f"作者评分器运行异常 {results}")
        return [int(v == "pass") for v in results]

    return cached(ROOT / "runs/author_check", [BOOT, IMAGE, programs], check)[0]


def record(tag):
    obj = read(ROOT / "runs/stages/entries" / (tag + ".json"))
    if key(obj["job"]) != tag or key([tag, obj["value"]]) != obj["digest"]:
        raise ValueError("阶段产物损坏")
    return obj


def verify(folder):
    manifest = read(folder / "manifest.json")
    spec = manifest["experiment"]
    run = read(folder / "execution.json")
    if (manifest["paper"]["commit"] != ROUTE or spec["method"] != "author_functions"
            or run["status"] not in ("smoke", "exploratory")):
        raise ValueError("需要完整的 RoutingGen 作者函数试验结果")
    rows = run["rows"]
    if analyze(spec, manifest["tasks"], rows)["missing"]:
        raise ValueError("不能验证缺失的候选")
    tasks = {r["task_id"]: r for r in human()}
    cases = []
    for tid in manifest["tasks"]:
        cases.extend([(tasks[tid], tasks[tid]["canonical_solution"]), (tasks[tid], "\n    raise NotImplementedError")])
    expected = [1, 0] * len(manifest["tasks"])
    examples, approaches = {}, Counter()
    for row in rows:
        job = record(row["prediction"])
        input_data, value = job["job"], job["value"]
        task, model, arm, r = (row[k] for k in ("task", "model", "arm", "repeat"))
        code = value["solutions"][r]
        if (key(code) != row["code_digest"] or input_data["model"] != model
                or input_data["arm"] != arm or value["task"] != task):
            raise ValueError("预测来源与汇总错位")
        if arm == "routing" and input_data["task"]["routing_label"] != run["context"][task]["label"]:
            raise ValueError("路由与生成条件不符")
        if arm == "routing" and value["approach"] == "fewshot":
            examples[model, task, r] = row["code_digest"]
        if r == 0:
            approaches[model, arm, value["approach"]] += 1
        cases.append((tasks[task], code))
    actual = evaluate(cases)
    if actual[:len(expected)] != expected:
        raise ValueError("作者评分器未通过正负对照")
    difference = [i for i, (v, row) in enumerate(zip(actual[len(expected):], rows, strict=True))
                  if v != row["score"]]
    direct = {(r["model"], r["task"], r["repeat"]): r["code_digest"] for r in rows if r["arm"] == "fewshot"}
    tags = {r["prediction"] for r in rows} | {c["tag"] for c in run["context"].values() if "tag" in c}
    calls = [c for tag in tags for c in record(tag)["value"]["calls"]]
    summary = dict(author_commit=ROUTE, evaluator=EVALUATOR, controls=len(expected), n=len(rows),
                   mismatched_rows=difference, identical_easy=sum(v == direct[k] for k, v in examples.items()),
                   easy_samples=len(examples), approaches={"/".join(k): v for k, v in approaches.items()},
                   logical_calls=len(calls), routes=Counter(c["label"] for c in run["context"].values()),
                   stage_tags=sorted(tags), author_scores=actual[len(expected):])
    save(folder / "author_check.json", summary)
    print(folder, json.dumps({k: v for k, v in summary.items() if k not in ("stage_tags", "author_scores")}))
    return not difference


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path)
    paths = parser.parse_args().folders
    if not all(p.resolve().is_relative_to((ROOT / "runs").resolve()) for p in paths):
        parser.error("只接受当前项目 runs 下的批次目录")
    raise SystemExit(int(not all([verify(p) for p in paths])))
