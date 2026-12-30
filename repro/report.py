"""只在完整四格上估计方法增益的变化。"""
from statistics import fmean

from .store import encode, publish, read, save


def analyze(spec, tasks, rows):
    models, arms = spec["models"], spec["arms"]
    expected = [(model, arm, rep) for model in models for arm in arms for rep in range(spec["repeats"])]
    grouped = {t: {} for t in tasks}
    for row in rows:
        slot = row["model"], row["arm"], row["repeat"]
        tid = row["task"]
        if tid not in grouped or slot not in expected or slot in grouped[tid]:
            raise ValueError(f"未知或重复的实验记录 {tid} {slot}")
        grouped[tid][slot] = row
    complete, missing = {}, {}
    for tid, group in grouped.items():
        absent = [dict(model=m, arm=a, repeat=r, status=group.get((m, a, r), {}).get("status", "absent"))
                  for m, a, r in expected if group.get((m, a, r), {}).get("score") is None]
        if absent:
            missing[tid] = absent
        else:
            complete[tid] = group
    result = dict(n=len(complete), missing=missing, models={}, change_pp=None)
    if not complete:
        return result
    for model in models:
        differences, baseline, changed = [], [], []
        for group in complete.values():
            a, b = [[group[model, arm, rep] for rep in range(spec["repeats"])] for arm in arms]
            base = fmean(x["score"] for x in a)
            baseline.append(base)
            differences.append(fmean(x["score"] for x in b) - base)
            if all(x.get("input_hash") for x in a + b):
                changed.append(any(x["input_hash"] != y["input_hash"] for x, y in zip(a, b)))
        gain = fmean(differences)
        result["models"][model] = dict(baseline_pct=fmean(baseline)*100, method_pct=(fmean(baseline)+gain)*100,
             gain_pp=gain*100, wins=sum(d > 0 for d in differences), losses=sum(d < 0 for d in differences),
             ties=differences.count(0), changed_lists=sum(changed) if changed else None)
    old, new = models
    result["change_pp"] = result["models"][new]["gain_pp"] - result["models"][old]["gain_pp"]
    result["upgrade_pp"] = result["models"][new]["baseline_pct"] - result["models"][old]["baseline_pct"]
    result["coverage_pp"] = result["models"][new]["baseline_pct"] - result["models"][old]["method_pct"]
    return result


def report(folder):
    manifest, run = read(folder / "manifest.json"), read(folder / "execution.json")
    spec = manifest["experiment"]
    rows = run["rows"]
    result = dict(status=run["status"], calibration=run["calibration"], evidence=manifest["evidence"],
                  metric=manifest["metric"], excluded=manifest["excluded"])
    lines = [f"# {spec['claim']}", "", f"{manifest['evidence']}　｜　{manifest['metric']}　｜　{run['status']}",
             "", spec["source"], "", f"对照组 `{spec['arms'][0]}`，方法组 `{spec['arms'][1]}`。"]
    gate = run["calibration"]
    if "measured_pct" in gate:
        lines += ["", f"旧模型参照校准使用 {spec['calibration']['n']} 题，最大误差 {gate['max_error_pp']:.6f} 个百分点。"]
    if run["status"] == "exploratory":
        lines += ["", "未做原模型校准。" + gate["reason"]]
    if "stages" in run:
        result["counts"] = run["counts"]
        result["stages"] = run["stages"]
        previous = (read(p) for p in sorted((folder / "history").glob("*.json")))
        first = next((r for r in previous if r["status"] in ("exploratory", "complete", "smoke")), None)
        lines += ["", "## 执行记录", ""]
        if first:
            lines += [f"首次成功运行耗时 {first['seconds']:.1f} 秒，新增 {first['counts']['predicted']} 份候选，"
                      f"执行 {first['counts']['scored']} 份未缓存的测试程序。以下列出最近一次运行。", ""]
        lines += [
                  f"每组每题 {spec['repeats']} 份候选，按题平均通过比例。"
                  f"本次新增 {run['counts']['predicted']} 份候选，"
                  f"独立执行 {run['counts']['scored']} 份未缓存的测试程序。"
                  "相同的测试程序可共用评分。", "",
                  "| 阶段进程 | 模型 | 任务单元 | 新执行 | 用时（秒） |",
                  "|---|---|---:|---:|---:|"]
        for event in run["stages"]:
            lines.append(f"| {event['worker']} | {event['model']} | {event['requested']} | "
                         f"{event['new']} | {event.get('seconds', 0):.2f} |")
        lines += ["", "一个单元对应一次分类或一道题在一个条件下的整组候选。"
                  "可在[历次执行](history)中核对首次生成和重跑，并通过"
                  "[阶段记录](execution.json)中的摘要查找[原始推理记录](../../stages/entries)。"]
        if "context" in run:
            lines += ["", "## 分组结果"]
    if run["status"] in ("complete", "smoke", "exploratory"):
        result.update(analyze(spec, manifest["tasks"], rows))
        lines += ["", f"进入矩阵 {len(manifest['tasks'])} 题，四组完整 {result['n']} 题，缺失 {len(result['missing'])} 题。"]
        if run["status"] == "smoke":
            lines.append("小样本仅检查接线，未通过完整校准流程。")
        if result["n"]:
            lines += ["", "| 模型 | 对照 | 方法 | 增益（百分点） | 胜 / 负 / 平 |",
                      "|---|---:|---:|---:|---:|"]
            for model in spec["models"]:
                r = result["models"][model]
                lines.append(f"| {manifest['models'][model]['name']} | {r['baseline_pct']:.2f}% | "
                             f"{r['method_pct']:.2f}% | {r['gain_pp']:+.2f} | {r['wins']} / {r['losses']} / {r['ties']} |")
            lines += ["", f"第二款模型相对第一款的增益变化为 **{result['change_pp']:+.2f} 个百分点**。"]
            lines += ["", f"直接换模型的基线变化为 {result['upgrade_pp']:+.2f} 个百分点。"
                      f"第二款模型基线相对第一款模型加方法为 {result['coverage_pp']:+.2f} 个百分点。"]
            for model, r in result["models"].items():
                if r["changed_lists"] is not None:
                    lines.append(f"在 {model} 上有 {r['changed_lists']} 题的检索列表或顺序发生变化。")
        if result["missing"]:
            lines += ["", "缺失题目和对应条件如下。"]
            for tid, slots in result["missing"].items():
                lines.append(f"- {tid}　" + "、".join(f"{r['model']}/{r['arm']}/{r['repeat']}" for r in slots))
    else:
        lines += ["", "未发布跨模型差值。请检查校准或运行故障。", "", str(gate)]
    if manifest["excluded"]:
        lines += ["", "未进入矩阵的题目（无适用标签或无可用历史记录）", "", "、".join(manifest["excluded"])]
    lines += ["", "以上结果限于当前配置，不能单凭试点判断原论文方法是否失效。",
              "", "[配置及版本](manifest.json) · [逐题结果](rows.jsonl) · [汇总](summary.json)"]
    save(folder / "summary.json", result)
    publish(folder / "rows.jsonl", b"".join(encode(r)+b"\n" for r in rows))
    publish(folder / "report.md", ("\n".join(lines)+"\n").encode())
    return result
