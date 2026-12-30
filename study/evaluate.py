"""只向固定的断网 Docker 镜像发送待测源码和测试，宿主不执行候选代码。"""
import hashlib
import ast
import json
import logging
import os
import re
import subprocess
import sys
from collections import Counter
from logging.handlers import RotatingFileHandler

from .data import DATA, SAMPLE, SOLID, blob, human

MAVEN = "8ed65e03614fbb87192602cb16aab48e9fd8a821"
IMAGE = "sha256:dd99131cfadb6e6cf84813573ea834b906a1ed7d70c77020fb05d23e324ee640"
IMAGE = os.environ.get("REPRO_JUDGE_IMAGE", IMAGE)
if not re.fullmatch(r"sha256:[a-f0-9]{64}", IMAGE):
    raise ValueError("REPRO_JUDGE_IMAGE 必须是固定的本地镜像 ID")
# 每项在新子进程中运行。测试和模型输出都通过标准输入进入容器。
BOOT = r"""
import sys, subprocess, json, resource
resource.setrlimit(resource.RLIMIT_FSIZE, (1048576,1048576))
for program in json.load(sys.stdin):
    try:
        p = subprocess.run([sys.executable, '-B', '-P', '-'], input=program.encode(), timeout=6,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        err = p.stderr.decode('utf8','replace').splitlines()
        result = 'pass' if p.returncode == 0 else (err[-1][:200] if err else 'exit '+str(p.returncode))
    except subprocess.TimeoutExpired:
        result = 'timeout'
    print(json.dumps(result),flush=True)
"""


def execute(programs, seconds=6, *, cpu=1, memory=768, native=False):
    if cpu not in (1, 2, 4) or memory not in (512, 768, 1024, 2048, 4096):
        raise ValueError("容器配额错误")
    boot = BOOT.replace("timeout=6,", f"timeout={int(seconds)},")
    prefix = [] if native or sys.platform != "win32" else ["wsl.exe", "-d", "FeatureBenchLab", "--"]
    command = prefix + ["docker", "run", "--rm", "-i",
               "--pull=never", "--network", "none", "--read-only", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,noexec,size=64m",
               "--user", "65534:65534", "--pids-limit", "48", "--memory", f"{memory}m", "--cpus", str(cpu),
               "--env", "OPENBLAS_NUM_THREADS=1", "--env", "HOME=/tmp",
               IMAGE, "python", "-B", "-P", "-c", boot]
    proc = subprocess.run(command, input=json.dumps(programs).encode(), capture_output=True,
                          timeout=70 + (seconds + 1) * len(programs))
    if proc.returncode:
        raise RuntimeError(proc.stderr[-800:])
    results = [json.loads(line) for line in proc.stdout.splitlines()]
    if len(results) != len(programs):
        raise RuntimeError("容器返回数量不符")
    return results


def grade(name, cases, candidates, *, style="script"):
    path = DATA / (name + ".json")
    ids = sorted(candidates)
    programs = []
    for i in ids:
        c = cases[i]
        if c["task_id"] != f"HumanEval/{i}":
            raise ValueError("题目不匹配")
        code = candidates[i]
        prefix = "from typing import *\n" if "from typing import *" not in code else ""
        if style == "routing":
            prefix = c["prompt"]
        program = prefix + code + "\n" + c["test"] + "\ncheck(" + c["entry_point"] + ")\n"
        # 作者将解答作为模块定义执行，不能触发候选自己的 __main__ 自测。
        # 此处仅构造字符串，解释和执行全部发生在离线容器的独立子进程。
        programs.append(program if style == "script" else "exec(" + repr(program) + ", {})")
    stamp = hashlib.sha256(json.dumps([IMAGE, BOOT, ids, programs]).encode()).hexdigest()
    if path.exists():
        report = json.loads(path.read_bytes())
        if report["digest"] != stamp:
            raise RuntimeError(f"结果已经冻结 {path}")
    else:
        results = execute(programs)
        report = dict(digest=stamp, image=IMAGE, verdicts=dict(zip(ids, results)))
        temp = path.with_suffix(".partial")
        temp.write_text(json.dumps(report, ensure_ascii=False), encoding="utf8")
        temp.replace(path)
    stats = Counter(v.split(":")[0] for v in report["verdicts"].values())
    print(name, len(ids), stats, flush=True)
    logging.info("%s %s %s", name, stamp, stats)
    return {int(i): v for i, v in report["verdicts"].items()}


