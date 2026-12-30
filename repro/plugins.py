"""只登记审核过的工厂。新增论文或适配器时在此注册，调度器保持不变。"""
from .archive import Archive, ArchivedModel, HistoricalMethod
from .human import build_human
from .dycoder import FsPath, Search
from .models import LocalQwen
from .rg_live import build_live
from .prompt_catalog import MODULES
from .prompt_chain import build_prompt
from .review import REVIEWS, build_review
from .repair import build_repair
from .mixed import build_mixed
from .registry import Plan
from .store import ROOT, check, read


# 此批次共同锁定检索实现、推理进程和回放适配器，后续插件可独立指定。
FILES = ("dycoder.py", "models.py", "worker.py", "archive.py")


def validate_pilot(spec, models):
    if set(models) != {"coder", "qwen3"}:
        raise ValueError("本试点只接入两款本地模型")
    if models["coder"]["name"] != "Qwen2.5-Coder-1.5B-Instruct" or models["qwen3"]["name"] != "Qwen3-1.7B":
        raise ValueError("模型 ID 与本地版本名称不一致")
    if spec.get("options"):
        raise ValueError("本试点不支持附加推理选项")


def retrieval(spec, paper, models):
    validate_pilot(spec, models)
    if spec["arms"] != ["bm25", "graph_first_10"] or spec["roles"] != ["retriever"]:
        raise ValueError("检索组或模型角色不兼容")
    return Plan(spec, paper, models, FsPath(paper), Search(),
                lambda m: LocalQwen(m, models[m]), "本地 CUDA 推理 · 局部检索", FILES)


def archive(spec, paper, models):
    validate_pilot(spec, models)
    if (spec["repeats"] != 1 or spec["roles"] != ["retriever", "generator"]
            or not set(spec["arms"]) <= {"direct", "similar", "related", "no_hop", "full"}):
        raise ValueError("归档只支持原有的实验组、角色和单次记录")
    bench = Archive(spec["benchmark"])
    return Plan(spec, paper, models, bench, HistoricalMethod(),
                lambda m: ArchivedModel(m, bench.rows), "历史回放 · 本地缩小版", FILES)


def verified_human(spec, paper, models):
    """生成与评分分批运行，登记前校验本轮冻结的两个阶段产物。"""
    inputs = read(ROOT / "study/inputs.json")[paper["id"]]
    for name, expected in inputs.items():
        check(ROOT / "runs/human_study" / name, expected)
    return build_human(spec, paper, models)


FACTORIES = {
    **{(name, "mixed_chat", "humaneval"): build_mixed for name in (*MODULES, "howmany")},
    ("howmany", "iterative_review", "humaneval"): build_repair,
    **{(name, "one_review", "humaneval"): build_review for name in REVIEWS},
    **{(name, "prompt_chain", "humaneval"): build_prompt for name in MODULES},
    ("routinggen", "author_functions", "humaneval"): build_live,
    ("solidcoder", "module", "humaneval"): verified_human,
    ("routinggen", "routing", "humaneval"): verified_human,
    ("mavencoder", "transfer", "humaneval"): verified_human,
    ("dycoder", "dycoder_search", "fs_path"): retrieval,
    ("dycoder", "historical", "DevEval"): archive,
    ("dycoder", "historical", "CoderEval"): archive,
}
