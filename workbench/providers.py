"""服务配置按用途隔离。进程内持有凭据，存储层只接收白名单字段。"""
import http.client
import json
import os
import re
import threading
from urllib.parse import urlsplit
from repro.api import parse_reply


def base_url(text):
    text = text.strip().rstrip("/")
    u = urlsplit(text)
    if (u.scheme != "https" or not u.hostname or u.username is not None or u.query or u.fragment
            or "\\" in text or not re.fullmatch(r"[/a-zA-Z0-9_.-]*", u.path)):
        raise ValueError("请使用不含密钥、参数或账号的 HTTPS 地址")
    return text


def fetch(url, token="", body=None, timeout=25, raw=False):
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname or u.username is not None:
        raise ValueError("只支持 HTTPS")
    conn = http.client.HTTPSConnection(u.hostname, u.port, timeout=timeout)
    headers = {"User-Agent":"PaperReproductionPipeline/1.0", "Accept":"application/json"}
    if token:
        headers["Authorization"] = "Bearer "+token
    if body is not None:
        headers["Content-Type"] = "application/json"
    try:
        conn.request("POST" if body is not None else "GET", u.path+("?"+u.query if u.query else ""),
                     json.dumps(body).encode() if body is not None else None, headers)
        r = conn.getresponse()
        if r.status != 200:
            raise ValueError(f"远程服务返回 HTTP {r.status}")
        data = r.read(4_000_001)
        if len(data)>4_000_000:
            raise ValueError("响应过大")
        return data.decode("utf8") if raw else json.loads(data)
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("服务不可达或格式异常，请检查网络、接口与模型配置") from None
    finally:
        conn.close()


class Services:
    def __init__(self, store):
        self.store = store
        self.lock = threading.RLock()
        self.settings = {"search": dict(base="https://api.crossref.org", model="crossref"),
                         "agent": dict(base="", model=""), "inference": dict(base="", model=""),
                         "cloud": dict(base="",model="")}
        self.settings.update(store.settings())
        self.keys = {}
        for name in ("inference", "agent", "search", "cloud"):
            prefix = "REPRO_" + ("" if name=="inference" else name.upper()+"_") + "API_"
            if os.getenv(prefix+"BASE"):
                self.settings[name] = dict(base=base_url(os.environ[prefix+"BASE"]),
                                           model=os.getenv(prefix+"MODEL",""))
                self.keys[name] = os.getenv(prefix+"KEY","")

    def public(self):
        with self.lock:
            return {n:dict(v, connected=bool(self.keys.get(n))) for n,v in self.settings.items()}

    def configure(self, data):
        role = data["role"]
        with self.lock:
            if role not in self.settings:
                raise ValueError("未知服务")
            current = self.settings[role]
            base = base_url(data["base"])
            model = data["model"].strip()
            if role=="search" and model not in ("openalex","crossref"):
                raise ValueError("检索引擎不支持")
            if role!="search" and not re.fullmatch(r"[\w./:-]{0,140}", model):
                raise ValueError("模型 ID 不合法")
            token = data.get("secret","").strip()
            if not token and not data.get("clear") and base == current["base"]:
                token = self.keys.get(role,"")
            values = dict(base=base,model=model)
            self.store.save_config(role, values)
            self.keys[role], self.settings[role] = token, values
            return self.public()

    def get(self, role):
        with self.lock:
            cfg, token = self.settings[role], self.keys.get(role,"")
            if not cfg["base"] or (not token and role!="search"):
                raise ValueError("请先配置相应服务的地址和密钥")
            return cfg.copy(),token

    def models(self, role):
        cfg, token = self.get(role)
        return sorted({m["id"] for m in fetch(cfg["base"]+"/models",token)["data"]
                       if re.fullmatch(r"[\w./:-]{1,140}",m["id"])})


def chat(service, model, messages, limit, timeout=90, strict=True):
    cfg, token = service
    body = dict(model=model, messages=messages, stream=False, temperature=0, max_tokens=limit)
    if strict or model.lower().startswith(("qwen", "deepseek")):
        body.update(chat_template_kwargs={"enable_thinking":False}, thinking={"type":"disabled"})
    result = fetch(cfg["base"]+"/chat/completions",token,body,timeout)
    if strict:
        return parse_reply(result, model)
    return result["choices"][0]["message"]["content"]
