"""复核论文主表、逐题差异和输出长度。只读原始记录，生成可追溯汇总。"""
import csv
import io
import json
from collections import Counter
from repro.store import publish, read, save
from .data import DATA, SAMPLE, SOLID
from .evaluate import dataset


def solid():
    result = {}
    for m in ("gpt-oss-120b","grok-4.1-fast"):
        verdicts = {}
        result[m] = {}
        for arm in ("CodeSIM","SolidCoder"):
            f = f"results/HumanEval/{arm}/{m}/Python3-0-0.95-1/Run-1/Results.jsonl"
            official = dataset("SolidCoder", SOLID, f)
            script = read(DATA / f"solid_{m}_{arm}.json")["verdicts"]
            module = read(DATA / f"module_{m}_{arm}.json")["verdicts"]
            verdicts[arm] = {int(i) for i,v in module.items() if v == "pass"}
            if verdicts[arm] != {i for i,r in enumerate(official) if r["is_solved"]}:
                raise ValueError("作者判定与模块模式重测不一致")
            result[m][arm] = dict(passed=len(verdicts[arm]),script_mismatch=[
                i for i in range(164) if (script[str(i)]=="pass") != (i in verdicts[arm])])
        result[m]["wins"] = sorted(verdicts["SolidCoder"] - verdicts["CodeSIM"])
        result[m]["losses"] = sorted(verdicts["CodeSIM"] - verdicts["SolidCoder"])
    return result


def maven():
    rows = []
    extended = read(DATA / "extended_reference.json")["values"]
    invalid = [i for i,v in enumerate(extended) if v!="pass"]
    if len(extended)!=164:
        raise ValueError("参考答案不完整")
    stats = {}
    for m in ("gpt-4.1-nano","gpt-4o-mini","qwen3-coder-plus"):
        first = read(DATA / f"cross_{m}.json")
        retry = read(DATA / f"extended_{m}.json")
        if retry["source"] != first["digest"] or len(retry["values"])!=164:
            raise ValueError("复核记录与原始批次不符")
        base = read(DATA / f"maven_{m}_base.json")["verdicts"]
        bundled = read(DATA / f"maven_{m}_plus.json")["verdicts"]
        for i, v in enumerate(retry["values"]):
            rows.append([m,i,base[str(i)],bundled[str(i)],first["values"][i],v,extended[i]])
        stats[m] = dict(base=list(base.values()).count("pass"), bundled=list(bundled.values()).count("pass"),
                        extended=retry["values"].count("pass"), valid_n=164-len(invalid),
                        valid_pass=sum(i not in invalid and v=="pass" for i,v in enumerate(retry["values"])),
                        remaining_timeout=[i for i,v in enumerate(retry["values"]) if v=="timeout"])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["model","HumanEval_id","legacy_base","bundled_plus","official_inputs_6s",
                     "official_inputs_extended","reference_extended"])
    writer.writerows(rows)
    publish(DATA/"maven_audit.csv",buf.getvalue().encode("utf-8-sig"))
    return dict(reference_failures=invalid, by_model=stats)


def local():
    out = {}
    for model in ("coder","qwen3"):
        for label, arms in (("routing",["fewshot","routing"]),("transfer",["without_plan","with_plan"])):
            data = read(DATA/model/(label+".json"))
            if {int(i) for i in data} != set(SAMPLE):
                raise ValueError("任务集错配")
            for arm in arms:
                v = read(DATA/f"{label}_{model}_{arm}.json")["verdicts"]
                calls = [item[arm] for item in data.values()]
                steps = calls.copy()
                if arm == "routing":
                    steps.extend(x[k] for x in data.values() for k in ["idea","route"] if x[k])
                out[model+"_"+arm] = dict(passed=list(v.values()).count("pass"),
                    generated_tokens=sum(c["output_tokens"] for c in steps),
                    input_tokens=sum(c["input_tokens"] for c in steps),
                    code_at_cap=sum(c["output_tokens"]==300 for c in calls),
                    syntax_errors=sum(s.startswith("SyntaxError") for s in v.values()),
                    route=Counter(d["label"] for d in data.values()) if arm=="routing" else None)
    return out


if __name__=="__main__":
    summary = dict(solid=solid(), maven=maven(), local=local())
    save(DATA/"audit.json",summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
