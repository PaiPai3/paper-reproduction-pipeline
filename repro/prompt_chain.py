"""公开题面到多轮消息的公共适配器。论文差异由审核后的提示、预算及提取器声明。"""
from .batch_run import BatchPlan
from .live_human import HumanEvalBatch
from .models import LocalQwen
from .prompt_catalog import MODULES, module_for


class PromptChain:
    def __init__(self, adapter, models):
        self.adapter, self.models = adapter, models
        self.clients = {name: LocalQwen(name, info) for name, info in models.items()}

    def prepare(self, stages, tasks):
        return {"budgets": {arm: self.adapter.limits(arm) for arm in self.adapter.ARMS}}

    def generate(self, stages, tasks, name, context):
        a = self.adapter
        jobs = []
        for arm in a.ARMS:
            for start in range(0, len(tasks), 4):
                group = tasks[start:start+4]
                for task in group:
                    public = task.public["problem"]
                    if set(public) != {"task_id", "prompt", "entry_point"}:
                        raise ValueError("发现非公开字段")
                    jobs.append(dict(task=public, paper=a.PAPER, commit=a.COMMIT, arm=arm,
                                     batch=[t.key for t in group], limits=context["budgets"][arm]))
        outputs = stages.collect("repro.prompt_worker", self.clients[name].python, name, self.models[name], jobs)
        predictions = []
        for j, row in zip(jobs, outputs, strict=True):
            calls, tid, arm = row["calls"], j["task"]["task_id"], j["arm"]
            if (row["task"] != tid or row["arm"] != arm or [c["limit"] for c in calls] != j["limits"]):
                raise ValueError("任务、条件或轮次错配")
            code = a.extract(calls[-1]["response"], j["task"])
            predictions.append(dict(model=name, task=tid, arm=arm, repeat=0, code=code,
                                    prediction=row["tag"], steps=len(calls),
                                    input_tokens=sum(c["input_tokens"] for c in calls),
                                    output_tokens=sum(c["output_tokens"] for c in calls),
                                    capped=[c["output_tokens"] >= c["limit"] for c in calls]))
        return predictions


def build_prompt(spec, paper, models):
    from .plugins import validate_pilot
    validate_pilot({}, models)
    a = module_for(paper["id"])
    if (paper["commit"] != a.COMMIT or spec["arms"] != a.ARMS or spec["roles"] != ["generator"]
            or spec["repeats"] != 1 or spec["retries"] or spec["evaluator"] != "he-prompt-3s-v1"
            or spec["calibration"].get("mode") != "exploratory" or set(spec["options"]) != {"tasks"}):
        raise ValueError("未获支持的提示实验配置")
    ids = spec["options"]["tasks"]
    if (not isinstance(ids, list) or not ids or any(type(i) != int or not 0 <= i < 164 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("HumanEval 题号无效")
    a.validate_sources()
    files = ("prompt_chain.py", "prompt_worker.py", "prompt_text.py", "../study/batch.py",
             MODULES[paper["id"]] + ".py")
    return BatchPlan(spec, paper, models, HumanEvalBatch(ids), PromptChain(a, models), a.EVIDENCE, files)
