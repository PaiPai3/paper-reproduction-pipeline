"""已有 CUDA 环境的独立推理进程。用标准输入输出传输 JSON 行。"""
import contextlib
import json
import sys
from pathlib import Path


def main():
    here = Path(__file__).resolve().parents[2] / "DyCoder复现" / "core"
    sys.path.insert(0, str(here))
    with contextlib.redirect_stdout(sys.stderr):
        from generate import build_model
        ask, _, traces = build_model(sys.argv[1])
    for line in sys.stdin:
        req = json.loads(line)
        traces.clear()
        with contextlib.redirect_stdout(sys.stderr):
            ask("retrieval", req["prompt"], req["limit"], "You are a Python expert.")
        print(json.dumps(traces[0], ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