def controls(name, cases):
    refs = {i: r["prompt"]+r["canonical_solution"] for i, r in enumerate(cases)}
    stubs = {i: "def "+r["entry_point"]+"(*args, **kwargs): raise NotImplementedError" for i,r in enumerate(cases)}
    a = grade(name+"_reference", cases, refs)
    b = grade(name+"_stub", cases, stubs)
    failed = [i for i in a if a[i] != "pass" or b[i] == "pass"]
    if failed:
        print("INVALID CONTROLS", name, failed, flush=True)


def dataset(repo, sha, filename):
    data = [json.loads(line) for line in blob(repo, sha, filename).splitlines() if line.strip()]
    index = {row["task_id"]: row for row in data}
    if len(index) != 164 or len(data) != 164:
        raise ValueError("题目缺失或重复")
    return [index[f"HumanEval/{i}"] for i in range(164)]


def solid(style="script"):
    cases = dataset("SolidCoder", SOLID, "data/HumanEval/HumanEval.jsonl")
    controls("solid", cases)
    for model in ("gpt-oss-120b", "grok-4.1-fast"):
        for arm in ("CodeSIM", "SolidCoder"):
            path = f"results/HumanEval/{arm}/{model}/Python3-0-0.95-1/Run-1/Results.jsonl"
            rows = dataset("SolidCoder", SOLID, path)
            codes = {i:r["source_codes"][0] for i,r in enumerate(rows)}
            label = "solid" if style == "script" else "module"
            scores = grade(f"{label}_{model}_{arm}", cases, codes, style=style)
            print("different", [i for i, row in enumerate(rows) if row["is_solved"] != (scores[i]=="pass")])


def maven():
    cases = dataset("MavenCoder", MAVEN, "data/humanevalplus.jsonl")
    controls("plus", cases)
    controls("base", human())
    for model in ("gpt-4.1-nano", "gpt-4o-mini", "qwen3-coder-plus"):
        path = f"results/humanevalplus_{model}_global=3_debug=3_valid=1_strategy=mean_prob.jsonl"
        rows = dataset("MavenCoder", MAVEN, path)
        codes = {i:r["solution"] for i,r in enumerate(rows)}
        grade(f"maven_{model}_base", human(), codes)
        grade(f"maven_{model}_plus", cases, codes)


def extract(text):
    blocks = re.findall(r"```python\n(.*?)\n```", text, re.DOTALL)
    return max(blocks, key=len).strip() if blocks else text.strip()


def maven_extract(text):
    constants = ast.parse(blob("MavenCoder", MAVEN, "src/constant.py"))
    imports = next(node.value.value for node in constants.body if isinstance(node, ast.Assign)
                   and getattr(node.targets[0], "id", "") == "import_helper")
    for pattern in (r"```python(.*?)```", r"```(.*?)```"):
        match = re.search(pattern, text, re.S)
        if match:
            text = match[1]
            break
    code = text.strip()
    for sep in ["\n#", "\nif", "\nassert"]:
        code = code.split(sep, 1)[0]
    return imports + "\n" + code


def local(label, arms):
    for model in ("coder", "qwen3"):
        rows = json.loads((DATA / model / (label+".json")).read_bytes())
        for arm in arms:
            extractor = extract if label == "routing" else maven_extract
            predictions = {i:extractor(rows[str(i)][arm]["response"]) for i in SAMPLE}
            grade(f"{label}_{model}_{arm}", human(), predictions,
                  style="routing" if label == "routing" else "module")


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True, parents=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[RotatingFileHandler(DATA / "evaluate.log", maxBytes=10_000_000,
                                                      backupCount=3, encoding="utf8")])
    for stage in sys.argv[1:]:
        if stage == "solid":
            solid()
        elif stage == "module":
            solid("module")
        elif stage == "maven":
            maven()
        elif stage == "routing":
            local("routing", ["fewshot","routing"])
        elif stage == "transfer":
            local("transfer", ["without_plan","with_plan"])
        else:
            raise ValueError(stage)
