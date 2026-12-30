"""在离线 CUDA 进程内调用固定提交的函数，每次给作者入口一个空目录。"""
import json
from functools import lru_cache

from .gpu_stage import execute
from .rg_source import load_entry

entry = lru_cache(None)(load_entry)


def rows(path, tid, n):
    records = [json.loads(s) for s in path.read_bytes().splitlines()]
    if len(records) != n or any(r["task_id"] != tid for r in records):
        raise ValueError(f"{tid} 作者输出数量或题号不符")
    return records


def generate(job, tmp, torch, model, tokenizer):
    arm, task = job["arm"], job["task"]
    fn, cfg = entry(arm, torch)
    tid = task["task_id"]
    if arm == "router":
        label, reason, _ = fn(task["prompt"], model, tokenizer, cfg["prompts"], enable_thinking=False,
                              max_new_tokens=cfg["processing"]["max_tokens"])
        return dict(task=tid, label=label, reason=reason)
    n = job["samples"]
    params = cfg["model"]
    code, idea = tmp / "code.jsonl", tmp / "ideas.jsonl"
    options = {"xcot_output_file": str(idea)} if arm == "routing" else {}
    fn(model=model, tokenizer=tokenizer, tasks=[task], max_length=params["max_length"],
       temperature=params["temperature"], top_p=params["top_p"], n_samples=n,
       final_code_output_file=str(code), device=model.device, config=cfg, **options)
    result = dict(task=tid, solutions=[r["completion"] for r in rows(code, tid, n)], approach="fewshot")
    if arm == "routing":
        result["approach"] = rows(tmp / "code_task_token_stats.jsonl", tid, 1)[0]["approach"]
        count = 0 if task["routing_label"] == "Easy" else n
        result["ideas"] = [r["xcot"] for r in rows(idea, tid, count)]
    return result


if __name__ == "__main__":
    execute(generate)
