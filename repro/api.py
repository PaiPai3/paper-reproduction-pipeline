"""OpenAI 兼容的聊天接口。只访问明确配置的 HTTPS 主机，不跟随重定向。"""
import http.client
import json
import os
import re
from urllib.parse import urlsplit

from .store import key


def endpoint():
    raw = os.environ.get("REPRO_API_BASE", "").rstrip("/")
    parts = urlsplit(raw)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.query or parts.fragment or not parts.path.endswith("/v1")):
        raise ValueError("请配置不带认证信息的 HTTPS REPRO_API_BASE，路径以 /v1 结尾")
    return raw


def request(route, payload=None):
    token = os.environ.get("REPRO_API_KEY")
    if not token:
        raise ValueError("缺少 REPRO_API_KEY")
    if route not in ("/models", "/chat/completions"):
        raise ValueError("未知 API 路由")
    parts = urlsplit(endpoint())
    client = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=85)
    try:
        body = json.dumps(payload).encode() if payload is not None else None
        client.request("POST" if body else "GET", parts.path+route, body,
                       {"Authorization": "Bearer "+token, "Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"API 请求失败，HTTP {response.status}")
        return json.loads(response.read(4_000_000))
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError("API 连接或响应格式异常 " + type(exc).__name__) from None
    finally:
        client.close()


def models():
    return sorted({m["id"] for m in request("/models")["data"]
                   if re.fullmatch(r"[\w./:-]{1,150}", m["id"])})


def parse_reply(data, model):
    choices = data.get("choices") or []
    if data.get("model") != model or len(choices) != 1:
        raise ValueError("API 返回的模型或候选数量不符")
    choice = choices[0]
    text = choice["message"].get("content")
    finish = choice.get("finish_reason")
    if not isinstance(text, str) or not text.strip() or finish not in ("stop", "length"):
        raise ValueError("API 返回空白或非正常结束，保留为调用失败")
    usage = data.get("usage") or {}
    prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if not all(type(n) == int and n >= 0 for n in (prompt, output)):
        raise ValueError("API 缺少实际 token 用量")
    return dict(response=text.strip(), input_tokens=prompt, output_tokens=output,
                returned_model=model, finish_reason=finish, reasoning_tokens=usage.get("reasoning_tokens"))


class Chat:
    def __init__(self, name, backend):
        self.which, self.model = name, backend["name"]
        if backend["endpoint_digest"] != key(endpoint()):
            raise ValueError("API 端点变更")

    def generate(self, conversations, limit):
        traces = []
        for messages in conversations:
            payload = dict(model=self.model, messages=messages, max_tokens=limit, temperature=0,
                           stream=False, chat_template_kwargs={"enable_thinking": False},
                           thinking={"type": "disabled"})
            traces.append(parse_reply(request("/chat/completions", payload), self.model))
        return traces


if __name__ == "__main__":
    print("\n".join(models()))
