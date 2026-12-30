"""工作台数据与上游项目分开存储。只在本地保存任务及非敏感配置。"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from uuid import uuid4

from repro.store import ROOT
from repro.registry import catalog

DATA = ROOT / ".local" / "workbench"
BUILTIN = {"howmany": "迭代自修复", "thinkless": "Direct / CoT", "storycoder": "叙事改写",
           "mavencoder": "Easy 规划", "solidcoder": "边界规划"}

def now():
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, folder=DATA):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "jobs.sqlite3"
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS papers(id TEXT PRIMARY KEY, data TEXT);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, status TEXT, data TEXT, stamp TEXT);
            CREATE TABLE IF NOT EXISTS config(id TEXT PRIMARY KEY, data TEXT);
            """)
            for k, v in catalog().items():
                p = v["paper"]
                c.execute("INSERT OR IGNORE INTO papers VALUES(?,?)", (k,json.dumps(dict(
                    p, builtin=BUILTIN.get(k), url="https://arxiv.org/abs/"+p["arxiv"] if p.get("arxiv")
                    else "https://doi.org/"+p["doi"] if p.get("doi") else p["repository"]))))
            for path in (ROOT/"reports").glob("*.json"):
                row = json.loads(path.read_bytes())
                c.execute("INSERT OR IGNORE INTO jobs VALUES(?,?,?,?)",
                          (row["id"], "done", json.dumps(row), row["created"]))

    def recover(self):
        with self.db() as c:
            c.execute("UPDATE jobs SET status='interrupted' WHERE status='running'")

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=15)
        try:
            with c:
                yield c
        finally:
            c.close()

    def papers(self):
        with self.db() as c:
            return [json.loads(x) for x, in c.execute("SELECT data FROM papers ORDER BY rowid DESC")]

    def paper(self, pid):
        for p in self.papers():
            if p["id"] == pid:
                return p
        raise ValueError("未找到论文")

    def add(self, p):
        from .search import clean, matches
        p = clean(p)
        for item in self.papers():
            if matches(item, p):
                return item
        p["id"] = "paper_"+uuid4().hex[:12]
        self.update(p)
        return p

    def update(self, p):
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO papers VALUES(?,?)", (p["id"], json.dumps(p)))

    def jobs(self):
        with self.db() as c:
            return [dict(json.loads(obj), status=state) for state,obj in c.execute(
                "SELECT status,data FROM jobs ORDER BY stamp DESC, rowid DESC")]

    def queue(self, config):
        return self.batch([config])[0]

    def batch(self, configs):
        jobs = [dict(id=uuid4().hex[:12],created=now(),config=cfg,progress=0) for cfg in configs]
        with self.db() as c:
            c.executemany("INSERT INTO jobs VALUES(?,?,?,?)",
                          [(j["id"],"queued",json.dumps(j),j["created"]) for j in jobs])
        return jobs

    def change(self, jid, states, new, **extra):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT status,data FROM jobs WHERE id=?", (jid,)).fetchone()
            if not row or row[0] not in states:
                return False
            c.execute("UPDATE jobs SET status=?,data=? WHERE id=?",
                      (new,json.dumps(dict(json.loads(row[1]),**extra)),jid))
            return True

    def settings(self):
        with self.db() as c:
            return {k:json.loads(v) for k,v in c.execute("SELECT id,data FROM config")}

    def save_config(self, role, public):
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO config VALUES(?,?)",(role,json.dumps(public)))
