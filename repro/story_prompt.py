"""从已锁定的作者文件读取常量，不加载网络客户端。"""
import ast
import hashlib
from functools import lru_cache
from study.data import blob
from .prompt_text import python_block

PAPER = "storycoder"
COMMIT = "a5998e5563daf351a9c0dfec7bdead12f61e8078"
ARMS = ["direct", "story"]
EVIDENCE = "StoryCoder 作者叙事改写模板 · 同模型重述与求解"


@lru_cache(None)
def validate_sources():
    raw = blob("StoryCoder", COMMIT, "instruction_template.py")
    if hashlib.sha256(raw).hexdigest() != "60bad6001e426a15f379e7f7e6fd4fa27090d9f2063db2447785a800de70baa3":
        raise ValueError("改写指令版本不匹配")
    node, = [s for s in ast.parse(raw).body if isinstance(s, ast.Assign) and s.targets[0].id == "INSTRUCTION"]
    return ast.literal_eval(node.value)


def limits(arm):
    return {"direct": [256], "story": [384, 256]}[arm]


def messages(task, arm, previous):
    if arm == "story" and not previous:
        return [{"role": "user", "content": validate_sources() + task["prompt"]}]
    signature = next(s for s in task["prompt"].splitlines() if s.startswith("def "+task["entry_point"]+"("))
    statement = previous[0] if previous else task["prompt"]
    return [{"role": "system", "content": "Implement the requested Python function. Return only the complete function in a Python code block."},
            {"role": "user", "content": statement + "\nRequired signature: " + signature}]


def extract(text, task):
    return python_block(text)
