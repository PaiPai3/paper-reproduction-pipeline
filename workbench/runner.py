"""单写者任务队列。固定数据和适配器版本，独立隔离评分，按题记录调用。"""
import logging
import re
import time
from functools import partial

from repro import howmany_review as repair
from repro.prompt_catalog import module_for
from repro.prompt_text import python_block
from repro.report import analyze
from repro.store import key, save
from study import plus
from study.data import human
from study.evaluate import execute, IMAGE
from study.public_audit import validate
from . import agent
from .providers import chat
from .storage import now

ARM = ["direct","method"]


def configure(paper, raw, services):
    mode = raw["mode"]
    if mode not in ("builtin","agent") or not paper.get("repository"):
        raise ValueError("需要已关联仓库的论文")
    if mode=="builtin" and not paper.get("builtin"):
        raise ValueError("尚无内置适配器，请先生成并确认草案")
    draft = None
    if mode=="agent":
        draft = paper.get("approved")
        if not draft:
            raise ValueError("请先审核适配器")
        agent.validate(draft["plan"])
    if raw["benchmark"] not in ("HumanEval","HumanEval+") or raw["harness"] not in ("WSL Docker","Docker"):
        raise ValueError("不支持的基准或运行环境")
    models = raw["models"]
    if (not isinstance(models,list) or len(models)!=2 or len(set(models))!=2
            or not all(re.fullmatch(r"[\w./:-]{1,140}",s) for s in models)):
        raise ValueError("请指定两个不同的模型 ID")
    ids = raw["tasks"]
    if (not isinstance(ids,list) or not 1<=len(ids)<=164 or any(type(i)!=int or not 0<=i<164 for i in ids)
            or len(ids)!=len(set(ids))):
        raise ValueError("题号须为 0 至 163 的不重复整数")
    if raw["resource"] not in ("inference","cloud"):
        raise ValueError("请选择推理资源")
    base = services.get(raw["resource"])[0]["base"]
    opts = {}
    for k, allowed in dict(cpu=(1,2,4),memory=(512,768,1024,2048,4096),timeout=range(1,31),
                           limit=range(64,4097),budget=range(4,5001)).items():
        if type(raw[k])!=int or raw[k] not in allowed:
            raise ValueError("参数范围错误 "+k)
        opts[k] = raw[k]
    if opts["budget"]<len(ids)*4:
        raise ValueError("调用上限不足以执行两种模型的基本对照")
    return dict(paper=paper["id"],title=paper["title"],mode=mode,models=models,tasks=ids,draft=draft,
                commit=draft["commit"] if draft else paper["commit"],resource=raw["resource"],
                endpoint=key(base),benchmark=raw["benchmark"],harness=raw["harness"],**opts)


def program(case, code, extended):
    candidate = case["prompt"]+code
    if extended is None:
        source = candidate+"\n"+case["test"]+"\ncheck("+case["entry_point"]+")"
        return "exec("+repr(source)+", {})"
    if extended["entry_point"]!=case["entry_point"]:
        raise ValueError("增强测试函数不匹配")
    fields = dict(candidate=candidate,reference=extended["prompt"]+extended["canonical_solution"],
                  entry=case["entry_point"],tol=extended["atol"],base=extended["base_input"],
                  extra=extended["plus_input"])
    return "".join(f"{k} = {v!r}\n" for k,v in fields.items()) + plus.CHECK


def solutions(cfg, task, ask, sandbox):
    if cfg["mode"]=="agent":
        direct = ask(agent.messages("Return a complete Python function only.\n{task}",task,""),cfg["limit"])
        prev = ""
        for stage in cfg["draft"]["plan"]["stages"]:
            prev = ask(agent.messages(stage,task,prev),cfg["limit"])
        return [python_block(direct),python_block(prev)]
    if cfg["paper"]=="howmany":
        initial = ask(repair.start(task),256)
        def correct(indices, messages, limit, step):
            return [ask(m,limit) for m in messages]
        revised,_ = repair.revise([task],[initial],correct,executor=sandbox)
        return [repair.extract(text,task) for text in (initial,revised[0])]
    adapter = module_for(cfg["paper"])
    codes = []
    for arm in adapter.ARMS:
        history = []
        for limit in adapter.limits(arm):
            history.append(ask(adapter.messages(task,arm,history),limit))
        codes.append(adapter.extract(history[-1],task))
    return codes


