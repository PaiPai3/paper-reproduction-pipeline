"""仅读取已审阅的 RoutingGen 函数。更新提交时须重新核对函数和 YAML。"""
import ast
import hashlib
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from study.data import ROUTE, blob

METHODS = "HumanEval/Qwen2.5-Coder-3B-Instruct/generate/methods/"
SOURCES = {
    "router": ("routing/Qwen3-8b/humaneval/run_routing",
               "fbe036f860589768eb05d62b45182406917881f9ea75ab76ed69fdfb5d4500f2",
               "357d9b3518149a748731fe946ab7ec7bab111c01920a7203622908c7f4041983",
               ("build_messages", "build_prompt_string", "classify_with_transformers")),
    "fewshot": (METHODS + "Fewshot/Qwen2.5-C3BI_Fewshot",
                "022e60a487aae588a45d6ced754215a1caae04bfceeeea8e5c3dbd88268d55f6",
                "972f60abfa6214965043aa042489ac0623917e3b04ddbb9728d1b393e3cee140",
                ("initialize_file", "generate_code", "process_tasks")),
    "routing": (METHODS + "RoutingGen/Qwen2.5-C3BI_RG",
                "c9ea92ce6d543fd0a5bbeb29b10ad78bc0923558dbf6c6e9cf5baaaa1859d765",
                "75eea1efc07963e001ead4f365d9c8fde7729cb6c643970864f78a1d49346791",
                ("initialize_file", "generate_xcot", "generate_code_fewshot", "generate_code", "process_tasks")),
}


def reviewed(arm):
    import yaml
    path, py_hash, yaml_hash, functions = SOURCES[arm]
    source = blob("RoutingGen", ROUTE, path + ".py")
    config = blob("RoutingGen", ROUTE, path + ".yaml")
    if hashlib.sha256(source).hexdigest() != py_hash or hashlib.sha256(config).hexdigest() != yaml_hash:
        raise ValueError("作者文件与审核版本不符 " + path)
    nodes = [node for node in ast.parse(source).body
             if isinstance(node, ast.FunctionDef) and node.name in functions]
    if tuple(n.name for n in nodes) != functions:
        raise ValueError("作者入口发生变化")
    return path, ast.Module(body=nodes, type_ignores=[]), yaml.safe_load(config)


def load_entry(arm, torch):
    path, tree, cfg = reviewed(arm)
    # 无模块级导入、设备重设、自动清理或 main。这里只加载上面固定版本的已审核代码。
    env = dict(os=os, re=re, json=json, logging=logging, torch=torch,
               Any=Any, Dict=Dict, List=List, Optional=Optional)
    exec(compile(tree, path + ".py", "exec"), env)
    return env[SOURCES[arm][-1][-1]], cfg
