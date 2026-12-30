"""静态盘点 RoutingGen 的入口和配置，只产出待审核草稿，不执行作者代码。"""
import ast
import io
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import PurePosixPath

import yaml

from repro.store import key, publish
from .data import DATA, ROOT, ROUTE


def sources():
    git = ["git", "-C", str(ROOT / "sources/RoutingGen")]
    paths = subprocess.check_output(git + ["ls-tree", "-r", "--name-only", ROUTE]).decode().splitlines()
    scripts = [p for p in paths if p.endswith(".py") and (
        "/generate/methods/RoutingGen/" in p or "/generate/methods/Fewshot/" in p
        or p.startswith("routing/") and p.endswith("/run_routing.py"))]
    if not scripts:
        raise ValueError("未找到适配目标")
    files = [p for script in scripts for p in (script, script[:-3] + ".yaml")]
    batch = "".join(f"{ROUTE}:{p}\n" for p in files).encode()
    stream = io.BytesIO(subprocess.check_output(git + ["cat-file", "--batch"], input=batch))
    contents = {}
    for path in files:
        _, kind, size = stream.readline().split()
        if kind != b"blob":
            raise ValueError(path)
        contents[path] = stream.read(int(size)).decode("utf8")
        if stream.read(1) != b"\n":
            raise ValueError(path)
    for script in scripts:
        config = script[:-3] + ".yaml"
        yield script, config, ast.parse(contents[script]), yaml.safe_load(contents[config])


def leaves(value, prefix=""):
    if isinstance(value, dict):
        for name, child in value.items():
            yield from leaves(child, f"{prefix}.{name}".lstrip("."))
    elif isinstance(value, list):
        for child in value:
            yield from leaves(child, prefix + "[]")
    else:
        yield prefix, value


def referenced(functions, entry):
    # 跟随静态函数名引用，包括传给 multiprocessing 的 target。动态分派仍需人工核实。
    by_name = {f.name: f for f in functions}
    pending, reached = [entry.name], set()
    while pending:
        name = pending.pop()
        if name in reached:
            continue
        reached.add(name)
        pending.extend(n.id for n in ast.walk(by_name[name])
                       if isinstance(n, ast.Name) and n.id in by_name)
    return [by_name[name] for name in sorted(reached)]


def settings(tree, fields, active):
    # 只推断本次提交使用的静态字典访问和一层别名。空值不自动视作必填。
    aliases = {"config": ""}
    reads = {}

    def lookup(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id)
        if (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)):
            parent = lookup(node.value)
            if parent is not None:
                return f"{parent}.{node.slice.value}".lstrip(".")

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            field = lookup(node.value)
            if field and node.targets[0].id.endswith("_cfg"):
                aliases[node.targets[0].id] = field
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            field = lookup(node)
            if field:
                reads.setdefault(field, node.lineno)
        if isinstance(node, ast.Compare) and getattr(node.left, "id", "") == "safetensors_shards":
            # YAML 显式 null 不会触发 dict.get 的默认值，后续数字比较要求整数。
            reads.setdefault("model.safetensors_shards", node.lineno)
    blank = {k for k, v in fields.items() if v in (None, "")}
    required = blank.intersection(reads)
    missing = {k for k in reads if k not in fields and not any(
        f.startswith((k + ".", k + "[]")) for f in fields)}
    inactive = {k for k in missing if not any(f.lineno <= reads[k] <= f.end_lineno for f in active)}
    return dict(required_empty=sorted(required), other_empty=sorted(blank - required),
                missing_keys=sorted(missing - inactive), unreferenced_missing_keys=sorted(inactive),
                evidence_lines={k: reads[k] for k in sorted(required | missing)})


def process_interface(functions):
    entry = next((f for f in functions if f.name == "process_tasks"), None)
    if entry is None:
        return None
    keys = {n.slice.value for n in ast.walk(entry) if isinstance(n, ast.Subscript)
            and getattr(n.value, "id", "") == "task" and isinstance(n.slice, ast.Constant)}
    return dict(args=ast.unparse(entry.args), required_task_keys=sorted(keys), line=entry.lineno,
                body_digest=key([ast.dump(f) for f in referenced(functions, entry)]))


def inventory():
    entries = {}
    groups = defaultdict(lambda: {s: defaultdict(list) for s in ("yaml", "signatures", "script_ast")})
    definitions = defaultdict(list)
    for script, config, tree, data in sources():
        path = PurePosixPath(script)
        stage = "router" if path.name == "run_routing.py" else path.parent.name
        functions = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        entry = next(f for f in functions if f.name == ("process_dataset" if stage == "router" else "main"))
        fields = dict(leaves(data))
        signatures = [(f.name, ast.dump(f.args)) for f in functions]
        definitions[stage].extend(key(ast.dump(f)) for f in functions)
        groups[stage]["yaml"][key(sorted(fields))].append(script)
        groups[stage]["signatures"][key(signatures)].append(script)
        groups[stage]["script_ast"][key(ast.dump(tree))].append(script)
        flags = [n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and getattr(n.func, "attr", "") == "add_argument" and n.args
                 and isinstance(n.args[0], ast.Constant)]
        # 只保留已知公开超参数。密钥和服务地址不进入产物。
        params = ("n_samples", "seed", "model.max_length", "model.temperature", "model.top_p",
                  "processing.max_tokens", "processing.temperature", "openai.max_tokens", "openai.temperature")
        template = data.get("fewshot_messages" if stage == "RoutingGen" else "messages")
        entries[script] = dict(
            stage=stage, benchmark=path.parts[2] if stage == "router" else path.parts[0],
            model_directory=path.parts[1], config=config,
            process=process_interface(functions), fewshot_template=key(template) if template else None,
            entry=f"{entry.name}({ast.unparse(entry.args)})", entry_line=entry.lineno,
            cli_flags=flags, parameters={k: fields[k] for k in params if k in fields},
            **settings(tree, fields, referenced(functions, entry)))

    summary = {}
    for stage, data in groups.items():
        fn = definitions[stage]
        items = [v for v in entries.values() if v["stage"] == stage]
        summary[stage] = dict(files=len(items), definitions=len(fn), unique_definitions=len(set(fn)),
                              duplicate_pct=round(100 * (1 - len(set(fn)) / len(fn)), 1),
                              missing_keys_files=sum(bool(v["missing_keys"]) for v in items),
                              unreferenced_keys_files=sum(bool(v["unreferenced_missing_keys"]) for v in items),
                              group_counts={k: len(v) for k, v in data.items()})
    return dict(commit=ROUTE, python=sys.version.split()[0], pyyaml=yaml.__version__,
                status="draft", summary=summary, groups=groups, entries=entries,
                notes=["签名按顶层函数名与形参 AST 的有序列表分组。YAML 仅比较叶键路径。",
                       "重复率按顶层函数 AST 去重，保留常量和变量名。不能据此推算跨论文节省的工时。",
                       "必填空值为静态读取和分片数比较推断，需审查条件分支、动态访问和输出格式。",
                       "缺失键按入口静态函数名引用关系分类，未引用函数的读键不作为已确认故障。"])


if __name__ == "__main__":
    result = inventory()
    payload = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False)
    publish(DATA / "adapter_inventory.json", (payload + "\n").encode())
    print(json.dumps(result["summary"], indent=2))
