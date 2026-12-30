"""用官方 HumanEval+ v0.1.10 输入交叉检查，逐题隔离执行。"""
import gzip
import json
import hashlib
from .data import DATA, ROOT
from .evaluate import MAVEN, IMAGE, BOOT, dataset, execute

SHA = "272720b90ac375502c8ed23cd791c2a93dfb22a911641a494da74a426c09f101"
# 仅作容器内程序文本；候选与参考实现不共享全局变量。
CHECK = r"""
import math, copy
import numpy as np

def get_fn(source, name):
    env = {}
    exec(source, env)
    return env[name]

def same(expected, actual, tol):
    if actual == expected:
        return True
    floats = isinstance(expected, float) or (isinstance(expected, (list, tuple)) and all(
        isinstance(i, float) for i in expected))
    if tol == 0 and floats:
        tol = 1e-6
    if not tol or type(expected) != type(actual):
        return False
    if isinstance(expected, (list,tuple)) and len(expected) != len(actual):
        return False
    return np.allclose(actual, expected, rtol=1e-7, atol=tol)

ref = get_fn(reference, entry)
fn = get_fn(candidate, entry)
for phase, suite in [('base', base), ('extra', extra)]:
    for n, args in enumerate(suite):
        try:
            out = fn(*copy.deepcopy(args))
            if entry == 'find_zero':
                assert abs(sum(c * math.pow(out, j) for j,c in enumerate(args[0]))) <= tol
            else:
                assert same(ref(*args), out, tol)
        except BaseException as e:
            raise AssertionError(f'{phase}/{n}/{type(e).__name__}') from None
"""


def cases():
    raw = (ROOT / "sources/HumanEvalPlus-0.1.10.jsonl.gz").read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("官方数据版本错误")
    rows = [json.loads(line) for line in gzip.decompress(raw).splitlines()]
    if [r["task_id"] for r in rows] != [f"HumanEval/{i}" for i in range(164)]:
        raise ValueError("题号不符")
    return rows


def recheck(model, rows, extend=False, *, base_only=False):
    # 单独运行基础输入，避免增强阶段的超时掩盖基础测试是否通过。
    tag = "base_only_" if base_only else ""
    candidates = None
    if model != "reference":
        file = f"results/humanevalplus_{model}_global=3_debug=3_valid=1_strategy=mean_prob.jsonl"
        candidates = dataset("MavenCoder", MAVEN, file)
    programs = []
    for i, row in enumerate(rows):
        ref = row["prompt"] + row["canonical_solution"]
        if candidates and candidates[i]["metadata"]["func_name"] != row["entry_point"]:
            raise ValueError(f"目标函数错配 {i}")
        code = candidates[i]["solution"] if candidates else ref
        values = dict(candidate=code, reference=ref, entry=row["entry_point"], tol=row["atol"],
                      base=row["base_input"], extra=[] if base_only else row["plus_input"])
        programs.append("".join(f"{k} = {v!r}\n" for k,v in values.items()) + CHECK)
    stamp = hashlib.sha256(json.dumps([IMAGE, BOOT, programs]).encode()).hexdigest()
    dest = DATA / f"cross_{tag}{model}.json"
    if dest.exists():
        record = json.loads(dest.read_bytes())
        if record["digest"] != stamp:
            raise ValueError("交叉验证版本改变")
        values = record["values"]
    else:
        values = execute(programs)
        dest.write_text(json.dumps(dict(digest=stamp,values=values)), encoding="utf8")
    if extend:
        pending = [i for i,v in enumerate(values) if v == "timeout"]
        target = DATA / f"extended_{tag}{model}.json"
        if target.exists():
            longer = json.loads(target.read_bytes())
            if longer["source"] != stamp or longer["seconds"] != 60:
                raise ValueError("超时复核的输入不一致")
            values = longer["values"]
        else:
            checked = execute([programs[i] for i in pending], seconds=60) if pending else []
            for i, outcome in zip(pending, checked, strict=True):
                values[i] = outcome
            target.write_text(json.dumps(dict(source=stamp, seconds=60, retried=pending, values=values)),
                              encoding="utf8")
    print(model, values.count("pass"), [(i,v) for i,v in enumerate(values) if v!="pass"],flush=True)


if __name__ == "__main__":
    import sys
    for m in ["reference","gpt-4.1-nano","gpt-4o-mini","qwen3-coder-plus"]:
        recheck(m, cases(), "--extend" in sys.argv, base_only="--base-only" in sys.argv)
