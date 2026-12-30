"""MavenCoder 局部消融。两组共用作者实现与提取函数，只有方法组新增一次 easy 规划。"""
import ast
import hashlib
import re
from functools import lru_cache
from types import SimpleNamespace

from study.data import blob

PAPER = "mavencoder"
COMMIT = "8ed65e03614fbb87192602cb16aab48e9fd8a821"
ARMS = ["direct", "easy_plan"]
EVIDENCE = "MavenCoder 作者提示函数 · 本地新生成 easy 规划 · 局部消融"
FILES = {
    "src/generators/prompt.py": "2daaa3cbcdade20979f1eb52199c95d0ed3782fa3bc71b4a96d32dad54770f8d",
    "src/constant.py": "1058d77c6bec34c55fb4ac0413bba265396212592b1a95fd8a2e8b25936bbfe7",
    "src/utils.py": "c6a5e93a11e9ad01c1e17e1f8c80af9311fedffb41eff7ed1b3cca47b2c487d8",
}


def checked(path):
    data = blob("MavenCoder", COMMIT, path)
    if hashlib.sha256(data).hexdigest() != FILES[path]:
        raise ValueError("MavenCoder 作者文件版本不符 " + path)
    return ast.parse(data, filename=path)


@lru_cache(maxsize=1)
def author():
    constants = {n.targets[0].id: ast.literal_eval(n.value)
                 for n in checked("src/constant.py").body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", "") in ("simple_datasets", "import_helper")}
    if "humanevalplus" not in constants["simple_datasets"]:
        raise ValueError("缺少作者 HumanEval+ 提示分支")
    env = {"__builtins__": {"str": str}, "simple_datasets": constants["simple_datasets"], "re": re}
    prompts = next(n for n in checked("src/generators/prompt.py").body
                   if isinstance(n, ast.ClassDef) and n.name == "prompt_words")
    # 仅加载摘要匹配的纯字符串函数，作者仓库的导入和主程序都不执行。
    for path, body, names in [
        ("src/generators/prompt.py", prompts.body, ("__init__", "planning_prompt", "code_implementation_prompt")),
        ("src/utils.py", checked("src/utils.py").body, ("remove_main", "extract_code")),
    ]:
        selected = [n for n in body if isinstance(n, ast.FunctionDef) and n.name in names]
        if tuple(n.name for n in selected) != names:
            raise ValueError("作者提示或提取函数已变更")
        exec(compile(ast.Module(body=selected, type_ignores=[]), path, "exec"), env)
    system = SimpleNamespace()
    env["__init__"](system)
    return env, system, constants["import_helper"]


def validate_sources():
    author()


def limits(arm):
    return {"direct": [256], "easy_plan": [160, 256]}[arm]


def messages(task, arm, previous):
    if set(task) != {"task_id", "prompt", "entry_point"}:
        raise ValueError("只允许输入公开题面、题号与入口")
    if len(previous) >= len(limits(arm)):
        raise ValueError("生成轮次超出预算")
    env, system, _ = author()
    if arm == "easy_plan" and not previous:
        instruction = system.PLANNING_SYSTEM
        text = env["planning_prompt"](system, task["prompt"], "", "easy")
    else:
        if previous and not previous[0].strip():
            raise ValueError("新规划为空，不能回退到直接生成")
        instruction = system.IMPLEMENTATION_SYSTEM
        text = env["code_implementation_prompt"](
            system, task["prompt"], "", "humanevalplus", previous[0] if previous else "")
    return [{"role": "system", "content": instruction}, {"role": "user", "content": text}]


def extract(text, task):
    env, _, imports = author()
    # 作者 simple_datasets 分支返回完整程序。在题面后换行，由隔离评分器执行。
    return "\n" + imports + "\n" + env["remove_main"](env["extract_code"](text))
