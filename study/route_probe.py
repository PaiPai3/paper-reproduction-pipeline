"""离线重跑分类对照。原始路由、代码与评分保持不动。"""
import json
import sys

from .data import DATA, SAMPLE

REASON = "because it requires recursive logic and careful base case handling."


def requests(which, label):
    items = {}
    original = json.loads((DATA / which / "routing.json").read_bytes())
    for path in (DATA / which / "route").glob("*.json"):
        batch = json.loads(path.read_bytes())
        config = batch["config"]
        if (config["model"], config["limit"], config["greedy"]) != (which, 100, True):
            raise ValueError("原始配置不符")
        keys = config["keys"]
        if len(keys) != len(config["messages"]) or len(keys) != len(batch["traces"]):
            raise ValueError("分类批次不完整")
        for i, messages, trace in zip(keys, config["messages"], batch["traces"]):
            if i in items or trace != original[str(i)]["route"]:
                raise ValueError("原始分类记录不一致")
            content = messages[-1]["content"]
            example = "Medium: " + REASON
            if content.count(example) != 1:
                raise ValueError("示例定位失败")
            messages[-1]["content"] = content.replace(example, label + ": " + REASON)
            items[i] = messages
    if sorted(items) != SAMPLE:
        raise ValueError("任务不一致")
    return items


def main(which):
    from .batch import Batch, save_candidates

    engine = Batch(which)
    for label in ("Medium", "Easy"):
        name = "probe_" + label.lower()
        traces = engine.stage(name, requests(which, label), 100)
        save_candidates(which, name, traces)


if __name__ == "__main__":
    main(sys.argv[1])
