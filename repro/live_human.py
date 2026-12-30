"""完整保留 HumanEval 题面，以补全格式独立计分，模型看不到测试或答案。"""
from study.data import human
from study.evaluate import BOOT, IMAGE, execute

from .contracts import Task
from .store import cached, key

SECONDS = 3


def program(case, code):
    source = case["prompt"] + code + "\n" + case["test"] + "\ncheck(" + case["entry_point"] + ")"
    return "exec(" + repr(source) + ", {})"


class HumanEvalBatch:
    metric = "pass@1"
    excluded = []

    def __init__(self, ids):
        dataset = human()
        self.cases = {dataset[i]["task_id"]: dataset[i] for i in ids}
        self.items = [Task(case["task_id"], dict(index=i, problem={k: case[k] for k in (
            "task_id", "entry_point", "prompt")})) for i, case in zip(ids, self.cases.values(), strict=True)]
        self.version = key([BOOT, IMAGE, SECONDS])
        self.labels = key([self.version, self.cases])

    def tasks(self):
        return self.items

    def controls(self, root, tasks):
        programs = []
        for t in tasks:
            case = self.cases[t.key]
            programs.extend([program(case, case["canonical_solution"]), program(case, "\n    raise NotImplementedError")])
        expected = ["pass", "NotImplementedError"] * len(tasks)

        def check():
            result = execute(programs, SECONDS)
            if result != expected:
                raise ValueError(f"评分器正负对照未通过 {result}")
            return result

        values, tag, reused = cached(root / "controls", [self.version, programs], check)
        if values != expected:
            raise ValueError("评分对照缓存异常")
        return dict(tag=tag, n=len(programs), reused=reused, image=IMAGE, timeout=SECONDS)

    def score_many(self, root, predictions):
        folder = root / "scores"
        rows, count = [], 0
        # 逐份候选独立子进程。容器分批启动，同一份候选不会因评分变更重复生成。
        for start in range(0, len(predictions), 32):
            batch = predictions[start:start+32]
            programs = [program(self.cases[p["task"]], p["code"]) for p in batch]
            keys = [[self.version, code] for code in programs]
            missing = {}
            for identity, source in zip(keys, programs, strict=True):
                tag = key(identity)
                if not (folder / tag[:2] / (tag + ".json")).exists():
                    missing[tag] = source
            fresh = dict(zip(missing, execute(list(missing.values()), SECONDS), strict=True)) if missing else {}
            count += len(fresh)
            for pred, identity in zip(batch, keys, strict=True):
                status, grade, _ = cached(folder, identity, lambda: fresh[key(identity)])
                row = pred.copy()
                row["code_digest"] = key(row.pop("code"))
                rows.append(dict(row, status=status, score=int(status == "pass"), grade=grade))
        return rows, count
