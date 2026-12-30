"""公开示例一次反馈。评测测试和参考实现均不进入模型进程。"""
import ast
import doctest
import hashlib
import re
from functools import lru_cache
from types import SimpleNamespace
from study.data import blob
from study.evaluate import execute

PAPER = "feedback"
COMMIT = "bb7da36f222cfcab0fa2009139a7378d551ba740"
ARMS = ["direct", "public_feedback"]
EVIDENCE = "Feedback Over Form · 题面示例执行反馈 · 一次按需修正"


@lru_cache(None)
def validate_sources():
    env = {"__builtins__": {"str": str}, "re": re, "ExecutionResult": SimpleNamespace}
    for filename, expected in [
        ("prompts.py","563927a454c4b1085ca9d71b2e3e11fb1e114d55b398cb17aef7f5760e11c653"),
        ("code_pipeline.py","837eb7139bf75edaa9808b1a691697ffb323c6dd499a6e8fe37860a013537d50")]:
        data = blob("feedback-over-form", COMMIT, "src/feedback_over_form/"+filename)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(filename)
        nodes = [n for n in ast.parse(data).body if (
            isinstance(n, ast.Assign) and n.targets[0].id in ("GENERATOR_PROMPTS","REFINER_PROMPTS")) or (
            isinstance(n, ast.FunctionDef) and n.name in ("_extract_code","_build_feedback_prompt"))]
        for n in nodes:
            if isinstance(n, ast.FunctionDef):
                for arg in n.args.args:
                    arg.annotation = None
        exec(compile(ast.Module(body=nodes,type_ignores=[]), filename, "exec"), env)
    return env


def start(task):
    return [{"role":"system","content":validate_sources()["GENERATOR_PROMPTS"][0]},
            {"role":"user","content":task["prompt"]}]


def extract(text):
    return "\n" + validate_sources()["_extract_code"](text)


def examples(task):
    checks = []
    for ex in doctest.DocTestParser().get_examples(task["prompt"]):
        call = ast.parse(ex.source.strip(), mode="eval").body
        if not isinstance(call, ast.Call) or getattr(call.func, "id", None) != task["entry_point"] or call.keywords:
            raise ValueError("无法核验公开示例")
        args = ", ".join(repr(ast.literal_eval(a)) for a in call.args)
        expected = ast.literal_eval(ex.want.strip().splitlines()[0])
        checks.append(f"assert {task['entry_point']}({args}) == {expected!r}")
    if not checks:
        raise ValueError("没有公开示例")
    return checks


def revise(tasks, answers, ask):
    texts = [extract(a) for a in answers]
    tests = [examples(t) for t in tasks]
    programs = ["exec("+repr(t["prompt"]+s+"\n"+"\n".join(xs))+", {})" for t,s,xs in zip(tasks,texts,tests)]
    outcomes = execute(programs, 3)
    pending, prompts = [], []
    env = validate_sources()
    for i, outcome in enumerate(outcomes):
        if outcome == "pass":
            continue
        failure = SimpleNamespace(stderr=outcome, failed_tests=[])
        message = env["_build_feedback_prompt"](tasks[i]["prompt"], texts[i], failure)
        prompts.append([{"role":"system","content":env["REFINER_PROMPTS"][0]},
                        {"role":"user","content":message}])
        pending.append(i)
    result = list(answers)
    for i, text in zip(pending, ask(pending, prompts, 256, "fix")):
        result[i] = text
    return result, outcomes
