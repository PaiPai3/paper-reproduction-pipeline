"""文件登记册和受信适配器注册。"""
import re
from dataclasses import dataclass
from typing import Callable

from .contracts import BenchmarkAdapter, MethodAdapter
from .store import ROOT, read


def screen(paper):
    if not re.fullmatch(r"[a-z0-9_-]+", paper["id"]) or not paper["title"].strip():
        raise ValueError("论文编号或标题无效")
    if paper.get("exclusion"):
        return "excluded", paper["exclusion"]
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/?", paper.get("repository") or ""):
        return "excluded", "没有有效的 GitHub 仓库地址"
    if not re.fullmatch(r"[a-f0-9]{40}", paper.get("commit") or ""):
        return "pending", "待锁定代码版本"
    return "candidate", "具备登记字段，实际可复现性待实验确认"


def catalog():
    result = {}
    for path in sorted((ROOT / "papers").glob("*.json")):
        paper = read(path)
        status, reason = screen(paper)
        if path.stem != paper["id"]:
            raise ValueError(f"文件名与论文编号不符 {path}")
        result[path.stem] = dict(paper=paper, status=status, reason=reason)
    return result


@dataclass
class Plan:
    spec: dict
    paper: dict
    models: dict
    bench: BenchmarkAdapter
    method: MethodAdapter
    connect: Callable
    evidence: str
    adapter_files: tuple[str, ...]


def build(name):
    from .plugins import FACTORIES

    if not re.fullmatch(r"[a-z0-9_-]+", name):
        raise ValueError("实验编号无效")
    spec = read(ROOT / "experiments" / (name + ".json"))
    entry = catalog()[spec["paper"]]
    if entry["status"] != "candidate":
        raise ValueError(entry["reason"])
    if spec["id"] != name:
        raise ValueError("实验 ID 与文件名不符")
    factory = FACTORIES.get((spec["paper"], spec["method"], spec["benchmark"]))
    if factory is None:
        raise ValueError("未注册的论文、方法与基准组合")
    if len(spec["arms"]) != 2 or len(set(spec["arms"])) != 2 or not spec["roles"]:
        raise ValueError("实验需要两个不同条件和明确的模型角色")
    for field, minimum in (("repeats", 1), ("retries", 0)):
        if type(spec[field]) is not int or spec[field] < minimum:
            raise ValueError(f"无效参数 {field}")
    cal = spec["calibration"]
    if cal.get("mode") == "exploratory":
        if set(cal) != {"mode", "reason"} or not cal["reason"].strip():
            raise ValueError("探索性实验必须注明缺少原模型校准的原因")
    elif (len(cal["expected_pct"]) != 2 or not all(0 <= x <= 100 for x in cal["expected_pct"])
            or not 0 <= cal["tolerance_pp"] <= 100 or type(cal["n"]) is not int or cal["n"] < 1):
        raise ValueError("无效校准配置")
    if len(spec["models"]) != 2 or len(set(spec["models"])) != 2:
        raise ValueError("请选择两个不同模型")
    info = read(ROOT / "models.json")
    models = {m: info[m] for m in spec["models"]}
    return factory(spec, entry["paper"], models)
