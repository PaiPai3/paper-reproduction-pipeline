"""按论文清单取得固定提交，不 checkout 或执行论文仓库中的脚本。"""
import argparse
import subprocess

from repro.registry import catalog
from repro.store import ROOT

FOLDERS = {"thinkless": "cot-llm-probing", "storycoder": "StoryCoder", "howmany": "iterative-code-repair",
           "routinggen": "RoutingGen", "solidcoder": "SolidCoder", "feedback": "feedback-over-form",
           "mavencoder": "MavenCoder", "paircoder": "PairCoder", "paircoderplus": "PairCoder",
           "intentcoding": "IntentCoding", "tracecoder": "TraceCoder", "ssd": "ml-ssd", "ifmap": "IF-MAS"}


def fetch(name, entry):
    paper = entry["paper"]
    if entry["status"] != "candidate" or name not in FOLDERS:
        raise ValueError("不支持该仓库")
    target = ROOT / "sources" / FOLDERS[name]
    target.parent.mkdir(exist_ok=True)

    def git(*args, **kwargs):
        return subprocess.run(["git", "-C", str(target), *args], **kwargs)

    if not target.exists():
        target.mkdir()
        git("init", "-q", check=True)
        git("remote", "add", "origin", paper["repository"]+".git", check=True)
    if not (target / ".git").is_dir():
        raise ValueError("目标不是 Git 仓库")
    sha = paper["commit"]
    if git("cat-file", "-e", sha+"^{commit}", stderr=subprocess.DEVNULL).returncode:
        git("fetch", "--depth=1", "--no-tags", paper["repository"]+".git", sha, check=True)
    git("cat-file", "-e", sha+"^{commit}", check=True)
    print(name, sha)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("papers", nargs="+", choices=sorted(FOLDERS))
    entries = catalog()
    for name in parser.parse_args().papers:
        fetch(name, entries[name])
