"use strict";
const $ = (id) => document.getElementById(id),
  h = (v) =>
    String(v ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const icons = {
  home: "M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z",
  library: "M4 4h4v16H4z M10 4h4v16h-4z M16 5l4-1 3 15-4 1z",
  agent:
    "M12 3v4 M5 7h14a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9a2 2 0 012-2 M8 12v2 M16 12v2 M9 17h6 M1 12h2 M21 12h2",
  experiment: "M9 3h6 M10 3v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3 M7 15h10",
  settings:
    "M3 6h5m4 0h9M3 12h11m4 0h3M3 18h5m4 0h9 M8 4h4v4H8z M14 10h4v4h-4z M8 16h4v4H8z",
  plus: "M12 5v14M5 12h14",
  done: "M21 12a9 9 0 11-9-9 9 9 0 019 9M8 12l3 3 5-6",
  time: "M21 12a9 9 0 11-9-9 9 9 0 019 9M12 6v6l4 2",
  chart: "M4 4v16h17M9 16v-4m5 4V6m5 10V9",
  search: "M15 15l6 6M17 10a7 7 0 11-7-7 7 7 0 017 7",
};
const icon = (id, size = 18) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[id]}"/></svg>`;
const pages = {
  home: "实验总览",
  library: "论文库",
  agent: "适配器 Agent",
  experiment: "实验配置",
  settings: "API 配置",
};
const labels = {
  done: "已完成",
  running: "运行中",
  queued: "排队中",
  failed: "失败",
  cancelled: "已取消",
  interrupted: "中断",
};
const roles = {
  inference: "实验推理",
  agent: "适配器 Agent",
  search: "论文搜索",
  cloud: "云端推理资源",
};
const btn = (label, action, id = "", cls = "") =>
  `<button type="button" class="${cls}" data-action="${action}" data-id="${h(id)}">${label}</button>`;
let data,
  route = "home",
  filter = "all",
  selected = "",
  results = [],
  models = [],
  timer,
  searchText = "",
  chartId = "";
const paper = (id) => data.papers.find((p) => p.id === id);
const job = (id) => data.jobs.find((j) => j.id === id);
const short = (title) => title.split(":")[0];
const opts = (arr, current) =>
  arr
    .map((x) => {
      const [a, b] = Array.isArray(x) ? x : [x, x];
      return `<option value="${h(a)}" ${a == current ? "selected" : ""}>${h(b)}</option>`;
    })
    .join("");
const sign = (v) =>
  `<span class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${v > 0 ? "+" : ""}${Number(v.toFixed(2))}</span>`;
const state = (s) =>
  `<span class="chip ${s === "done" ? "" : s === "failed" ? "red" : s === "running" ? "blue" : "gray"}">${labels[s]}</span>`;
const title = (name, hint, actions = "") =>
  `<div class="pagehead"><div><h1>${name}</h1><p>${hint}</p></div><div class="actions">${actions}</div></div>`;
