"""原版 PairCoder 的单轮审阅和按需修改。在同一权重下分开角色消息。"""
import ast
import hashlib
from functools import lru_cache
from types import SimpleNamespace
from study.data import blob
from .prompt_text import python_block

PAPER = "paircoder"
COMMIT = "ccd6e8e00dd510e4d84f2a072e1541cf4d55589f"
ARMS = ["direct", "pair_review"]
EVIDENCE = "原版 PairCoder · 同模型 Driver 与 Navigator 单轮审阅"


@lru_cache(None)
def validate_sources():
    src = blob("PairCoder", COMMIT, "demo.py")
    if hashlib.sha256(src).hexdigest() != "adc67f0031869bf675fb78fc491cea68e0939be4bde0489f70b0481240a56fa8":
        raise ValueError("PairCoder 原始提交不符")
    cls, = [n for n in ast.parse(src).body if isinstance(n, ast.ClassDef) and n.name == "PairDevFramework"]
    env = {"__builtins__": {"print": lambda *a: None}}
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef)
               and n.name in ("__init__", "review_code", "fix_errors")]
    exec(compile(ast.Module(body=methods, type_ignores=[]), "PairCoder/demo.py", "exec"), env)
    return env


def roles(task, code="", review=""):
    env = validate_sources()
    agent = SimpleNamespace()
    client = SimpleNamespace(make_request=lambda text: text, get_name=lambda: "local")
    env["__init__"](agent, client, client)
    agent.question, agent.code, agent.errors = task["prompt"], code, review
    return agent


def start(task):
    return [{"role": "system", "content": roles(task).default_driver_prompt},
            {"role": "user", "content": task["prompt"]}]


def revise(tasks, answers, ask):
    agents = [roles(t, a) for t, a in zip(tasks, answers)]
    reviews = []
    for agent in agents:
        # 捕获原函数传给 make_request 的内容，避免将其返回值上的清理步骤施加到输入上。
        captured = []
        agent.navigator.make_request = lambda msg: captured.append(msg) or ""
        validate_sources()["review_code"](agent)
        reviews.append([{"role":"system","content":agent.default_navigator_prompt},
                        {"role":"user","content":captured[0]}])
    feedback = ask(range(len(tasks)), reviews, 160, "review")
    pending, prompts = [], []
    for i, (agent, text) in enumerate(zip(agents, feedback)):
        agent.errors = text.replace('"', '').replace("\\n", "\n")
        if "NOERROR" in agent.errors:
            continue
        captured = []
        agent.driver.make_request = lambda msg: captured.append(msg) or ""
        validate_sources()["fix_errors"](agent)
        prompts.append([{"role":"system","content":agent.default_driver_prompt},
                        {"role":"user","content":captured[0]}])
        pending.append(i)
    result = list(answers)
    for i, text in zip(pending, ask(pending, prompts, 256, "fix")):
        result[i] = text
    return result, feedback


def extract(text):
    return python_block(text)
