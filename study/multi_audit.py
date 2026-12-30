"""跨仓库的来源、条件和分数审计。额外用固定 HumanEval 评分器逐条复核。"""
import argparse
from collections import Counter

from repro.registry import build
from repro.runner import implementation_id
from repro.store import ROOT, key, read, save
from repro.report import analyze
from repro.repair import verify_trace
from .check_routing import record, evaluate
from .data import human

IDS = ("story_live","think_live","pair_live","feedback_live","solid_live","maven_live")


def audit(name, tests, checks):
    plan = build(name)
    spec = plan.spec
    method = plan.method.method if spec["method"] == "mixed_chat" else plan.method
    folders = []
    for p in (ROOT/"runs"/name).glob("*/manifest.json"):
        m = read(p)
        if (m["experiment"] == spec and not m["smoke"] and m["paper"] == plan.paper
                and m["models"] == plan.models and m["implementation"] == implementation_id(plan)
                and m["label_digest"] == plan.bench.labels):
            folders.append(p.parent)
    folder, = folders
    history = [read(p) for p in sorted((folder/"history").glob("*.json"))]
    completed = [h for h in history if h["status"]=="exploratory"]
    initial = completed[0]
    if any(h["rows"] != initial["rows"] for h in completed):
        raise ValueError("重复运行不一致")
    public = {t.key: t.public["problem"] for t in plan.bench.tasks()}
    if analyze(spec, public, initial["rows"])["missing"]:
        raise ValueError("存在未配对记录")
    counts = Counter()
    drafts = {}
    for r in initial["rows"]:
        src = record(r["prediction"])
        j, v = src["job"], src["value"]
        if (j["paper"] != spec["paper"] or j["commit"] != plan.paper["commit"] or
                j["task"] != public[r["task"]] or j["arm"] != r["arm"] or j["model"] != r["model"]):
            raise ValueError("候选与实验不符")
        if spec["method"] == "prompt_chain" or (spec["method"] == "mixed_chat" and spec["paper"] != "howmany"):
            adapter = method.adapter
            history = []
            for c in v["calls"]:
                if c["messages"] != adapter.messages(j["task"], j["arm"], history):
                    raise ValueError("提示与适配器不符")
                history.append(c["response"])
            code = adapter.extract(history[-1], j["task"])
            counts["responses"] += len(v["calls"])
        elif spec["method"] in ("iterative_review", "mixed_chat"):
            a = method.a
            verify_trace(a, j["task"], j["arm"], v)
            if drafts.setdefault((j["model"], r["task"]), v["calls"][0]) != v["calls"][0]:
                raise ValueError("两组初稿不符")
            code = a.extract(v["response"], j["task"])
            if j["arm"] != "direct":
                counts["responses"] += len(v["calls"])
                counts["revised"] += int(len(v["calls"]) > 1)
                counts["public_pass"] += int(v["feedback"][-1] == "pass")
                counts["public_pass_hidden_fail"] += int(v["feedback"][-1] == "pass" and not r["score"])
        else:
            code = plan.method.a.extract(v["response"])
            if j["arm"] != "direct":
                counts["responses"] += len(v["calls"])
                counts["revised"] += int(r["revised"])
                counts["noerror"] += int("NOERROR" in v["feedback"])
                counts["public_pass"] += int(v["feedback"]=="pass")
        counts["final_cap"] += int(r["capped"][-1])
        if key(code) != r["code_digest"]:
            raise ValueError("二次提取的代码不一致")
        checks.append((tests[r["task"]], code, r["score"], r["prediction"]))
    stats = {m: [sum(r["score"] for r in initial["rows"] if r["model"]==m and r["arm"]==a)
                 for a in spec["arms"]] for m in spec["models"]}
    return dict(folder=folder.relative_to(ROOT).as_posix(), commit=plan.paper["commit"], passed=stats,
                slots=len(initial["rows"]), details=counts, first_counts=initial["counts"],
                first_seconds=round(initial["seconds"],1), completed=len(completed), last_counts=completed[-1]["counts"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cross-check",action="store_true")
    parser.add_argument("--experiments", nargs="+", help="指定批次，默认使用首批六个配置")
    args = parser.parse_args()
    tests = {t["task_id"]:t for t in human()}
    checks = []
    ids = args.experiments or IDS
    if len(set(ids)) != len(ids):
        parser.error("实验名重复")
    reports = {name:audit(name, tests, checks) for name in ids}
    summary = dict(experiments=reports, slots=len(checks), responses=sum(r["details"]["responses"] for r in reports.values()))
    if args.cross_check:
        scores = evaluate([(p,c) for p,c,_,_ in checks])
        summary["cross_check_mismatches"] = [tag for (_,_,v,tag),s in zip(checks,scores,strict=True) if v!=s]
        filename = "multi_audit.json" if not args.experiments else "audit_" + key(ids)[:16] + ".json"
        save(ROOT/"runs"/filename, summary)
        print(filename)
    for name, data in reports.items():
        print(name,data["passed"], data["details"], data["last_counts"])
    print("slots",len(checks),"responses",summary["responses"],"mismatches",summary.get("cross_check_mismatches"))
    return int(bool(summary.get("cross_check_mismatches")))


if __name__ == "__main__":
    raise SystemExit(main())