class Cancelled(Exception):
    pass


def run(job, store, services):
    cfg,jid = job["config"],job["id"]
    started = time.monotonic()
    service = services.get(cfg["resource"])
    if key(service[0]["base"])!=cfg["endpoint"]:
        raise ValueError("服务已改变，请重新提交配置")
    pool = human()
    cases = [pool[i] for i in cfg["tasks"]]
    if cfg["mode"]=="builtin":
        adapter = repair if cfg["paper"]=="howmany" else module_for(cfg["paper"])
        if adapter.COMMIT != cfg["commit"]:
            raise ValueError("作者代码版本发生变化")
        adapter.validate_sources()
    extended = plus.cases() if cfg["benchmark"]=="HumanEval+" else None
    sandbox = partial(execute,cpu=cfg["cpu"],memory=cfg["memory"],native=cfg["harness"]=="Docker")
    def suite(case,code):
        return program(case,code,None if extended is None else extended[int(case["task_id"].split("/")[1])])
    controls = []
    for case in cases:
        controls.extend([suite(case,case["canonical_solution"]),suite(case,"\n    raise NotImplementedError")])
    verdicts = sandbox(controls,cfg["timeout"])
    if any(ok!="pass" or "NotImplementedError" not in fail for ok,fail in zip(verdicts[::2],verdicts[1::2])):
        raise ValueError("评分器正负对照失败，未调用推理接口")
    if cfg["paper"]=="howmany" and cfg["mode"]=="builtin":
        bad = [k for k,r in validate(cases,executor=sandbox)["outcomes"].items() if r!="pass"]
        if bad:
            raise ValueError("示例不适合公开反馈 "+", ".join(bad))
    traces, rows = [],[]
    def progress():
        if not store.change(jid,["running"],"running",progress=int(100*len(rows)/(4*len(cases))),
                            calls=len(traces),phase=phase):
            raise Cancelled()
    for model in cfg["models"]:
        for case in cases:
            tid = case["task_id"]
            phase = model+" · "+tid
            progress()
            task = {k:case[k] for k in ("prompt","entry_point","task_id")}
            def ask(messages,limit):
                progress()
                if len(traces)>=cfg["budget"]:
                    raise ValueError("达到调用上限，未发布不完整对照")
                response = chat(service,model,messages,min(limit,cfg["limit"]))
                traces.append(dict(response,task=tid,model=model,messages=messages))
                save(store.path.parent/"traces"/jid/f"{len(traces):04}.json",traces[-1])
                return response["response"]
            codes = solutions(cfg,task,ask,sandbox)
            statuses = sandbox([suite(case,c) for c in codes],cfg["timeout"])
            for arm,out,code in zip(ARM,statuses,codes,strict=True):
                rows.append(dict(task=tid,model=model,arm=arm,repeat=0,score=int(out=="pass"),
                                 status=out,code_digest=key(code)))
    analysis = analyze(dict(arms=ARM,models=cfg["models"],repeats=1),[c["task_id"] for c in cases],rows)
    if analysis["missing"]:
        raise ValueError("四格未完整配对")
    return dict(rows=rows,scores=[analysis["models"][m] for m in cfg["models"]],n=analysis["n"],
                change_pp=analysis["change_pp"],calls=len(traces),image=IMAGE,dataset=key(cases),
                tokens=sum(r["output_tokens"] for r in traces),seconds=round(time.monotonic()-started,1))


def worker(store, services, stop):
    while not stop.wait(.75):
        item = next((j for j in reversed(store.jobs()) if j["status"]=="queued"),None)
        if not item or not store.change(item["id"],["queued"],"running",phase="校验题目与评分器"):
            continue
        jid = item["id"]
        try:
            result = run(item,store,services)
            store.change(jid,["running"],"done",result=result,progress=100,finished=now(),
                         phase="已完成",calls=result["calls"])
            logging.info("Worker finished %s",jid)
        except Cancelled:
            continue
        except Exception as exc:
            logging.warning("Failed %s %s",jid,type(exc).__name__)
            error = str(exc) if isinstance(exc, ValueError) else "检查所需 Git 提交、容器与 API 连接 · "+type(exc).__name__
            store.change(jid,["running"],"failed",error=error[:500],finished=now())
