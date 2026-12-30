"""核对旧版 PairCoder 的会话。按题号收齐整对结果，保留生成不完整的失败。"""
import io
import re
import subprocess

from repro.store import cached, save
from repro.pair_review import COMMIT, extract
from repro.live_human import program
from .data import ROOT, human
from .evaluate import BOOT, IMAGE, execute

OUT = ROOT / "runs" / "pair_archive"


def logs():
    git = ["git", "-C", str(ROOT / "sources/PairCoder")]
    paths = subprocess.check_output(git+["ls-tree","-r","--name-only",COMMIT,"data/gpt3.5turbo"]).decode().splitlines()
    refs = "".join(f"{COMMIT}:{p}\n" for p in paths)
    stream = io.BytesIO(subprocess.check_output(git+["cat-file","--batch"],input=refs.encode()))
    result = {}
    for p in paths:
        size = int(stream.readline().split()[2])
        content = stream.read(size).decode()
        if stream.read(1) != b"\n":
            raise ValueError(p)
        i = int(re.search(r"output-(\d+)\.txt$",p)[1])
        if i in result or not 0 <= i < 164:
            raise ValueError("题号异常")
        result[i] = content
    return result


def main():
    tasks, data = human(), logs()
    rows, programs, excluded = [], [], {}
    for i, task in enumerate(tasks):
        if i not in data:
            excluded[i] = "missing"
            continue
        parts = re.split(r"(?m)^={6,}\s*(.+?)\s*={6,}[ \t]*\r?$", data[i])
        if len(parts) < 7 or not parts[1].startswith("code, driver=") or parts[-2] != "final code":
            excluded[i] = "unparsed"
            continue
        a, b = extract(parts[2]), extract(parts[-1])
        signature = r"(?m)^\s*def\s+" + re.escape(task["entry_point"]) + r"\s*\("
        if not re.search(signature, a):
            raise ValueError(f"初稿与题号匹配待查 {i}")
        programs.extend([program(task, a), program(task, b)])
        rows.append(dict(task=i, edits=sum(x.startswith("fix_errors,") for x in parts[1::2]),
                         changed=a!=b, incomplete_final=not re.search(signature, b)))
    if not programs:
        raise ValueError("无可测候选")
    verdicts, tag, _ = cached(OUT/"tests", [IMAGE, BOOT, programs, 3], lambda: execute(programs, 3))
    for row, a, b in zip(rows, verdicts[::2], verdicts[1::2], strict=True):
        row.update(first=a, final=b)
    summary = dict(commit=COMMIT, tag=tag, files=len(data), n=len(rows), edits=sum(r["edits"] for r in rows),
                   changed=sum(r["changed"] for r in rows), excluded=excluded,
                   first=sum(r["first"]=="pass" for r in rows), final=sum(r["final"]=="pass" for r in rows),
                   wins=[r["task"] for r in rows if r["first"]!="pass" and r["final"]=="pass"],
                   losses=[r["task"] for r in rows if r["first"]=="pass" and r["final"]!="pass"])
    print(summary)
    save(OUT/"summary.json", dict(summary, rows=rows))


if __name__ == "__main__":
    main()
