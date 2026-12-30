"""独立进程。按题保存远程进度，复用人工核对过的提示和反馈回路。"""
import json
import sys
from pathlib import Path

from .api import Chat
from . import howmany_review, prompt_worker, review_worker

def main():
    request = json.load(sys.stdin)
    folder = Path(request["folder"])
    name = request["model"]
    items = request["jobs"]
    backend = items[0]["job"]["backend"]
    if any(i["job"]["backend"] != backend for i in items):
        raise ValueError("不同服务配置不能混合调用")
    engine = Chat(name, backend)
    env = dict(provider=backend["provider"], endpoint_digest=backend["endpoint_digest"],
               temperature=0, thinking_requested=False)
    review_worker.ADAPTERS[howmany_review.PAPER] = howmany_review
    groups = {}
    for item in items:
        job = item["job"]
        if "group" in job:
            if job["group"] != [job["task"]]:
                raise ValueError("远程修复按单题调度")
            groups.setdefault(job["task"]["task_id"], []).append(item)
        else:
            prompt_worker.process([item], engine, folder, env)
    for group in groups.values():
        review_worker.process(engine, group, folder, env)


if __name__ == "__main__":
    main()