function toast(msg) {
  $("toast").textContent = msg;
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").textContent = ""), 5500);
}
async function api(path, body = {}) {
  const r = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Workbench": "1" },
    body: JSON.stringify(body),
  });
  const x = await r.json();
  if (!r.ok) throw Error(x.error || "请求失败");
  return x.result;
}
function nav() {
  $("nav").innerHTML = Object.entries(pages)
    .map(
      ([k, v]) =>
        `<a href="#${k}" class="${route === k ? "active" : ""}">${icon(k)}${v}${k === "library" ? `<span>${data.papers.length}</span>` : ""}</a>`,
    )
    .join("");
  $("crumb").textContent = pages[route];
  $("online").innerHTML =
    `<span class="dot"></span>服务在线 · ${data.jobs.filter((j) => j.status === "running").length} 个运行中`;
}
function plot(j) {
  const scores = j.result.scores;
  return `<div class="chart">${scores.map((s, i) => `<div class="chartrow"><div class="charttitle"><b>${h(j.config.models[i])}</b><small>方法增益 ${sign(s.gain_pp)} 个百分点</small></div><div class="bars">${[s.baseline_pct, s.method_pct].map((v) => `<div class="track"><i style="width:${Number(v)}%"></i></div>`).join("")}</div><div class="number">${+s.baseline_pct.toFixed(2)}%<b>${+s.method_pct.toFixed(2)}%</b></div></div>`).join("")}</div>`;
}
function diffs(j) {
  const [a, b] = j.result.scores;
  return `<div class="hint">换模基线变化 ${sign(b.baseline_pct - a.baseline_pct)}　·　新基线减旧方法 ${sign(b.baseline_pct - a.method_pct)}　·　方法增益变化 ${sign(j.result.change_pp)}　（百分点）</div>`;
}
function dashboard() {
  const done = data.jobs.filter((j) => j.status === "done"),
    active = data.jobs.filter((j) => ["running", "queued"].includes(j.status));
  const shown = data.jobs.filter(
    (j) =>
      filter === "all" ||
      (filter === "active"
        ? active.includes(j)
        : filter === "done"
          ? j.status === "done"
          : !active.includes(j) && j.status !== "done"),
  );
  const j = done.find((j) => j.id === chartId) || done[0];
  const stats = [
    ["library", "论文总数", data.papers.length, ""],
    ["time", "队列任务", active.length, "gold"],
    ["done", "完成实验", done.length, "blue"],
    ["chart", "配对题次", done.reduce((s, x) => s + x.result.n, 0), "sky"],
  ];
  return (
    title(
      "实验总览",
      "追踪批量复现进度，比较模型升级与方法改进的收益。",
      btn(icon("plus") + "新建实验", "experiment", "", "primary"),
    ) +
    `<div class="stats">${stats.map(([i, k, n, c]) => `<div class="card metric"><span class="symbol ${c}">${icon(i, 22)}</span><div><small>${k}</small><strong>${n}</strong></div></div>`).join("")}</div>
 ${
   j
     ? `<section class="card mb"><div class="cardhead"><div><h2>通过率对比</h2><p>${h(j.config.benchmark)} · ${j.result.n} 题 · 探索性实验</p></div><div class="legend"><span>直接生成</span><span>应用方法</span></div><select id="plotSelect" aria-label="选择图表实验" style="max-width:270px;margin:0">${opts(
         done.map((x) => [
           x.id,
           short(x.config.title) +
             " · " +
             x.result.n +
             " 题 · " +
             x.id.slice(0, 4),
         ]),
         j.id,
       )}</select></div>${plot(j)}${diffs(j)}</section>`
     : ""
 }
 <section class="card tablecard"><div class="cardhead"><h2>实验队列</h2><div class="tabs">${Object.entries(
   { all: "全部", active: "进行中", done: "已完成", other: "其他" },
 )
   .map(([k, v]) => btn(v, "filter", k, k === filter ? "selected" : ""))
   .join("")}</div></div>
 <div class="scroll"><table><thead><tr><th>论文 / 基准</th><th>对照模型</th><th>状态</th><th>增益变化</th><th>创建时间</th><th>操作</th></tr></thead>
 <tbody>${shown
   .map(
     (
       x,
     ) => `<tr><td><b>${h(short(x.config.title))}</b><small>${h(x.config.benchmark)} · ${x.config.tasks.length} 题 · ${x.source || "Web"}</small></td>
 <td>${h(x.config.models[0])}<small>→ ${h(x.config.models[1])}</small></td><td>${state(x.status)}${x.status === "running" ? `<small>${x.progress}% · ${x.calls || 0} 次调用</small><progress class="progress" max="100" value="${x.progress}"></progress>` : ""}</td>
 <td class="tight">${x.result ? sign(x.result.change_pp) + " pp" : "—"}</td><td class="tight">${h(x.created.slice(5, 16).replace("T", " "))}</td><td>${btn("详情 →", "detail", x.id, "link")}</td></tr>`,
   )
   .join(
     "",
   )}</tbody></table></div>${shown.length ? "" : '<div class="empty">当前没有符合条件的实验</div>'}</section>`
  );
}
function detail(j) {
  const c = j.config,
    r = j.result;
  $("modal").innerHTML =
    `<div class="cardhead"><h2>实验详情 · ${j.id.slice(0, 8)}</h2>${btn("关闭", "close")}</div><h3>${h(c.title)}</h3><p>${h(c.benchmark)} · ${h(c.harness)} · ${c.tasks.length} 题 · ${h(j.created.replace("T", " "))}</p><div class="divider"></div>${state(j.status)}
 ${
   r
     ? `<p>耗时 ${r.seconds} 秒 · 输出 ${r.tokens.toLocaleString()} token</p>${plot(j)}${diffs(j)}<p>${h(j.note || "同一题目下双模型 × 双条件的配对比较，未做全量校准。")}</p><div class="divider"></div><div class="cardhead"><h3>逐题评分</h3>${btn("导出 JSON", "export", j.id)}</div>
 <div class="scroll"><table><thead><tr><th>题号</th><th>模型</th><th>条件</th><th>判定</th></tr></thead><tbody>${r.rows.map((x) => `<tr><td>${h(x.task)}</td><td>${h(x.model)}</td><td>${h(x.arm)}</td><td>${x.score ? "通过" : "未通过"}</td></tr>`).join("")}</tbody></table></div>`
     : `<p>${h(j.error || j.phase || "等待调度")} · ${j.progress}%</p><div class="divider"></div>${["running", "queued"].includes(j.status) ? btn("取消任务", "cancel", j.id) : btn("重新入队", "retry", j.id)}`
 }`;
  if (!$("modal").open) $("modal").showModal();
}
function library() {
  return (
    title("论文库", "用 DOI、论文链接或标题检索。已登记的论文会自动去重。") +
    `<section class="card mb"><form class="row" id="search"><input class="grow" name="query" value="${h(searchText)}" required placeholder="例如 10.48550/arXiv.2604.10508 或论文标题" aria-label="检索论文"><button class="primary">${icon("search")}搜索论文</button>${btn("手动添加", "manual")}</form><div id="results">${results.map((p, i) => `<div class="result row between"><div class="grow"><b>${h(p.title)}</b><p>${h(p.venue)} · ${h(p.doi)}</p></div>${p.known ? btn("已入库 · 查看", "paper", p.id) : btn("加入复现列表", "add", i, "primary")}</div>`).join("")}</div></section>
 <div class="card tablecard"><div class="cardhead"><h2>复现列表 · ${data.papers.length}</h2><small>点击标题查看论文和仓库</small></div><div class="scroll"><table><thead><tr><th>论文</th><th>来源</th><th>适配状态</th><th>操作</th></tr></thead><tbody>
 ${data.papers.map((p) => `<tr><td>${btn(h(p.title), "paper", p.id, "link wrap")}</td><td>${h(p.venue || "—")}<small>${h(p.doi || "—")}</small></td><td><span class="chip ${p.approved || p.builtin ? "" : "gray"}">${p.approved ? "已审核" : p.builtin ? "可执行" : p.exclusion ? "参考文献" : p.draft ? "待审核" : p.repository ? "待适配" : "待补仓库"}</span></td><td><div class="actions">${p.builtin || p.approved ? btn("实验", "experiment", p.id) : ""}${p.exclusion ? "" : btn(p.repository ? "适配" : "关联", "agent", p.id, "link")}</div></td></tr>`).join("")}</tbody></table></div></div>`
  );
}

