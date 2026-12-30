"""有条件的审阅和改写。核对方法组与对照组最初代码逐字相同。"""
from .batch_run import BatchPlan
from .live_human import HumanEvalBatch
from .models import LocalQwen
from . import pair_review, feedback_review

REVIEWS = {a.PAPER: a for a in [pair_review, feedback_review]}


class Review:
    def __init__(self, adapter, models):
        self.a, self.models = adapter, models
        self.processes = {n: LocalQwen(n,v) for n,v in models.items()}

    def prepare(self, stages, tasks):
        if self.a.PAPER == "feedback":
            return {t.key: self.a.examples(t.public["problem"]) for t in tasks}
        return {"rounds": 1}

    def generate(self, stages, tasks, name, context):
        jobs = []
        for start in range(0, len(tasks), 4):
            group = [t.public["problem"] for t in tasks[start:start+4]]
            if any(set(t) != {"task_id","prompt","entry_point"} for t in group):
                raise ValueError("额外题面字段")
            jobs.extend(dict(paper=self.a.PAPER, commit=self.a.COMMIT, task=t, group=group, arm=arm)
                        for t in group for arm in self.a.ARMS)
        outputs = stages.collect("repro.review_worker", self.processes[name].python,
                                 name, self.models[name], jobs)
        pairs, rows = {}, []
        for j, out in zip(jobs, outputs, strict=True):
            tid, calls, arm = j["task"]["task_id"], out["calls"], j["arm"]
            if (tid != out["task"] or arm != out["arm"] or not calls or
                    pairs.setdefault(tid, calls[0]) != calls[0] or out["response"] != next(
                        c["response"] for c in reversed(calls) if c["step"] in ("generate", "fix"))):
                raise ValueError("题号、初稿或最终候选不符")
            rows.append(dict(model=name, task=tid, arm=arm, repeat=0, code=self.a.extract(out["response"]),
                             prediction=out["tag"], steps=len(calls), revised=calls[-1]["step"]=="fix",
                             input_tokens=sum(c["input_tokens"] for c in calls),
                             output_tokens=sum(c["output_tokens"] for c in calls),
                             capped=[c["output_tokens"] >= c["limit"] for c in calls]))
        return rows


def build_review(spec, paper, models):
    from .plugins import validate_pilot
    validate_pilot({}, models)
    a = REVIEWS[paper["id"]]
    if (paper["commit"] != a.COMMIT or spec["arms"] != a.ARMS or spec["roles"] != ["generator"]
            or spec["repeats"] != 1 or spec["retries"] or spec["evaluator"] != "he-prompt-3s-v1"
            or spec["calibration"].get("mode") != "exploratory" or set(spec["options"]) != {"tasks"}):
        raise ValueError("审阅条件或配置不符")
    ids = spec["options"]["tasks"]
    if (not isinstance(ids,list) or not ids or any(type(i)!=int or not 0<=i<164 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("题号不符")
    a.validate_sources()
    files = ("review.py", "review_worker.py", "prompt_text.py", "../study/batch.py",
             a.__name__.split(".")[-1] + ".py", "../study/evaluate.py")
    return BatchPlan(spec, paper, models, HumanEvalBatch(ids), Review(a, models), a.EVIDENCE, files)
