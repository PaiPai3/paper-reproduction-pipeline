"""离线验证配对和汇总。不运行模型、补丁或评分环境。"""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from statistics import fmean

from adapters import ADAPTERS

HERE = Path(__file__).resolve().parent


def summarize(spec):
    output = {}
    reference = None
    for model, (a, b) in ADAPTERS[spec["adapter"]](spec):
        if a.keys() != b.keys() or len(a) != spec["tasks"]:
            raise ValueError(f"两组题目不一致 {model}")
        if any((a[k] is None) != (b[k] is None) for k in a):
            raise ValueError(f"单边缺失 {model}")
        keys = sorted(k for k in a if a[k] is not None)
        if len(keys) != spec["eligible"] or not keys:
            raise ValueError(f"有效题数不符 {model}")
        group = (set(a), keys)
        if reference is not None and reference != group:
            raise ValueError("模型间题目不一致")
        reference = group
        delta = [b[k] - a[k] for k in keys]
        output[model] = {
            "n": len(keys), "not_applicable": len(a) - len(keys),
            "a_pct": round(100 * fmean(a[k] for k in keys), 4),
            "b_pct": round(100 * fmean(b[k] for k in keys), 4),
            "b_minus_a_pp": round(100 * fmean(delta), 4),
            "b_wins": sum(x > 0 for x in delta), "b_losses": sum(x < 0 for x in delta),
            "ties": delta.count(0)
        }
    if not output or output.keys() != spec["models"].keys():
        raise ValueError("模型配置与实际结果不符")
    return {k: spec[k] for k in ("id", "metric", "arms", "evidence")} | {"results": output}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", nargs="?", type=Path, default=HERE / "replay.json")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        RotatingFileHandler(HERE / "replay.log", maxBytes=10_000_000, backupCount=3, encoding="utf8")
    ])
    try:
        report = [summarize(spec) for spec in json.loads(args.config.read_bytes())]
        logging.info("回放完成 %s", [r["id"] for r in report])
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except Exception:
        logging.exception("回放中止")
        raise


if __name__ == "__main__":
    main()
