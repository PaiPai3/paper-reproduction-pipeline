"""只切换题面辅助定义，在同一隔离评分器重测所有带辅助函数的题。"""
import ast

from .data import human
from .evaluate import MAVEN, dataset, grade

MODELS = ("gpt-4.1-nano", "gpt-4o-mini", "qwen3-coder-plus")


def preamble(case):
    prompt = case["prompt"]
    has_helper = False
    for node in ast.parse(prompt).body:
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name == case["entry_point"]:
            return "".join(prompt.splitlines(keepends=True)[:node.lineno-1]) if has_helper else ""
        has_helper = True
    raise ValueError(case["task_id"])


def main():
    cases = human()
    helpers = {i: prefix for i, c in enumerate(cases) if (prefix := preamble(c))}
    for model in MODELS:
        file = f"results/humanevalplus_{model}_global=3_debug=3_valid=1_strategy=mean_prob.jsonl"
        rows = dataset("MavenCoder", MAVEN, file)
        for variant in ("absent", "present"):
            codes = {i: (prefix if variant == "present" else "") + rows[i]["solution"]
                     for i, prefix in helpers.items()}
            grade(f"helpers_{variant}_{model}", cases, codes)


if __name__ == "__main__":
    main()