function agentPage() {
  const allowed = data.papers.filter((p) => !p.exclusion),
    p = allowed.find((p) => p.id === selected) || allowed[0];
  selected = p.id;
  const d = p.draft || p.approved;
  return (
    title(
      "适配器 Agent",
      "从论文描述与固定版本的 README 提取方法步骤，审核后才能运行。",
      btn("配置 Agent", "settings"),
    ) +
    `<div class="grid"><section class="card stack"><h2>论文与代码</h2><label>选择论文<select id="paperSelect">${opts(
      allowed.map((p) => [p.id, p.title]),
      p.id,
    )}</select></label>
 ${p.commit ? `<div class="hint">${url(p.repository, "GitHub 源码")} · ${h(p.commit.slice(0, 10))}${p.builtin ? " · 已有内置适配器" : ""}</div>` : `<form id="link" class="row"><input name="repo" placeholder="https://github.com/owner/repo" value="${h(p.repository)}" required><button>关联仓库</button></form>`}
 <form id="draft" class="stack"><label>方法说明与约束<textarea name="notes" rows="6" placeholder="补充论文的算法步骤、提示和预算。请勿提交敏感信息。"></textarea></label>
 <p>服务会读取公开 README，将标题、摘要和补充说明一起交给 Agent。仅生成 1–3 轮提示，训练或工具调用需另写适配器。</p><button class="primary">${icon("agent")}${d ? "重新生成草案" : "生成适配器"}</button></form>
 </section><section class="card stack"><div class="row between"><h2>流程审核</h2>${p.approved ? '<span class="chip">有可用版本</span>' : ""}</div>
 ${d ? `<p>${url(d.source, "来源文件")} · ${h(d.model)} · ${h(d.commit.slice(0, 10))}</p><form id="approve" class="stack"><label>流程 JSON<textarea class="code" name="plan" rows="13" spellcheck="false">${h(JSON.stringify(d.plan, null, 2))}</textarea></label><p>每轮均需含 {task}，后续轮需含 {previous}。仅在确认与论文方法相符后启用。</p><button class="primary">校验并启用</button></form>` : '<div class="empty">生成后在这里查看方法、提示与适用限制。</div>'}
 ${p.approved || p.builtin ? btn("配置实验 →", "experiment", p.id) : ""}</section></div>`
  );
}
const url = (href, label) =>
  /^https:\/\//i.test(href || "")
    ? `<a target="_blank" rel="noopener noreferrer" href="${h(href)}">${h(label)} ↗</a>`
    : "";
