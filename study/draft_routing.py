"""使用预留的 AdapterAuthor 接口批量生成配置草稿。无网络，不注册，不执行。"""
import json
from collections import Counter, defaultdict

from repro.contracts import AdapterDraft, AuthorRequest
from repro.rg_source import SOURCES
from repro.store import publish, read
from .adapter_inventory import inventory
from .data import DATA, ROOT, ROUTE


def describe_pair(entries, pair):
    baseline, method = pair["Fewshot"], pair["RoutingGen"]
    arms = [entries[baseline], entries[method]]
    ref = [entries[SOURCES[a][0]+".py"]["process"] for a in ("fewshot", "routing")]
    name = arms[0]["benchmark"]
    routing = [p for p, e in entries.items()
               if e["stage"] == "router" and e["benchmark"].lower() == name.lower()]
    notes = ["核定权重、题号映射、输出格式及评分协议"]
    if not routing:
        notes.append("没有同名基准的路由入口，核对数据映射")
    if arms[0]["parameters"] != arms[1]["parameters"]:
        notes.append("两组采样参数不同")
    if not arms[0]["fewshot_template"] or arms[0]["fewshot_template"] != arms[1]["fewshot_template"]:
        notes.append("无法确认两组直接生成提示一致")
    if any(a["missing_keys"] for a in arms):
        notes.append("入口引用的配置缺键")
    interfaces = [a["process"] for a in arms]
    if not all(interfaces):
        kind = "other_entry"
        notes.append("需另行适配服务调用与返回值")
    elif any(p["args"] != r["args"] for p, r in zip(interfaces, ref, strict=True)):
        kind = "signature_change"
    elif any(p["required_task_keys"] != r["required_task_keys"] for p, r in zip(interfaces, ref, strict=True)):
        kind = "task_fields_change"
        notes.append("核对 test_list 是否为公开示例，隔离隐藏测试")
    elif any(p["body_digest"] != r["body_digest"] for p, r in zip(interfaces, ref, strict=True)):
        kind = "body_change"
        notes.append("签名一致但函数体依赖不同，需复查")
    else:
        kind = "same_function_tree"
    return dict(benchmark=name, generator=arms[0]["model_directory"], match=kind,
                route_candidates=routing, review=notes,
                arms=[dict(path=path, entry=info["entry"], parameters=info["parameters"],
                           process=info["process"], config=info["config"], bind=info["required_empty"],
                           missing=info["missing_keys"])
                      for path, info in zip([baseline, method], arms, strict=True)])


class RoutingDraftAuthor:
    def propose(self, request: AuthorRequest) -> AdapterDraft:
        if (request.paper["id"] != "routinggen" or request.paper["commit"] != ROUTE or
                request.checkout.resolve() != (ROOT / "sources/RoutingGen").resolve()
                or request.claim.get("arms") != ["fewshot", "routing"]):
            raise ValueError("此草稿模板仅覆盖已锁定的 RoutingGen 与 Fewshot")
        entries = inventory()["entries"]
        pairs = defaultdict(dict)
        for path, e in entries.items():
            if e["stage"] == "router":
                continue
            group = pairs[e["benchmark"], e["model_directory"]]
            if e["stage"] in group:
                raise ValueError("同一条件有多个入口，请复核")
            group[e["stage"]] = path
        drafts = [describe_pair(entries, pair) for pair in pairs.values()]
        output = dict(status="draft", commit=ROUTE, interfaces=request.interfaces,
                      summary=Counter(p["match"] for p in drafts), pairs=drafts)
        return AdapterDraft(files={"routing_drafts.json": json.dumps(output, indent=2, ensure_ascii=False)},
                            evidence=tuple(entries), tests=("test_live",),
                            review_notes=("按生成函数引用树分组，未验证运行、路由器和评分器等价性。",))


if __name__ == "__main__":
    request = AuthorRequest(read(ROOT / "papers/routinggen.json"), ROOT / "sources/RoutingGen",
                            read(ROOT / "experiments/routinggen_live.json"), ("BatchMethod", "BatchBenchmark"))
    draft = RoutingDraftAuthor().propose(request)
    for name, body in draft.files.items():
        publish(DATA / name, (body + "\n").encode())
        print(name, json.loads(body)["summary"])
