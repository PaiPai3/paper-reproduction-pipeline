"""SolidCoder 局部实验。只提取已审查的提示构造与解析逻辑。"""
import ast
import hashlib
import re
from functools import lru_cache
from types import SimpleNamespace

from study.data import SOLID, blob

PAPER = "solidcoder"
COMMIT = SOLID
ARMS = ["direct", "shift_left"]
EVIDENCE = "SolidCoder 作者 Direct 与边界规划后生成 · 局部流程 · 本地模型"
FILES = {
    "promptings/Direct": "ac9357a9fc8c3386dae532986a04dd6997a1e0923c1f611d529c7e270f3818b9",
    "promptings/SolidCoder": "33cebdc2edd37ffc638b00c5539757831d684aaae0cd0fb5c965f613ac45b4f1",
    "promptings/CodeSIM": "39432881f26c97cd30989fd65414ca961a5c5ddd5d6c4ffc98514ad47257b49a",
    "datasets/HumanEvalDataset": "4384f9f308ce4fe3066a3003aa204433805a99afb2a4050fa6c461866864ac53",
    "utils/parse": "7722686909b4bc1affa385611f0ae5ad865cdcccdb4e6c2b50541a443b89678e",
}


def source(name):
    path = "src/" + name + ".py"
    raw = blob("SolidCoder", COMMIT, path)
    if hashlib.sha256(raw).hexdigest() != FILES[name]:
        raise ValueError("SolidCoder 审核版本不符 " + path)
    return ast.parse(raw, path)


def fragment(nodes, filename):
    return compile(ast.Module(body=nodes, type_ignores=[]), filename, "exec")


@lru_cache(None)
def components():
    # 摘要校验后仅选择题面、Direct、代码块解析这三个纯函数和末轮提示常量。
    allowed = (dict, str, list, tuple, type, Exception)
    env = {"re": re, "__builtins__": {t.__name__: t for t in allowed}}
    for name, fn in (("datasets/HumanEvalDataset", "get_prompt"),
                     ("promptings/Direct", "run_single_pass"), ("utils/parse", "parse_response")):
        node, = [n for n in ast.walk(source(name)) if isinstance(n, ast.FunctionDef) and n.name == fn]
        node.decorator_list = []
        exec(fragment([node], name), env)
    env["prompt_for_code_generation"], = [
        ast.literal_eval(n.value) for n in source("promptings/CodeSIM").body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "prompt_for_code_generation"]
    # 仅取第 185 行分支的真分支和第 209 行消息，再取 228、233、297 行构造末轮消息。
    tree = source("promptings/SolidCoder")
    statements = {n.lineno: n for n in ast.walk(tree) if isinstance(n, ast.stmt)}
    planning = fragment(statements[185].body + [statements[209]], "SolidCoder.shift_left")
    coding = fragment([statements[i] for i in (228, 233, 297)], "SolidCoder.generate")
    return env, planning, coding


def validate_sources():
    components()


def limits(arm):
    if arm not in ARMS:
        raise ValueError("SolidCoder 条件未登记")
    return [256] if arm == "direct" else [160, 256]


def messages(task, arm, previous):
    if len(previous) >= len(limits(arm)):
        raise ValueError("请求轮次超界")
    env, planning, coding = components()
    # 原函数里的 gpt_chat 在此返回消息，实际生成交由共享 GPU 进程。
    agent = SimpleNamespace(language="Python3", data=SimpleNamespace(get_prompt=env["get_prompt"]),
                            gpt_chat=lambda processed_input: processed_input)
    public = {"prompt": task["prompt"]}
    if arm == "direct":
        return env["run_single_pass"](agent, public)
    state = dict(self=agent, problem=agent.data.get_prompt(public), std_input_prompt="")
    if not previous:
        exec(planning, env, state)
        return state["input_for_planning"]
    state["response"] = previous[0]
    exec(coding, env, state)
    return state["input_for_final_code_generation"]


def extract(text, task):
    env, _, _ = components()
    return env["parse_response"](text)