const field = (label, n, v = "", type = "text", attrs = "") =>
  `<label>${label}<input name="${n}" value="${h(v)}" type="${type}" ${attrs}></label>`;
const select = (label, n, items, v) =>
  `<label>${label}<select name="${n}">${opts(items, v)}</select></label>`;
function experiment() {
  const items = data.papers.filter((p) => p.builtin || p.approved),
    p = items.find((p) => p.id === selected) || items[0];
  selected = p.id;
  const modes = [];
  if (p.builtin) modes.push(["builtin", p.builtin + " · 内置"]);
  if (p.approved) modes.push(["agent", "已审核 Agent 方案"]);
  return (
    title(
      "实验配置",
      "固定题目、评分器及生成预算，对比两款模型的直接生成与应用方法。",
      btn("服务配置", "settings"),
    ) +
    `<form id="queue"><section class="card"><h2>01　论文与评测</h2>
 <div class="formgrid"><label>论文<select id="paperSelect">${opts(
   items.map((p) => [p.id, p.title]),
   p.id,
 )}</select></label>${select("方法适配器", "mode", modes, p.approved ? "agent" : "builtin")}
 ${select("Benchmark", "benchmark", ["HumanEval", "HumanEval+"], "HumanEval")}${select("Harness · 隔离环境", "harness", ["WSL Docker", "Docker"], "WSL Docker")}
 <details class="full more"><summary>批量加入其他论文 · 共用本次模型和评测参数</summary>
 ${items
   .filter((x) => x.id !== p.id)
   .map(
     (x) =>
       `<label><input type="checkbox" name="additional" value="${h(x.id)}">${h(short(x.title))} · ${h(x.builtin || "已审核流程")}</label>`,
   )
   .join("")}</details>
 <label class="full">HumanEval 题号 · 0–163，逗号分隔<input name="tasks" required value="26, 30, 57, 61"></label></div><div class="actions">${btn("4 题试跑", "sample", "4")}${btn("16 题核验", "sample", "16")}${btn("全部 164 题", "sample", "164")}</div>
 <p>增强测试使用本地 HumanEval+ 输入和独立参考解。自修复仅支持公开示例通过参考解核验的题目。</p></section>
 <section class="card"><div class="cardhead"><h2 style="margin:0">02　模型与推理资源</h2>${btn("获取模型列表", "models", "current")}</div>
 <div class="formgrid">${select(
   "推理资源",
   "resource",
   [
     ["inference", "实验推理服务"],
     ["cloud", "云端推理服务"],
   ],
   "inference",
 )}
 ${field("单轮输出上限 · Token", "limit", 512, "number", 'min="64" max="4096" required')}
 ${field("模型 A · 原配置", "left", data.services.inference.model || "Qwen3.6-35B-A3B", "text", 'list="models" required')}${field("模型 B · 新配置", "right", "Deepseek-V4.1-Flash1017", "text", 'list="models" required')}</div>
 <datalist id="models">${opts(models)}</datalist><p>使用已部署的兼容端点。两个模型共用所选服务。实际预算取此处上限和作者适配器上限的较小值。</p></section>
 <section class="card"><h2>03　容器配额与成本控制</h2><div class="formgrid">
 ${select("评分 CPU 核数", "cpu", [1, 2, 4], 1)}${select("评分内存 · MiB", "memory", [512, 768, 1024, 2048, 4096], 768)}
 ${field("每题超时 · 秒", "timeout", 5, "number", 'min="1" max="30" required')}${field("最多 API 调用次数", "budget", 64, "number", 'min="4" max="5000" required')}</div>
 <div class="hint mb" id="estimate"></div><button class="primary">${icon("plus")}提交至实验队列</button></section></form>`
  );
}
function estimate() {
  const f = $("queue");
  if (!f) return;
  const n = f.elements.tasks.value.split(/[,，\s]+/).filter(Boolean).length;
  const count = (id, useDraft) =>
    useDraft
      ? 1 + paper(id).approved.plan.stages.length
      : id === "howmany"
        ? 5
        : id === "thinkless"
          ? 2
          : 3;
  const extra = new FormData(f).getAll("additional");
  const turns =
    count(selected, f.elements.mode.value === "agent") +
    extra.reduce((s, id) => s + count(id, !paper(id).builtin), 0);
  $("estimate").textContent =
    `${extra.length + 1} 篇论文 × ${n} 道题 × 2 款模型 × 2 个条件，最多约 ${2 * n * turns} 次调用。每篇独立限制调用次数。入队后自动开始，推理服务可能计费。`;
}
function settings() {
  return (
    title(
      "API 配置",
      "凭据仅在当前服务进程中使用，不回显密钥。更换地址后需要重新输入。",
    ) +
    `<div class="grid">${Object.entries(roles)
      .map(([id, name]) => {
        const c = data.services[id],
          isSearch = id === "search";
        return `<form class="card settings" data-role="${id}"><div class="cardhead"><h2 style="margin:0">${name}</h2><span class="chip ${c.connected ? "" : "gray"}">${c.connected ? "密钥已加载" : isSearch ? "可匿名检索" : "未加载密钥"}</span></div>
 ${field("HTTPS 接口地址", "base", c.base, "url", 'placeholder="https://provider.example/v1" required')}
 ${
   isSearch
     ? select(
         "搜索引擎",
         "model",
         [
           ["crossref", "Crossref"],
           ["openalex", "OpenAlex"],
         ],
         c.model,
       )
     : field(
         id === "agent" ? "Agent 模型" : "首选模型",
         "model",
         c.model,
         "text",
         'placeholder="输入服务返回的模型 ID"',
       )
 }
 ${field("API Key", "secret", "", "password", 'autocomplete="new-password" placeholder="留空保持当前密钥"')}
 <p>${isSearch ? "标题和 DOI 通过所选引擎检索，arXiv 链接走官方接口。" : id === "cloud" ? "配置现有云端推理服务，算力实例由供应商管理。" : "兼容 Chat Completions。请先保存，再读取模型列表。"}</p>
 <div class="actions" style="margin-top:18px"><button class="primary">保存配置</button>${isSearch ? btn("测试检索", "testsearch") : btn("读取模型", "models", id)}${btn("清除密钥", "clear", id, "link")}</div>
 </form>`;
      })
      .join("")}</div>`
  );
}
function render() {
  nav();
  $("main").innerHTML = {
    home: dashboard,
    library,
    agent: agentPage,
    experiment,
    settings,
  }[route]();
  estimate();
}
function go(page, id) {
  if (id) selected = id;
  if (location.hash === "#" + page) render();
  else location.hash = page;
}
async function refresh() {
  data = await api("state");
  render();
}
function popup(header, body) {
  $("modal").innerHTML =
    `<div class="cardhead"><h2>${h(header)}</h2>${btn("关闭", "close")}</div>${body}`;
  if (!$("modal").open) $("modal").showModal();
}
function failure(e) {
  let target = $("modal").open ? $("modal") : $("main");
  target.querySelector(".error")?.remove();
  const el = document.createElement("div");
  el.className = "error mb";
  el.setAttribute("role", "alert");
  el.textContent = e.message;
  target.prepend(el);
  el.scrollIntoView({ block: "nearest" });
  toast(e.message);
}
async function busy(b, fn) {
  const old = b?.innerHTML;
  if (b) {
    b.disabled = true;
    b.textContent = "处理中…";
  }
  try {
    await fn();
  } catch (e) {
    failure(e);
  } finally {
    if (b) {
      b.disabled = false;
      b.innerHTML = old;
    }
  }
}

