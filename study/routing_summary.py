"""把两种诊断试验分开汇总，核对实际模型调用、缓存及预算。"""
import argparse
import json
from collections import Counter
from pathlib import Path

from repro.store import key, read, save
from .check_routing import record
from .data import DATA, ROOT


def summarize(folder):
    manifest = read(folder / "manifest.json")
    spec = manifest["experiment"]
    audit = read(folder / "author_check.json")
    history = [read(p) for p in sorted((folder / "history").glob("*.json"))]
    completed = [r for r in history if r["status"] == "exploratory"]
    if not completed:
        raise ValueError("没有已完成的探索实验")
    initial = completed[0]
    if any(key(r["rows"]) != key(initial["rows"]) for r in completed):
        raise ValueError("同配置重跑产生不同记录")
    if audit["mismatched_rows"] or audit["author_scores"] != [r["score"] for r in initial["rows"]]:
        raise ValueError("两套评分不一致")
    jobs = {tag: record(tag) for tag in audit["stage_tags"]}
    if set(jobs) != {tag for e in initial["stages"] for tag in e["tags"]}:
        raise ValueError("推理记录与评分证据不一致")
    passed, branches, calls = {}, {}, Counter()
    for m in spec["models"]:
        rows = [r for r in initial["rows"] if r["model"] == m]
        passed[m] = {a: sum(r["score"] for r in rows if r["arm"] == a) for a in spec["arms"]}
        branches[m] = Counter(r["approach"] for r in rows if r["arm"] == "routing" and r["repeat"] == 0)
    seconds = Counter()
    for row in jobs.values():
        name = row["job"]["model"] + "/" + row["job"]["arm"]
        calls[name] += len(row["value"]["calls"])
        seconds[name] += row["value"]["seconds"]
    return dict(folder=folder.resolve().relative_to(ROOT).as_posix(), n_tasks=len(manifest["tasks"]),
                candidates=len(initial["rows"]), samples_per_task=spec["repeats"], passed=passed,
                routes=audit["routes"], branches=branches, calls_by_stage=calls,
                inference_seconds={n: round(v, 1) for n, v in seconds.items()},
                author_agreement=audit["n"], easy_samples=audit["easy_samples"],
                identical_easy=audit["identical_easy"], initial_counts=initial["counts"],
                initial_seconds=round(initial["seconds"], 1), last_counts=completed[-1]["counts"],
                completed_runs=len(completed), failed_phases=[r["phase"] for r in history if r["status"] == "interrupted"],
                environments=[json.loads(s) for s in sorted({json.dumps(r["value"]["environment"]) for r in jobs.values()})])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path)
    folders = parser.parse_args().folders
    reports, tags = {}, set()
    for folder in folders:
        if not folder.resolve().is_relative_to((ROOT / "runs").resolve()):
            parser.error("需要 runs 下的实验目录")
        reports[folder.parent.name] = summarize(folder)
        tags.update(read(folder / "author_check.json")["stage_tags"])
    summary = dict(experiments=reports, unique_stages=len(tags),
                   unique_calls=sum(len(record(t)["value"]["calls"]) for t in tags))
    save(DATA / "routing_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
