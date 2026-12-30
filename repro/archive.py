"""配对历史成绩。只承认锁定版本的本地归档，不发起任何推理。"""
import csv
from .contracts import Task
from .store import DY, check, read

SOURCE = DY / "core/overnight"
CSV_SHA = "c9f68c901553ae321b369825b84cd060a9409b05ad77b064f3ee74a213a509b1"
PLAN_SHA = "0ce7cbda0fb2b078c267e168efb0964e1c1f93449640678dcbca0ace3fa85a9d"


class Archive:
    metric = "local_test_pass"

    def __init__(self, dataset):
        schedule = SOURCE / "data/plan.json"
        scores = SOURCE / "逐题成绩.csv"
        check(schedule, PLAN_SHA)
        check(scores, CSV_SHA)
        self.labels = CSV_SHA
        pool = {r["id"]: r for r in read(schedule)["queue"] if r["ds"] == dataset}
        self.rows = {}
        with scores.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["dataset"] != dataset:
                    continue
                item = pool[row["id"]]
                idx = row["model"], row["id"]
                if idx in self.rows or any(row[k] != item[k] for k in ("target", "original")):
                    raise ValueError(f"归档重复或任务不匹配 {idx}")
                self.rows[idx] = row
        ids = {k for _, k in self.rows}
        self.excluded = sorted(pool.keys() - ids)
        self.items = [Task(k, dict(source=CSV_SHA, original=pool[k]["original"])) for k in sorted(ids)]

    def tasks(self):
        return self.items

    def score(self, task, prediction):
        status = prediction["archived"]
        if status == "missing":
            return dict(score=None, status=status)
        if status not in ("failed", "format", "pass", "timeout"):
            raise ValueError(f"未知归档判定 {status}")
        return dict(score=int(status == "pass"), status=status)


class ArchivedModel:
    def __init__(self, name, rows):
        self.name, self.rows = name, rows

    def request(self, *, task, arm):
        record = self.rows.get((self.name, task))
        return {"archived": "missing" if record is None else record[arm]}

    def close(self):
        pass


class HistoricalMethod:
    def predict(self, task, arm, models):
        return models["generator"].request(task=task.key, arm=arm)
