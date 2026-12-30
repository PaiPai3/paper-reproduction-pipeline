"""模型只在第一次实际请求时加载，每次只驻留一款。"""
import json
import os
import queue
import subprocess
import threading
from pathlib import Path

from .store import DY, check


class LocalQwen:
    def __init__(self, name, info):
        if name not in ("coder", "qwen3"):
            raise ValueError("本机暂未配置该权重")
        self.name = name
        self.python = os.environ.get("REPRO_PYTHON", "D:/Develop/anaconda3/envs/patchcore/python.exe")
        manifest = "ms.json" if name == "coder" else "core/qwen3.json"
        if info["manifest"] != manifest:
            raise ValueError("模型清单不匹配")
        check(DY / manifest, info["sha256"])
        self.process = None

    def start(self):
        worker = Path(__file__).with_name("worker.py")
        env = dict(os.environ, DY_TRIAL="trial1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        self.process = subprocess.Popen(
            [self.python, "-B", "-X", "utf8", str(worker), self.name],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8",
            env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = self.process.stdout
        inbox = self.inbox = queue.Queue()

        def receive():
            try:
                for line in output:
                    inbox.put(line)
            finally:
                inbox.put(None)

        self.reader = threading.Thread(target=receive, daemon=True)
        self.reader.start()

    def request(self, **inputs):
        if self.process is None:
            self.start()
        try:
            self.process.stdin.write(json.dumps(inputs) + "\n")
            self.process.stdin.flush()
            reply = self.inbox.get(timeout=180)
            if not reply:
                raise RuntimeError(f"推理进程退出 {self.name}，检查 CUDA 与本地依赖")
            return json.loads(reply)
        except (queue.Empty, BrokenPipeError) as error:
            raise RuntimeError("模型调用超时或连接中断") from error

    def close(self):
        if self.process is None:
            return
        proc, self.process = self.process, None
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        self.reader.join(timeout=2)
        proc.stdout.close()
