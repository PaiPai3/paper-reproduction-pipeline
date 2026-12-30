"""本地只读输入与可恢复结果。"""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
DY = ROOT.parent / "DyCoder复现"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()


def key(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(path, expected):
    if digest(path) != expected:
        raise ValueError(f"输入版本不符 {path}")


def read(path):
    return json.loads(path.read_bytes())


def publish(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def save(path, obj):
    publish(path, encode(obj) + b"\n")


def cached(folder, identity, compute):
    tag = key(identity)
    path = folder / tag[:2] / (tag + ".json")
    if path.exists():
        record = read(path)
        if record["digest"] != key([tag, record["value"]]):
            raise ValueError(f"缓存损坏 {path}")
        return record["value"], tag, True
    value = compute()
    save(path, {"digest": key([tag, value]), "value": value})
    return value, tag, False
