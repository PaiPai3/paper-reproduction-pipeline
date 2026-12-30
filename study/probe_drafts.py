"""在与已审核函数树相同的配置上重放接口测试。不会加载权重或执行草稿代码。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from repro.rg_source import load_entry
from repro.store import key, read, save
from .adapter_inventory import sources
from .data import DATA, ROOT, ROUTE, blob
from .draft_routing import AuthorRequest, RoutingDraftAuthor

DATASETS = {"HumanEval": "humaneval/human-eval-v2-20210705.jsonl", "OpenEval": "OpenEval/OpenEval_format.jsonl"}


class Inputs(dict):
    def to(self, device):
        return self


class Probe:
    """只记录消息和采样开关。返回易于检查的固定文本，无实际推理。"""
    eos_token_id = 0

    def __init__(self):
        self.messages = []
        self.sampling = []

    def apply_chat_template(self, messages, **kwargs):
        self.messages.append(messages)
        return "prompt"

    def __call__(self, prompts, **kwargs):
        return Inputs(input_ids=SimpleNamespace(shape=(1, 1)))

    def generate(self, **kwargs):
        self.sampling.append(kwargs["do_sample"])
        return [["prompt", "```python\nprobe_" + str(i) + "\n```"]
                for i in range(kwargs["num_return_sequences"])]

    def decode(self, tokens, **kwargs):
        return "".join(tokens)

    def batch_decode(self, batch, **kwargs):
        return [self.decode(t) for t in batch]


def exercise(fn, cfg, case, label, folder):
    test = Probe()
    code, ideas = folder / "code.jsonl", folder / "ideas.jsonl"
    extra = {}
    if label:
        case = dict(case, routing_label=label)
        extra["xcot_output_file"] = str(ideas)
    model = cfg["model"]
    fn(model=test, tokenizer=test, tasks=[case], max_length=model["max_length"],
       temperature=model["temperature"], top_p=model["top_p"], n_samples=2, device="mock",
       final_code_output_file=str(code), config=cfg, **extra)
    rows = [json.loads(s) for s in code.read_bytes().splitlines()]
    if len(rows) != 2 or any(r["task_id"] != case["task_id"] or not r["completion"].startswith("probe_")
                             for r in rows):
        raise ValueError("候选条数、题号或提取逻辑异常")
    expected = [True, False, False] if label == "Hard" else [True]
    if test.sampling != expected or len(test.messages) != len(expected):
        raise ValueError("调用顺序与预期不符")
    if label == "Hard":
        if len(ideas.read_bytes().splitlines()) != 2:
            raise ValueError("意图数不符")
        for i in range(2):
            if "probe_" + str(i) not in test.messages[i+1][-1]["content"]:
                raise ValueError("未传入对应意图")
    if any(case["prompt"] not in m[-1]["content"] for m in test.messages):
        raise ValueError("题面未传给模型")
    return key(test.messages)


def probe(pair, configs):
    path = "datasets/" + DATASETS[pair["benchmark"]]
    tasks = [json.loads(x) for x in blob("RoutingGen", ROUTE, path).splitlines() if x.strip()]
    public = [{k: row[k] for k in ("task_id", "prompt", "entry_point")} for row in tasks]
    if not public or len({r["task_id"] for r in public}) != len(public):
        raise ValueError("题号缺失或重复")
    first, second = (configs[a["path"]] for a in pair["arms"])
    # 调用审核过的参考函数，使用待测配置。候选仓库的模块级代码和模型加载器均不会执行。
    torch = SimpleNamespace(device=str)
    base, _ = load_entry("fewshot", torch)
    method, _ = load_entry("routing", torch)
    with TemporaryDirectory(dir=ROOT) as folder:
        baseline = exercise(base, first, public[0], None, Path(folder)/"baseline")
        easy = exercise(method, second, public[0], "Easy", Path(folder)/"easy")
        exercise(method, second, public[0], "Hard", Path(folder)/"hard")
    if baseline != easy:
        raise ValueError("Easy 分支与对照消息不一致")
    return dict(status="mock_pass", valid_schema_count=len(public), example=public[0]["task_id"])


def main():
    req = AuthorRequest(read(ROOT / "papers/routinggen.json"), ROOT / "sources/RoutingGen",
                        read(ROOT / "experiments/routinggen_live.json"), ("BatchMethod", "BatchBenchmark"))
    draft = json.loads(RoutingDraftAuthor().propose(req).files["routing_drafts.json"])
    configs = {path: cfg for path, _, _, cfg in sources()}
    result = {}
    for pair in draft["pairs"]:
        name = pair["benchmark"] + "/" + pair["generator"]
        if pair["match"] != "same_function_tree":
            result[name] = dict(status="review", reason=pair["match"])
            continue
        try:
            result[name] = probe(pair, configs)
        except (ValueError, TypeError, KeyError, AttributeError, OSError) as error:
            result[name] = dict(status="mock_failed", reason=str(error))
    save(DATA / "routing_draft_probes.json", dict(commit=ROUTE, draft_digest=key(draft), results=result))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(any(r["status"] == "mock_failed" for r in result.values()))


if __name__ == "__main__":
    raise SystemExit(main())
