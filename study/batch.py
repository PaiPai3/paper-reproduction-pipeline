"""分组贪心推理。仅向模型传入可见提示。需要本机离线 CUDA 环境。"""
import hashlib
import json
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler

from .data import ROOT, DATA

DATA.mkdir(parents=True, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    handlers=[RotatingFileHandler(DATA / "generate.log", maxBytes=10_000_000, backupCount=3, encoding="utf8")])


class Batch:
    def __init__(self, which):
        self.which = which
        self.model = None

    def load(self):
        sys.path.insert(0, str(ROOT.parent / "DyCoder复现/core"))
        from lab import offline
        folder = offline(self.which)
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(folder, local_files_only=True, padding_side="left")
        self.model = AutoModelForCausalLM.from_pretrained(
            folder, torch_dtype=torch.bfloat16, use_safetensors=True, local_files_only=True).cuda().eval()

    def generate(self, conversations, limit):
        if self.model is None:
            self.load()
        tok = self.tok
        rendered = [tok.apply_chat_template(c, tokenize=False, enable_thinking=False,
                                             add_generation_prompt=True) for c in conversations]
        with self.torch.inference_mode():
            # [batch, text] -> input_ids 和 attention_mask 各 [batch, padded_input_tokens]，左侧补齐
            batch = tok(rendered, add_special_tokens=False, padding=True, return_tensors="pt")
            # [batch, padded_input_tokens] -> [batch, padded_input_tokens]，迁移到 GPU
            batch = batch.to("cuda")
            # [batch, padded_input_tokens] -> [batch] -> list[int]
            sizes = batch.attention_mask.sum(dim=1).tolist()
            # [batch, padded_input_tokens] -> [batch, padded_input_tokens + generated_tokens]
            output = self.model.generate(**batch, do_sample=False, max_new_tokens=limit,
                                         top_p=None, top_k=None, temperature=None, pad_token_id=tok.pad_token_id)
            # [batch, padded_input_tokens + generated_tokens] -> [batch, generated_tokens] -> list[list[int]]
            generated = output[:, batch.input_ids.shape[1]:].tolist()
        result = []
        for tokens, n in zip(generated, sizes):
            if tok.eos_token_id in tokens:
                tokens = tokens[:tokens.index(tok.eos_token_id)+1]
            result.append(dict(response=tok.decode(tokens, skip_special_tokens=True).strip(),
                               input_tokens=n, output_tokens=len(tokens)))
        return result

    def stage(self, name, requests, limit):
        folder = DATA / self.which / name
        folder.mkdir(exist_ok=True, parents=True)
        output = {}
        ids = sorted(requests)
        for j in range(0, len(ids), 4):
            keys = ids[j:j+4]
            messages = [requests[k] for k in keys]
            config = dict(model=self.which, limit=limit, keys=keys, messages=messages, greedy=True)
            digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
            path = folder / (digest + ".json")
            if path.exists():
                data = json.loads(path.read_bytes())
                if data["config"] != config:
                    raise ValueError("同名提示不一致")
            else:
                start = time.monotonic()
                traces = self.generate(messages, limit)
                data = dict(config=config, traces=traces)
                tmp = path.with_suffix(".partial")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
                os.replace(tmp, path)
                logging.info("%s %s %s %.1fs", self.which, name, keys, time.monotonic() - start)
                print(self.which, name, keys, flush=True)
            if len(data["traces"]) != len(keys):
                raise ValueError("生成条数不符")
            output.update(zip(keys, data["traces"]))
        return output


def save_candidates(which, label, records):
    path = DATA / which / (label + ".json")
    raw = json.dumps(records, ensure_ascii=False, sort_keys=True).encode()
    if path.exists() and path.read_bytes() != raw:
        raise ValueError("结果与已冻结的运行不同")
    if not path.exists():
        path.write_bytes(raw)