document.addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target,
    v = Object.fromEntries(new FormData(f));
  busy(e.submitter, async () => {
    if (f.id === "search") {
      searchText = v.query;
      results = await api("search", v);
      render();
      if (!results.length) toast("没有找到论文，可手动添加");
    } else if (f.id === "manual") {
      const p = await api("add", v);
      $("modal").close();
      await refresh();
      go("agent", p.id);
    } else if (f.id === "link") {
      await api("link", { id: selected, ...v });
      await refresh();
      toast("已关联仓库");
    } else if (f.id === "draft") {
      await api("draft", { id: selected, ...v });
      await refresh();
      toast("草案已生成，请审核提示与限制");
    } else if (f.id === "approve") {
      await api("approve", {
        id: selected,
        proof: paper(selected).draft.evidence_digest,
        plan: JSON.parse(v.plan),
      });
      await refresh();
      toast("适配器已启用");
    } else if (f.id === "queue") {
      const tasks = v.tasks
        .split(/[,，\s]+/)
        .filter(Boolean)
        .map(Number);
      const cfg = {
        paper: selected,
        mode: v.mode,
        benchmark: v.benchmark,
        harness: v.harness,
        resource: v.resource,
        models: [v.left.trim(), v.right.trim()],
        tasks,
      };
      for (const k of ["cpu", "memory", "timeout", "budget", "limit"])
        cfg[k] = Number(v[k]);
      cfg.additional = new FormData(f).getAll("additional");
      const jobs = await api("batch", cfg);
      filter = "active";
      await refresh();
      go("home");
      toast(jobs.length + " 项实验已进入队列");
    } else if (f.classList.contains("settings")) {
      await api("settings", { role: f.dataset.role, ...v });
      v.secret = "";
      f.elements.secret.value = "";
      await refresh();
      toast("配置已更新");
    }
  });
});
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-action]");
  if (!b) return;
  const { action: a, id } = b.dataset;
  busy(b, async () => {
    if (pages[a]) go(a, id);
    if (a === "filter") {
      filter = id;
      render();
    }
    if (a === "detail") detail(job(id));
    if (a === "close") $("modal").close();
    if (a === "export") {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob([JSON.stringify(job(id), null, 2)], {
          type: "application/json",
        }),
      );
      link.download = "experiment-" + id + ".json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }
    if (a === "retry" || a === "cancel") {
      await api(a, { id });
      $("modal").close();
      filter = "all";
      await refresh();
      toast(
        a === "retry"
          ? "已重新入队，将重新推理"
          : "已取消，当前请求可能仍会计费",
      );
    }
    if (a === "manual")
      popup(
        "手动登记论文",
        `<form id="manual" class="stack">${field("论文标题", "title", "", "text", "required")}${field("DOI", "doi")}${field("论文网址", "url", "", "url")}${field("GitHub 仓库", "repository", "", "url")}<button class="primary">保存论文</button></form>`,
      );
    if (a === "paper") {
      const p = paper(id);
      popup(
        "论文信息",
        `<div class="stack"><h3>${h(p.title)}</h3><p>${h(p.venue)} · ${h(p.doi)}</p><div>${url(p.url, "论文页面")}　${url(p.repository, "GitHub 仓库")}</div><p class="break">${h(p.commit || p.abstract || "待核验版本")}</p>
   <div class="hint">${h(p.exclusion || p.builtin || "可以生成提示流程草案")}</div></div>`,
      );
    }
    if (a === "add") {
      const p = await api("add", results[+id]);
      results = [];
      searchText = "";
      await refresh();
      go("agent", p.id);
      toast("已加入复现列表");
    }
    if (a === "sample") {
      const f = $("queue");
      f.elements.tasks.value = (
        id === "164"
          ? Array.from({ length: 164 }, (_, i) => i)
          : id === "16"
            ? [6, 7, 15, 21, 28, 36, 40, 42, 44, 45, 35, 53, 58, 60, 64, 100]
            : [26, 30, 57, 61]
      ).join(", ");
      f.elements.budget.value = Number(id) * 6;
      estimate();
    }
    if (a === "models") {
      const role = id === "current" ? $("queue").elements.resource.value : id;
      models = await api("models", { role });
      if (id === "current") {
        $("models").innerHTML = opts(models);
        toast("已载入 " + models.length + " 项，在模型输入框选择");
      } else
        popup(
          "服务清单 · 列出不代表支持聊天",
          `<div class="stack">${models.map((m) => `<div class="row between"><span class="break">${h(m)}</span>${btn("填入模型", "choose", role + "|" + m)}</div>`).join("")}</div>`,
        );
    }
    if (a === "choose") {
      const [role, name] = id.split("|");
      document.querySelector(
        '[data-role="' + role + '"]',
      ).elements.model.value = name;
      $("modal").close();
      toast("请保存配置");
    }
    if (a === "clear") {
      await api("settings", { role: id, ...data.services[id], clear: true });
      await refresh();
      toast("已从当前进程清除密钥");
    }
    if (a === "testsearch") {
      const rows = await api("search", { query: "Attention is all you need" });
      toast("检索返回 " + rows.length + " 条候选");
    }
  });
});
document.addEventListener("change", (e) => {
  const el = e.target;
  if (el.id === "plotSelect") {
    chartId = el.value;
    render();
  }
  if (el.id === "paperSelect") {
    selected = el.value;
    render();
  }
  if (el.name === "resource") {
    models = [];
    $("models").innerHTML = "";
    const first = data.services[el.value].model;
    if (first) $("queue").elements.left.value = first;
  }
  if (el.name === "model" && el.form?.dataset.role === "search") {
    el.form.elements.base.value =
      el.value === "openalex"
        ? "https://api.openalex.org"
        : "https://api.crossref.org";
  }
  estimate();
});
document.addEventListener("input", (e) => {
  if (["tasks", "additional"].includes(e.target.name)) estimate();
});
function navigate() {
  const p = location.hash.slice(1);
  route = Object.hasOwn(pages, p) ? p : "home";
  if (data) render();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", navigate);
navigate();
refresh().catch(failure);
setInterval(async () => {
  if (route !== "home" || $("modal").open) return;
  try {
    const latest = await api("state");
    if (JSON.stringify(latest.jobs) !== JSON.stringify(data?.jobs)) {
      data = latest;
      render();
    }
    nav();
  } catch {
    $("online").textContent = "工作台连接中断";
  }
}, 3500);
