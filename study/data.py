"""从固定 Git 树读取数据。不得将测试或参考答案传给方法。"""
import hashlib
import json
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "runs" / "human_study"
ROUTE = "ca8c622f26f0f6359257b9bfc014b2a2555ef5fc"
SOLID = "aa1e9898017a44aaef5b45b0b2937d404d6f19ae"
SAMPLE = sorted(random.Random(2026).sample(range(164), 16))


def blob(repo, commit, file):
    return subprocess.check_output(["git", "-C", str(ROOT / "sources" / repo), "show", commit + ":" + file])


def human():
    raw = blob("RoutingGen", ROUTE, "datasets/humaneval/human-eval-v2-20210705.jsonl")
    if hashlib.sha256(raw).hexdigest() != "1d49078ba3e2b196b9344535bef34a43021f038fad9561d6ee7c53450609a6a2":
        raise ValueError("HumanEval 摘要异常")
    rows = [json.loads(s) for s in raw.splitlines()]
    if [r["task_id"] for r in rows] != [f"HumanEval/{i}" for i in range(164)]:
        raise ValueError("题序或题号异常")
    return rows


def public_tasks():
    return {i: r["prompt"] for i, r in enumerate(human()) if i in SAMPLE}
