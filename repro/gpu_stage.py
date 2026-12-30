"""独立推理环境里的单模型批次。只接收公开输入，逐单元提交成功结果。"""
import json
import logging
import random
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

from .store import DY, key, save


class TracedModel:
    def __init__(self, model, tokenizer):
        self.model = model
        self.device = model.device
        self.tokenizer = tokenizer
        self.calls = []

    def generate(self, **kwargs):
        # [batch, input_length] -> [batch * n_samples, input_length + generated_length]
        output = self.model.generate(**kwargs)
        # [batch, input_length] -> int
        size = kwargs["input_ids"].shape[-1]
        # [batch, input_length] -> list[list[int]]
        prompt = kwargs["input_ids"].tolist()
        # [batch * n_samples, input_length + generated_length] -> [batch * n_samples, generated_length] -> list[list[int]]
        tokens = output[:, size:].tolist()
        self.calls.append(dict(input_hash=key(prompt), input_tokens=size, output_tokens=sum(map(len, tokens)),
                               responses=self.tokenizer.batch_decode(tokens, skip_special_tokens=True),
                               settings={k: kwargs[k] for k in ("max_new_tokens", "temperature", "top_p",
                                         "do_sample", "num_return_sequences") if k in kwargs}))
        return output


def load(which):
    if which not in ("coder", "qwen3"):
        raise ValueError("未登记的本机权重")
    sys.path.insert(0, str(DY / "core"))
    from lab import offline
    folder = offline(which)
    import torch
    import transformers
    tokenizer = transformers.AutoTokenizer.from_pretrained(folder, local_files_only=True)
    model = transformers.AutoModelForCausalLM.from_pretrained(
        folder, torch_dtype=torch.bfloat16, use_safetensors=True, local_files_only=True).cuda().eval()
    if which == "qwen3":
        from functools import partial
        tokenizer.apply_chat_template = partial(tokenizer.apply_chat_template, enable_thinking=False)
    info = dict(python=sys.version.split()[0], torch=str(torch.__version__), transformers=transformers.__version__,
                cuda=torch.version.cuda, device=torch.cuda.get_device_name(), dtype="bfloat16", thinking=False)
    return torch, TracedModel(model, tokenizer), tokenizer, info


def execute(handle):
    batch = json.load(sys.stdin)
    folder = Path(batch["folder"])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        RotatingFileHandler(folder / "worker.log", maxBytes=10_000_000, backupCount=3, encoding="utf8")])
    torch, model, tokenizer, info = load(batch["model"])
    for item in batch["jobs"]:
        job = item["job"]
        if key(job) != item["tag"] or job["model"] != batch["model"]:
            raise ValueError("工作单元摘要或模型不匹配")
        tmp = folder / "raw" / uuid4().hex
        tmp.mkdir(parents=True)
        start = time.monotonic()
        model.calls.clear()
        random.seed(job["seed"])
        torch.manual_seed(job["seed"])
        with torch.inference_mode():
            value = handle(job, tmp, torch, model, tokenizer)
        value.update(calls=model.calls, environment=info, seconds=time.monotonic()-start,
                     raw=tmp.relative_to(folder).as_posix())
        tag = item["tag"]
        save(folder / "entries" / (tag + ".json"), dict(job=job, value=value, digest=key([tag, value])))
        print(batch["model"], job["arm"], job["task"]["task_id"], len(model.calls), "calls", flush=True)
