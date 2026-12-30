"""HumanEval 适配器。消费批量生成与容器评分的逐题产物，避免在宿主执行代码。"""
from study.data import DATA, SOLID, ROUTE, SAMPLE
from study.evaluate import IMAGE, MAVEN, dataset
from .contracts import Task
from .registry import Plan
from .store import key, read

PROFILES = {
    "module": (SOLID, ["CodeSIM", "SolidCoder"], ["gpt-oss-120b", "grok-4.1-fast"], ["generator"]),
    "routing": (ROUTE, ["fewshot", "routing"], ["coder", "qwen3"], ["router", "generator"]),
    "transfer": (MAVEN, ["without_plan", "with_plan"], ["coder", "qwen3"], ["generator"]),
}


class Evidence:
    def __init__(self, records):
        self.records = records

    def request(self, *, task, arm):
        return self.records[arm, task]

    def close(self):
        pass


class ResultAdapter:
    def predict(self, task, arm, models):
        return models["generator"].request(task=task.key, arm=arm)


class HumanEval:
    metric = "pass@1"
    excluded = []

    def __init__(self, results, records, ids):
        self.results = results
        self.labels = key(results)
        self.items = []
        for i in ids:
            tid = f"HumanEval/{i}"
            sources = [entry["code_digest"] for model in records.values()
                       for (arm, name), entry in model.items() if name == tid]
            self.items.append(Task(tid, {"candidate_set": key(sources)}))

    def tasks(self):
        return self.items

    def score(self, task, prediction):
        if task.key != prediction["task"]:
            raise ValueError("候选和题目不符")
        value = self.results[prediction["slot"]]
        return {"score": int(value == "pass"), "status": value}


def build_human(spec, paper, models):
    method = spec["method"]
    commit, arms, names, roles = PROFILES[method]
    if (paper["commit"] != commit or spec["arms"] != arms or spec["models"] != names
            or spec["roles"] != roles or spec["repeats"] != 1):
        raise ValueError("模型、版本或方法与实际生成记录不符")
    archived = method == "module"
    ids = list(range(164)) if archived else SAMPLE
    records, results = {}, {}
    for model in names:
        records[model] = {}
        if not archived:
            local = read(DATA / model / (method + ".json"))
            if set(local) != set(map(str, ids)):
                raise ValueError("缺失生成记录")
        for arm in arms:
            if archived:
                path = f"results/HumanEval/{arm}/{model}/Python3-0-0.95-1/Run-1/Results.jsonl"
                original = dataset("SolidCoder", SOLID, path)
            score = read(DATA / f"{method}_{model}_{arm}.json")
            if score["image"] != IMAGE or set(score["verdicts"]) != set(map(str, ids)):
                raise ValueError("评分环境或题目不匹配")
            for i in ids:
                tid = f"HumanEval/{i}"
                slot = f"{model}/{arm}/{tid}"
                results[slot] = score["verdicts"][str(i)]
                if archived:
                    code = original[i]["source_codes"][0]
                    item = {}
                else:
                    raw = local[str(i)]
                    code = raw[arm]["response"]
                    calls = [raw[arm]]
                    if arm == "routing":
                        calls = [x for x in [raw["route"], raw["idea"], raw[arm]] if x]
                    item = dict(calls=calls)
                item.update(slot=slot, task=tid, code_digest=key(code))
                records[model][arm, tid] = item
    bench = HumanEval(results, records, ids)
    desc = "作者代码 · 独立容器重测" if archived else "本地批量推理 · 离线容器评分"
    return Plan(spec, paper, models, bench, ResultAdapter(), lambda m: Evidence(records[m]), desc,
                ("human.py", "../study/data.py", "../study/evaluate.py"))
