"""复用作者 Direct/CoT 前缀和指令格式，不使用任何历史输出。"""
import ast
import hashlib
import re
from functools import lru_cache
from types import SimpleNamespace
from study.data import blob

PAPER = "thinkless"
COMMIT = "06ccb46811fce414182e8865804bd6777a061573"
ARMS = ["direct", "cot"]
EVIDENCE = "Think Less 作者 Direct 和 CoT 提示 · 本地重新生成"
DIGESTS = {
    "experiments/__init__.py": "baaaf0b7bd106bc41b17371a8774166fed5203c37616e32eeab2eb54b4afdc50",
    "experiments/generation.py": "68a6033a45c0405bf804c1f80a25fd944526a29901755c82b26304e8fb50d708",
    "metrics/evaluator.py": "f5e205459527fb93991581ec312081101c460e1d58d3a9882a15a09eec5d3862"
}


@lru_cache(None)
def validate_sources():
    env = dict(re=re, __builtins__=dict(len=len, enumerate=enumerate, reversed=reversed))
    for path, expected in DIGESTS.items():
        source = blob("cot-llm-probing", COMMIT, path)
        if hashlib.sha256(source).hexdigest() != expected:
            raise ValueError(path)
        selected = [n for n in ast.parse(source).body if (
            isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "PROMPT_STYLES") or (
            isinstance(n, ast.FunctionDef) and n.name in ("format_prompt_gen", "extract_code", "_fix_indentation"))]
        exec(compile(ast.Module(body=selected, type_ignores=[]), path, "exec"), env)
    return env


def limits(arm):
    return [512]


def messages(task, arm, previous):
    env = validate_sources()
    prompt = env["PROMPT_STYLES"][arm](task["prompt"])
    bridge = SimpleNamespace(apply_chat_template=lambda msgs, **opts: msgs)
    return env["format_prompt_gen"](prompt, bridge, {"instruct": True})


def extract(text, task):
    env = validate_sources()
    return env["_fix_indentation"](env["extract_code"](text), task["prompt"])
