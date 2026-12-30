"""仅允许人工核验过的本地适配器，实验 JSON 不提供任意导入路径。"""
from importlib import import_module

MODULES = {
    "thinkless": "think_prompt",
    "storycoder": "story_prompt",
    "solidcoder": "solid_prompt",
    "mavencoder": "maven_prompt",
}


def module_for(paper):
    adapter = import_module("." + MODULES[paper], __package__)
    if adapter.PAPER != paper:
        raise ValueError("适配器与论文不符")
    return adapter
