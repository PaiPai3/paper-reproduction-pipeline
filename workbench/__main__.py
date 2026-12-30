"""仅监听回环地址，不允许跨来源请求或任意路径访问。"""
import argparse
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import agent, runner, search
from .providers import Services
from .storage import Store, DATA

STATIC = Path(__file__).parent/"static"


class App:
    def __init__(self,store):
        self.store, self.services = store, Services(store)

    def api(self, path, body):
        store, services = self.store,self.services
        if path=="state":
            return dict(papers=store.papers(),jobs=store.jobs(),services=services.public())
        if path=="search":
            return search.search(body["query"],store.papers(),services)
        if path=="add":
            return store.add(body)
        if path=="link":
            p = store.paper(body["id"])
            if p.get("commit"):
                raise ValueError("已锁定仓库，不允许替换")
            p["repository"] = search.clean(dict(p,repository=body["repo"]))["repository"]
            p.pop("draft",None)
            p.pop("approved",None)
            store.update(p)
            return p
        if path=="settings":
            return services.configure(body)
        if path=="models":
            return services.models(body["role"])
        if path=="draft":
            p = store.paper(body["id"])
            draft = agent.propose(p,services,body["notes"])
            current = store.paper(p["id"])
            if current["repository"]!=p["repository"]:
                raise ValueError("仓库已更新，请重新生成")
            current["draft"] = draft
            store.update(current)
            return draft
        if path=="approve":
            p = store.paper(body["id"])
            if not p.get("draft") or body["proof"]!=p["draft"]["evidence_digest"]:
                raise ValueError("草案有变化，请刷新")
            p["approved"] = dict(p["draft"],plan=agent.validate(body["plan"]))
            store.update(p)
            return p
        if path=="queue":
            return store.queue(runner.configure(store.paper(body["paper"]),body,services))
        if path=="batch":
            others = body["additional"]
            if not isinstance(others,list) or len(others)>30 or len(set(others+[body["paper"]]))!=len(others)+1:
                raise ValueError("请检查批量选择的论文，不能重复")
            configs = [runner.configure(store.paper(body["paper"]),body,services)]
            for pid in others:
                p = store.paper(pid)
                mode = "builtin" if p.get("builtin") else "agent"
                configs.append(runner.configure(p,dict(body,mode=mode),services))
            return store.batch(configs)
        if path=="cancel":
            if not store.change(body["id"],["queued","running"],"cancelled",phase="已取消"):
                raise ValueError("该任务已结束")
            return True
        if path=="retry":
            item = next((j for j in store.jobs() if j["id"]==body["id"]),None)
            if not item or item["status"] not in ("interrupted","failed","cancelled"):
                raise ValueError("此任务无法重试")
            return store.queue(item["config"])
        raise ValueError("未识别的操作")


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def allowed(self):
        host = self.headers.get("Host")
        return host in ("127.0.0.1:"+str(self.server.server_port),"localhost:"+str(self.server.server_port))

    def send(self, data, kind="application/json", status=200):
        if kind=="application/json":
            data=json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        asset = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                 "/style.css":("style.css","text/css")}.get(self.path)
        if not asset:
            return self.send_error(404)
        self.send((STATIC/asset[0]).read_bytes(),asset[1])

    def do_POST(self):
        if (not self.allowed() or self.headers.get("X-Workbench")!="1"
                or self.headers.get("Origin")!="http://"+self.headers["Host"]
                or not self.path.startswith("/api/")):
            return self.send_error(403)
        try:
            length = int(self.headers["Content-Length"])
            if not 0<length<64000:
                raise ValueError("请求太长")
            body=json.loads(self.rfile.read(length))
            result=self.server.app.api(self.path[5:],body)
            self.send(dict(result=result))
        except Exception as exc:
            logging.warning("API request failed %s",type(exc).__name__)
            msg=str(exc)[:480] if isinstance(exc,ValueError) else "检查输入格式、接口及仓库资源 · "+type(exc).__name__
            self.send(dict(error=msg),status=400)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    options=parser.parse_args()
    app=App(Store())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[RotatingFileHandler(DATA/"web.log",maxBytes=10_000_000,
                                                      backupCount=3,encoding="utf8")])
    server=ThreadingHTTPServer(("127.0.0.1",options.port),Handler)
    server.app=app
    app.store.recover()
    stop=threading.Event()
    threading.Thread(target=runner.worker,args=(app.store,app.services,stop),daemon=True).start()
    print(f"http://127.0.0.1:{server.server_port}",flush=True)
    try:
        server.serve_forever()
    finally:
        stop.set()
        server.server_close()


if __name__=="__main__":
    main()
