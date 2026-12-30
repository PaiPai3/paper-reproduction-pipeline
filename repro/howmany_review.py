"""How Many Tries，作者的提示和提取器，反馈严格限定为公开示例。"""
import ast
import hashlib
import re
from functools import lru_cache

from study.data import blob
from study.evaluate import execute
from .feedback_review import examples

PAPER = "howmany"
COMMIT = "d290a6b78389cec4f45ef3d557d41d44a3494dd9"
ARMS = ["direct", "repair4"]
EVIDENCE = "How Many Tries · 公开示例反馈替代评分测试 · 最多四次修正"
REPAIRS = 4


@lru_cache(None)
def validate_sources():
    path = "experiments/self_repair.py"
    data = blob("iterative-code-repair", COMMIT, path)
    if hashlib.sha256(data).hexdigest() != "a7dd7819d697c0c860a91a6c198c4a8e1a41522f67e18164edcf41fe53656811":
        raise ValueError(path)
    names = {"build_initial_prompt", "build_repair_prompt", "extract_code"}
    nodes = [n for n in ast.parse(data).body if isinstance(n, ast.FunctionDef) and n.name in names]
    env = dict(re=re, __builtins__=dict(len=len, max=max, dict=dict, str=str, list=list))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), env)
    return env


def start(task):
    messages = validate_sources()["build_initial_prompt"](task)
    messages[-1]["content"] += "\n/no_think"
    return messages


def extract(text, task):
    return "\n" + validate_sources()["extract_code"](text, task["entry_point"], task["prompt"])


def revise(tasks, answers, ask, executor=None):
    current = list(answers)
    history = [start(t) for t in tasks]
    feedback = [[] for t in tasks]
    pending = list(range(len(tasks)))
    for step in range(REPAIRS + 1):
        programs = []
        for i in pending:
            task = tasks[i]
            source = task["prompt"] + extract(current[i], task) + "\n" + "\n".join(examples(task))
            programs.append("exec(" + repr(source) + ", {})")
        failed = []
        for i, outcome in zip(pending, (executor or execute)(programs, 3)):
            feedback[i].append(outcome)
            if outcome != "pass":
                failed.append(i)
                history[i] = history[i] + [
                    dict(role="assistant", content=current[i]),
                    dict(role="user", content=validate_sources()["build_repair_prompt"](outcome))]
        if step == REPAIRS or not failed:
            break
        pending = failed
        replies = ask(pending, [history[i] for i in pending], 256, "fix")
        for i, reply in zip(pending, replies):
            current[i] = reply
    return current, feedback
