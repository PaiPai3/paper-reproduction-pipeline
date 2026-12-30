"""RoutingGen HumanEval 的方法适配。任务公开字段与推理角色分开。"""
from .models import LocalQwen
from .rg_source import SOURCES, reviewed
from study.data import ROUTE

FILES = ("rg_source.py", "rg_worker.py", "gpu_stage.py", "rg_live.py", "stages.py")
LABELS = {"Easy", "Medium", "Hard", "Unknown"}


def validate(spec, paper, models):
    opt = spec["options"]
    if (paper["commit"] != ROUTE or spec["arms"] != ["fewshot", "routing"]
            or spec["roles"] != ["router", "generator"] or spec["retries"] != 0
            or spec["calibration"].get("mode") != "exploratory"
            or spec["evaluator"] != "he-prompt-3s-v1"):
        raise ValueError("本机作者函数试验仅支持已登记的探索配置")
    if set(opt) != {"tasks", "router", "forced_labels"} or not 1 <= spec["repeats"] <= 20:
        raise ValueError("配置项或采样数不符")
    ids = opt["tasks"]
    if (not isinstance(ids, list) or not ids or any(type(i) != int or not 0 <= i < 164 for i in ids)
            or len(ids) != len(set(ids))):
        raise ValueError("题号错误或重复")
    forced = opt["forced_labels"]
    if forced is not None and (not isinstance(forced, dict) or set(forced) != set(map(str, ids))
                               or not set(forced.values()) <= LABELS):
        raise ValueError("分支对照必须逐题声明合法标签")
    if opt["router"] not in models or set(models) != {"coder", "qwen3"}:
        raise ValueError("本机模型角色绑定错误")
    configs = {arm: reviewed(arm)[2] for arm in SOURCES}
    if configs["fewshot"]["messages"] != configs["routing"]["fewshot_messages"]:
        raise ValueError("两条直接生成路径的提示不一致")
    for arm in spec["arms"]:
        cfg = configs[arm]
        if (cfg["seed"], cfg["model"]["max_length"], cfg["model"]["temperature"],
                cfg["model"]["top_p"], cfg["n_samples"]) != (24, 300, 0.8, 0.95, 20):
            raise ValueError("原始采样配置异常")
    return configs


class RoutingMethod:
    def __init__(self, spec, models):
        self.opt, self.models = spec["options"], models
        self.samples = spec["repeats"]
        self.processes = {k: LocalQwen(k, v) for k, v in models.items()}

    def submit(self, stages, name, jobs):
        return stages.collect("repro.rg_worker", self.processes[name].python, name, self.models[name], jobs)

    def prepare(self, stages, tasks):
        labels = self.opt["forced_labels"]
        if labels is not None:
            return {t.key: dict(label=labels[str(t.public["index"])], source="injected") for t in tasks}
        jobs = [dict(arm="router", task=t.public["problem"], seed=24) for t in tasks]
        rows = self.submit(stages, self.opt["router"], jobs)
        if any(r["label"] not in LABELS or r["task"] != t.key or len(r["calls"]) != 1
               for r, t in zip(rows, tasks, strict=True)):
            raise ValueError("分类输出与题目不一致")
        return {r["task"]: dict(label=r["label"], source="classifier", tag=r["tag"],
                                reason=r["reason"]) for r in rows}

    def generate(self, stages, tasks, name, routes):
        jobs = []
        for t in tasks:
            for arm in ("fewshot", "routing"):
                problem = t.public["problem"].copy()
                if arm == "routing":
                    problem.update(routing_label=routes[t.key]["label"])
                jobs.append(dict(arm=arm, task=problem, samples=self.samples, seed=24+t.public["index"]))
        output = self.submit(stages, name, jobs)
        predictions = []
        for job, result in zip(jobs, output, strict=True):
            tid, arm = job["task"]["task_id"], job["arm"]
            long = arm == "routing" and job["task"]["routing_label"] != "Easy"
            if (result["task"] != tid or result["approach"] != ("icot" if long else "fewshot")
                    or len(result["calls"]) != (1+self.samples if long else 1)
                    or len(result["solutions"]) != self.samples
                    or len(result.get("ideas", [])) != (self.samples if long else 0)):
                raise ValueError(f"分支或样本不完整 {tid} {arm}")
            for r, code in enumerate(result["solutions"]):
                predictions.append(dict(model=name, task=tid, arm=arm, repeat=r, code=code,
                                        prediction=result["tag"], approach=result["approach"]))
        return predictions


def build_live(spec, paper, models):
    from .batch_run import BatchPlan
    from .live_human import HumanEvalBatch
    from .plugins import validate_pilot
    validate_pilot({}, models)
    validate(spec, paper, models)
    controlled = spec["options"]["forced_labels"] is not None
    evidence = "注入标签 · 分支接线对照" if controlled else "作者函数 · 固定路由器 · 本地换生成器"
    return BatchPlan(spec, paper, models, HumanEvalBatch(spec["options"]["tasks"]),
                     RoutingMethod(spec, models), evidence, FILES)
