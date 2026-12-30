"""只读适配器。每个模型返回完整题集及两组逐题分数，None 表示指标不适用。"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"文件版本不符 {path}")
    return data


def rows(path, digest):
    items = [json.loads(line) for line in verified(path, digest).splitlines() if line.strip()]
    index = {item["instance_id"]: item for item in items}
    if len(index) != len(items):
        raise ValueError(f"题目 ID 重复 {path}")
    return index


def doc2feat(spec):
    base = ROOT / "补丁选择研究"
    folder = base / "results/contract-03"
    hashes = spec["hashes"]
    names = json.loads(verified(folder / "cohort.json", hashes["cohort"]))["new"]
    checks = json.loads(verified(folder / "hashes.json", hashes["index"]))
    tasks = rows(ROOT / "计划校验实验/data/doc2feat-verified-b162f36.jsonl", hashes["tasks"])
    for model, codes in spec["models"].items():
        pair = []
        for arm, code in zip(spec["arms"], codes, strict=True):
            name = names[code]
            if not name.endswith(f"_{arm}_{model}"):
                raise ValueError(f"提交与配置不符 {name}")
            data = rows(base / "data/contract-03" / (name + ".jsonl"), checks[code])
            if data.keys() != tasks.keys() or any(type(r["resolved"]) is not bool for r in data.values()):
                raise ValueError(f"缺题或标签异常 {name}")
            pair.append({k: int(r["resolved"]) for k, r in data.items()})
        yield model, pair


def dycoder(spec):
    for model, prefix in spec["models"].items():
        path = ROOT / "DyCoder复现/results" / (prefix + "-retrieval.json")
        data = json.loads(verified(path, spec["hashes"][prefix]))
        pair = [{}, {}]
        for key, row in data["details"].items():
            gold = set(row["gold"])
            for scores, arm in zip(pair, spec["arms"], strict=True):
                record = row["methods"][arm]
                found = set(record["found"])
                value = len(found) / len(gold) if gold else None
                if record["n"] != 10 or not found <= gold or value != record["recall"]:
                    raise ValueError(f"候选数量或召回率异常 {key}")
                scores[key] = value
        yield model, pair


ADAPTERS = {"doc2feat": doc2feat, "dycoder": dycoder}
