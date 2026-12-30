"""在项目目录执行 python -m repro --help。"""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .registry import build, catalog
from .report import report
from .runner import run
from .store import ROOT


def run_one(plan, args):
    spec = plan.spec
    n = len(plan.bench.tasks())
    if args.smoke:
        if args.smoke >= n:
            raise ValueError("冒烟题数须小于完整题数")
        n = args.smoke
    print(f"{spec['id']} · {plan.evidence} · {n} 题 × 2 模型 × 2 条件 × {spec['repeats']} 次", flush=True)
    if args.action == "plan":
        return True
    folder, counts = run(plan, ROOT / "runs", args.smoke)
    result = report(folder)
    print(f"{result['status']} · 新建预测或归档记录 {counts['predicted']} · 新建评分记录 {counts['scored']}")
    print(folder / "report.md", flush=True)
    return result["status"] in ("complete", "smoke", "exploratory") and bool(result.get("n"))


def main():
    parser = argparse.ArgumentParser(description="论文登记、实验计划、复现与四组配对")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("catalog", help="检查 papers 下的登记与筛选状态")
    for verb in ("plan", "run"):
        cmd = sub.add_parser(verb, help="检查实验配置" if verb == "plan" else "执行实验并生成报告")
        cmd.add_argument("experiment", nargs="+", help="experiments 下的一个或多个编号")
        cmd.add_argument("--smoke", type=int, default=0, help="仅验证前 N 题，默认完整校准")
        cmd.add_argument("--keep-going", action="store_true", help="单个实验出错时继续其他实验，最终仍返回非零状态")
    sub.add_parser("report", help="离线重算报告").add_argument("folder", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[
        RotatingFileHandler(ROOT / "repro.log", maxBytes=10_000_000, backupCount=3, encoding="utf8")])
    if args.action == "catalog":
        print(json.dumps(catalog(), indent=2, ensure_ascii=False))
        return 0
    if args.action == "report":
        folder = args.folder.resolve()
        if not folder.is_relative_to((ROOT / "runs").resolve()):
            parser.error("只接受当前项目 runs 下的批次目录")
        print(json.dumps(report(folder), indent=2, ensure_ascii=False))
        return 0
    if args.smoke < 0:
        parser.error("冒烟题数不能为负")
    if not args.keep_going:
        plans = [build(name) for name in args.experiment]
        return int(not all([run_one(plan, args) for plan in plans]))
    failed = []
    for name in args.experiment:
        try:
            if not run_one(build(name), args):
                failed.append(name)
        except Exception as exc:
            logging.exception("批处理跳过 %s", name)
            print(f"{name} 失败 · {exc}", flush=True)
            failed.append(name)
    if failed:
        print("未完成的实验 " + "、".join(failed), flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, KeyError, ValueError, RuntimeError) as exc:
        logging.exception("运行失败")
        raise SystemExit(f"运行失败 {exc}")
