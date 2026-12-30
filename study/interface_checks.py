"""组件级接口核验。只用合成分数和手工示例，不计为完成的模型实验。"""
import ast
import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Sequence
from repro.store import read, save
from .data import ROOT, blob


def functions(name, repo, path, sha, selected, env):
    commit = read(ROOT / "papers" / (name + ".json"))["commit"]
    raw = blob(repo, commit, path)
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError(path)
    nodes = [n for n in ast.parse(raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in selected]
    if len(nodes) != len(selected):
        raise ValueError("缺失目标函数")
    exec(compile(ast.Module(body=nodes,type_ignores=[]), path, "exec"), env)
    return env, dict(commit=commit, source=path, functions=selected, level="interface_only")


def intent():
    import torch
    env, result = functions("intentcoding", "IntentCoding", "src/intentcoding/decoding.py",
        "e739e0688860439b72472043070c5a1c4efe352473a1e42d668631d5a33a8464",
        ["TokenCandidate", "ensemble_candidates"],
        dict(torch=torch, Tensor=torch.Tensor, dataclass=dataclass, math=math,
             Sequence=Sequence, DEFAULT_ALPHAS=(0., .2, .4, .6, .8, 1.)))
    # [vocab=3] -> [vocab=3] 两个视图各有三个合成 logit。
    original, masked = torch.tensor([2., 1.9, 0.]), torch.tensor([2., 0., 0.])
    # [vocab=3] × 2 -> tuple[TokenCandidate, ...] 对六种强度的候选合并。
    candidates = env["ensemble_candidates"](original, masked)
    # [vocab=3] × 2 -> tuple[TokenCandidate, ...] 只使用未放大的分数。
    baseline = env["ensemble_candidates"](original, masked, (0.,))
    if [c.token_id for c in baseline] != [0] or {c.token_id for c in candidates} != {0, 1}:
        raise ValueError("候选集合不符")
    return dict(result, candidate_ids=[c.token_id for c in candidates], baseline=0)


def trace():
    env, result = functions("tracecoder", "TraceCoder", "code/tracecoder/official_prompts.py",
        "742ea90ad49957aed6ab2a15d276d1878400ac179b6555bd2100a0368c24b0de",
        ["_get_failed_history_str", "_build_instrumentation_prompt", "_build_analysis_planning_prompt",
         "_build_code_implementation_prompt"], dict(re=re, json=json))
    p = {"complete_prompt": "Return the input plus one."}
    code, feedback = "def plus_one(x): return x", "plus_one(1) returned 1"
    trial = "def plus_one(x):\n    print(x)\n    return x"
    plan = "Add one to x."
    prompts = [env["_build_instrumentation_prompt"](code, "", feedback),
               env["_build_analysis_planning_prompt"](p, trial, feedback, []),
               env["_build_code_implementation_prompt"](p, code, feedback, plan)]
    if (not all(feedback in s for s in prompts) or code not in prompts[0]
            or trial not in prompts[1] or plan not in prompts[2]):
        raise ValueError("调试阶段输入未传递")
    return dict(result, prompt_lengths=list(map(len, prompts)))


def ssd():
    """只检查作者数据生成的模板分流。训练与模型评测单独登记。"""
    env, result = functions("ssd", "ml-ssd", "data_generation/generate.py",
        "65d656b6c16394698748aa1cac9a3c84c7a960c2fdde084fd9f1e84636aa6a6e",
        ["format_prompt"], {"__builtins__": {}})
    templates = [blob("ml-ssd", result["commit"],
                      f"data_generation/templates/self_distillation_prompt_{kind}.j2").decode()
                 for kind in ("stdin", "function")]
    question, code = "Return the square.", "def square(x):"
    prompts = [env["format_prompt"](question, starter, kind, *templates)
               for kind, starter in (("stdin", None), ("function", code))]
    if (any(question not in p or "{{" in p for p in prompts)
            or code in prompts[0] or code not in prompts[1]):
        raise ValueError("SSD 模板路由错误")
    return dict(result, prompt_lengths=list(map(len, prompts)), training_run=False)


if __name__ == "__main__":
    records = dict(intentcoding=intent(), tracecoder=trace(), ssd=ssd())
    save(ROOT / "runs/components/checks.json", records)
    print(records)
