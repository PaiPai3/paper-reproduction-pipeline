"""固定作者的 GPT-4o-mini 规划，比较接收同一规划与不接收规划的本地代码生成器。"""
import ast
import re
import sys
from .data import blob, public_tasks
from .evaluate import MAVEN, dataset
from .batch import Batch, save_candidates


def templates():
    # 仅读取字符串，仓库源码不会在宿主运行。
    source = blob("MavenCoder", MAVEN, "src/generators/prompt.py")
    system = next(node.value.value for node in ast.walk(ast.parse(source))
                  if isinstance(node, ast.Assign) and getattr(node.targets[0], "attr", "") == "IMPLEMENTATION_SYSTEM")
    return system


def message(system, problem, plan):
    prompt = f"### Question:\n{problem.strip()}\n\n"
    if plan:
        prompt += f"### Approach:\n{plan}\n\n"
    return [{"role":"system", "content":system}, {"role":"user", "content":prompt}]


def main(which):
    rows = dataset("MavenCoder", MAVEN, "results/humanevalplus_gpt-4o-mini_global=3_debug=3_valid=1_strategy=mean_prob.jsonl")
    tasks = public_tasks()
    system = templates()
    engine = Batch(which)
    for i, prompt in tasks.items():
        if rows[i]["problem"].strip() != prompt.strip() or not rows[i]["solution_approach"]:
            raise ValueError("题面或规划不匹配")
    base = engine.stage("without_plan", {i:message(system, p, "") for i,p in tasks.items()}, 300)
    planned = engine.stage("with_plan", {i:message(system,p,rows[i]["solution_approach"]) for i,p in tasks.items()}, 300)
    save_candidates(which, "transfer", {i:dict(without_plan=base[i],with_plan=planned[i]) for i in tasks})


if __name__ == "__main__":
    main(sys.argv[1])
