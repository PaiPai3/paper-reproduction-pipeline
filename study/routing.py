"""使用作者发布的 HumanEval 路由模板、Fewshot、ICoT 两阶段模板。"""
import re
import sys
import yaml
from .batch import Batch, save_candidates
from .data import ROUTE, public_tasks, blob


def compose(config, kind, **kwargs):
    chat = [{"role": "system", "content": config[kind + "_system"]}]
    for ex in config[kind + "_examples"]:
        chat.extend({"role": role, "content": ex[role]} for role in ["user", "assistant"])
    chat.append({"role": "user", "content": config[kind + "_user"].format(**kwargs)})
    return chat


def main(which):
    engine = Batch(which)
    tasks = public_tasks()
    path = "HumanEval/Qwen2.5-Coder-3B-Instruct/generate/methods/RoutingGen/Qwen2.5-C3BI_RG.yaml"
    cfg = yaml.safe_load(blob("RoutingGen", ROUTE, path))
    template = yaml.safe_load(blob("RoutingGen", ROUTE, "routing/Qwen3-8b/humaneval/run_routing.yaml"))["prompts"]
    direct = engine.stage("fewshot", {i: compose(cfg["fewshot_messages"], "code", prompt=p)
                                       for i, p in tasks.items()}, 300)
    route = engine.stage("route", {i: [{"role": "system", "content": template["system"]},
                                      {"role": "user", "content": template["user"].format(prompt_text=p)}]
                                   for i, p in tasks.items()}, 100)
    labels = {}
    for i, row in route.items():
        match = re.match(r"(Easy|Medium|Hard)\s*[:：]", row["response"], re.I)
        labels[i] = match[1].capitalize() if match else "Unknown"
    ideas = engine.stage("icot", {i: compose(cfg["messages"], "xcot", prompt=p)
                                  for i, p in tasks.items() if labels[i] != "Easy"}, 300)
    guided = engine.stage("intention_code", {
        i: compose(cfg["messages"], "code", combined_xcot_prompt=tasks[i]+'\n"""\n'+v["response"]+'\n"""')
        for i, v in ideas.items()}, 300)
    save_candidates(which, "routing", {i: dict(fewshot=direct[i], routing=guided.get(i, direct[i]),
                     label=labels[i], route=route[i], idea=ideas.get(i)) for i in tasks})


if __name__ == "__main__":
    main(sys.argv[1])
