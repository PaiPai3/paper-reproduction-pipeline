"""逐轮审计修复记录。两个条件共用初稿，失败才有下一次调用。"""
from . import howmany_review
from .batch_run import BatchPlan
from .live_human import HumanEvalBatch
from .review import Review


def verify_trace(a, task, arm, out):
    calls = out["calls"]
    direct = arm == "direct"
    feedback = out["feedback"]
    if (out["task"] != task["task_id"] or out["arm"] != arm or not out["shared_first"]
            or not 1 <= len(calls) <= 1 + a.REPAIRS or out["response"] != calls[-1]["response"]):
        raise ValueError("修复记录与任务不符")
    if direct:
        if feedback is not None or len(calls) != 1:
            raise ValueError("直接组含有修复")
    elif (not isinstance(feedback, list) or len(feedback) != len(calls) or "pass" in feedback[:-1]
          or (len(calls) <= a.REPAIRS and feedback[-1] != "pass")):
        raise ValueError("停止条件不符")
    messages = a.start(task)
    for i, call in enumerate(calls):
        if (call["messages"] != messages or call["limit"] != 256
                or call["step"] != ("fix" if i else "generate")):
            raise ValueError("修复消息或预算不符")
        if i + 1 < len(calls):
            messages.extend([dict(role="assistant", content=call["response"]),
                             dict(role="user", content=a.validate_sources()["build_repair_prompt"](feedback[i]))])


class Repair(Review):
    def prepare(self, stages, tasks):
        return {t.key: self.a.examples(t.public["problem"]) for t in tasks}

    def generate(self, stages, tasks, name, context):
        a = self.a
        jobs = []
        for start in range(0, len(tasks), 4):
            group = [t.public["problem"] for t in tasks[start:start+4]]
            if any(set(t) != {"task_id", "entry_point", "prompt"} for t in group):
                raise ValueError("非公开字段")
            jobs.extend(dict(paper=a.PAPER, commit=a.COMMIT, task=t, group=group, arm=arm)
                        for t in group for arm in a.ARMS)
        outputs = stages.collect("repro.repair_worker", self.processes[name].python, name, self.models[name], jobs)
        first, rows = {}, []
        for job, out in zip(jobs, outputs, strict=True):
            task, arm, calls = job["task"], job["arm"], out["calls"]
            verify_trace(a, task, arm, out)
            tid = task["task_id"]
            if first.setdefault(tid, calls[0]) != calls[0]:
                raise ValueError("初稿不一致")
            rows.append(dict(model=name, task=tid, arm=arm, repeat=0, code=a.extract(out["response"], task),
                             prediction=out["tag"], steps=len(calls), revised=len(calls) > 1,
                             input_tokens=sum(c["input_tokens"] for c in calls),
                             output_tokens=sum(c["output_tokens"] for c in calls),
                             capped=[c["output_tokens"] >= c["limit"] for c in calls]))
        return rows


def build_repair(spec, paper, models):
    from .plugins import validate_pilot
    validate_pilot({}, models)
    a = howmany_review
    if (paper["id"] != a.PAPER or paper["commit"] != a.COMMIT or spec["arms"] != a.ARMS
            or spec["roles"] != ["generator"] or spec["repeats"] != 1 or spec["retries"]
            or spec["evaluator"] != "he-prompt-3s-v1" or spec["calibration"].get("mode") != "exploratory"
            or set(spec["options"]) != {"tasks"}):
        raise ValueError("修复协议不符")
    ids = spec["options"]["tasks"]
    if (not isinstance(ids, list) or not ids or any(type(i) != int or not 0 <= i < 164 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("题号无效")
    a.validate_sources()
    files = ("repair.py", "repair_worker.py", "review.py", "review_worker.py", "feedback_review.py",
             "howmany_review.py", "../study/batch.py", "../study/evaluate.py")
    return BatchPlan(spec, paper, models, HumanEvalBatch(ids), Repair(a, models), a.EVIDENCE, files)
