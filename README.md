# Paper Reproduction Pipeline

**[批量复现工作台 · 使用说明](工作台.md)**　当前为独立开发分支。支持 DOI、arXiv 与标题检索，生成和审核适配器，批量配置模型、评测与容器配额，查看队列、逐题判定和增益图表。

~~~powershell
python -B -X utf8 -m workbench
~~~

浏览器访问 [本机工作台](http://127.0.0.1:8765)。只查看内置两批脱敏结果无需密钥或 GPU。提交真实实验前，请按 [环境准备](工作台.md) 配置 Docker、论文源码和推理服务。

在同一批编程题上比较两代模型的基线和方法组。记录模型替换收益、方法增益变化及新基线相对旧方法的差值。每一项都绑定论文提交、模型、提示、题号、评分器和执行记录。小样本试跑和作者归档单独标注。

## 快速开始

Python 3.11+ 和 Git 即可检查论文清单和 API 单元测试。下方是 PowerShell 命令。初次取数需访问 GitHub。

~~~powershell
python -m pip install -r requirements.txt
python -B -X utf8 -m repro catalog
python -B -X utf8 -m unittest test_api
python -B -X utf8 -m study.bootstrap routinggen thinkless howmany
~~~

**[模型接入与论文清单](API研究批次.md)**　支持本地与远程混合批处理。API 密钥仅通过环境变量传入。以下假设服务支持 OpenAI 风格的聊天、用量统计和关闭思考参数。

~~~powershell
$env:REPRO_API_BASE = 'https://your-service.example/v1'
$env:REPRO_API_KEY = Read-Host -MaskInput 'API key'
python -B -X utf8 -m repro.api
python -B -X utf8 -m repro plan howmany_api think_api
python -B -X utf8 -m repro run --keep-going howmany_api think_api
~~~

请按接口返回的模型 ID 修改 `models.json` 中的远程名称。只用 API 时将实验配置中的两个模型都换成不同的 chat 模型，不需要本地权重。混合模式依赖下文的本机 GPU 环境。评分依赖 [隔离容器](study/evaluate.py) 中指定的 WSL 发行版和固定镜像，缺失时会中止。服务端别名重定向后应变更模型配置名，防止历史缓存冒充新推理。

仓库只包含代码、论文元数据、实验配置和说明。历史文档中的 `runs/`、`sources/`、相邻项目和本地路径只在原工作区或准备好相应资源后可用。默认不提交权重、上游仓库、原始回复和日志。完整集成测试需要文中列出的本地环境及上游提交。

## 历史批次与方法说明

**[跨年增益与反馈核验](跨年增益与反馈核验.md)**　新增 How Many Tries 多轮修复、PairCoder++ 论文表格对照与 SSD 训练数据接口核验。[分层证据数据](runs/evidence.json) 分开存放论文汇总、作者判定、接口测试和本地试跑。

~~~powershell
python -B -X utf8 -m study.public_audit
python -B -X utf8 -m repro run --keep-going howmany_live howmany_checked feedback_checked
python -B -X utf8 -m study.multi_audit --cross-check --experiments howmany_live howmany_checked feedback_checked
python -B -X utf8 -m study.evidence
~~~

公开示例反馈会先用参考解独立检查题面。旧版 `howmany_holdout` 和 `feedback_holdout` 含有与参考解冲突的第 47 题，仅用于追溯原始结果。当前执行入口会主动拦截它们。若没有这两份原始记录，汇总工具会标记为缺少历史。只有仓库源码时可独立运行 `study.cross_year.published()` 与 `study.repair_archive.archive()` 核查发表结果。

**[六个独立仓库的接入与实跑报告](跨仓库批量接入报告.md)**　新增四篇局部推理、两篇组件测试。另为 SolidCoder 与 MavenCoder 接入真实生成阶段。[批次核验数据](runs/multi_audit.json)

~~~powershell
python -B -X utf8 -m repro run --keep-going story_live think_live pair_live feedback_live solid_live maven_live
python -B -X utf8 -m study.multi_audit --cross-check
~~~

**[RoutingGen 接入实证与批量适配评估](RoutingGen接入实证.md)**　`routinggen_live` 从公开题面启动本地推理，`routinggen_branches` 专门核对两条生成路径。原来的 `routinggen` 仅回放历史结果。这两个新配置属于探索试验，均未校准原论文成绩。

~~~powershell
python -B -X utf8 -m repro plan routinggen_live routinggen_branches
python -B -X utf8 -m repro run --keep-going routinggen_live routinggen_branches
~~~

首次运行须有项目记录的 Git 仓库、GPU 环境和本地权重、PyYAML、WSL FeatureBenchLab 及离线 Docker 镜像。批量运行会串行加载角色、复用完整单元、保留执行历史。加 `--keep-going` 可在某项失败后继续，最后的非零退出码仍表示有失败。追溯路径和重跑说明见实证文档。

**[复现失败诊断与新增对照](复现失败诊断.md)**　三个原项目均未端到端启动。补测后 MavenCoder 的三组 HumanEval 基础分均与主表对齐，增强测试仍有差异。[诊断数据](runs/human_study/diagnosis.json)

**新增三篇 2026 年论文**　[复现结果、限制与重跑命令](三篇复现报告.md) · [汇总数据](runs/human_study/audit.json) · [MavenCoder 逐题复核](runs/human_study/maven_audit.csv)。新批次使用 `study` 分步生成、隔离评分和核验，`repro run` 读取冻结产物进行配对。下面保留首轮 DyCoder 的说明。

[软件设计方案](软件设计方案.md) · [适配器接口](repro/contracts.py) · [受信适配器登记](repro/plugins.py) · [自动测试](test_pipeline.py)

第一篇接入 DyCoder。用同一调度器完成本机 CUDA 检索和两份历史生成结果的配对。所有校准值来自旧版局部实验。尚未复现原论文的完整配置或核验论文正式出版 DOI，元数据中的 artifact_doi 指向复现包。

| 报告 | 实际执行 | 完整配对 | 两款模型各自的方法收益（百分点） |
|---|---|---:|---:|
| [同文件检索](runs/retrieval/8100642c227b6899/report.md) | Qwen2.5-Coder-1.5B-Instruct 与 Qwen3-1.7B 实际推理，均与无模型的 BM25 对照 | 8 | +18.75 / +18.75 |
| [DevEval](runs/deveval/b8158fc26d012440/report.md) | 回放去多跳和双路条件，Qwen3 的 D0273 缺完整记录 | 264 | 0 / −0.38 |
| [CoderEval](runs/codereval/9481d84c02dbeff2/report.md) | 回放去多跳和双路条件，使用本地替代测试 | 21 | 0 / 0 |

两个检索模型的平均提升相同。逐题对照中，第一款模型 3 胜 0 负，第二款 4 胜 1 负。样本仅来自 fs.path，结果不支持把方法归为稳定型或失效型。

## 快速启动

在此目录的 PowerShell 中运行。Python 3.12 标准库即可检查清单、回放历史成绩和运行测试。三个配置均依赖相邻的 [DyCoder复现](../DyCoder复现) 目录。

~~~powershell
python -B -X utf8 -m repro catalog
python -B -X utf8 -m repro plan retrieval deveval codereval
python -B -X utf8 -m repro run deveval codereval
python -B -X utf8 -m repro run retrieval --smoke 2
python -B -X utf8 -m repro run retrieval
python -B -X utf8 -m repro report runs/retrieval/8100642c227b6899
python -B -X utf8 -m unittest -v
~~~

- **推理环境**　新推理通过 [worker.py](repro/worker.py) 调用原有的 [本地生成模块](../DyCoder复现/core/generate.py)。默认解释器为 `D:/Develop/anaconda3/envs/patchcore/python.exe`，可用环境变量 `REPRO_PYTHON` 指向同等 CUDA 环境。推理锁定本地模型清单、贪心解码、关闭思考，记录原始调用与 Token。此版不核验驱动或解释器二进制，变更环境时应显式区分模型版本清单，不要将缓存命中当作新推理。
- **运行顺序**　[实验配置](experiments/retrieval.json) 的 models 依次对应参照模型和比较模型，arms 依次对应对照和方法。校准针对第一款模型的全部有效题，随后在共同题集计算差值。冒烟模式只运行前 N 题、跳过校准，不作为正式报告。完整运行会复用完全相同的逐题缓存。
- **重启与输出**　重复原命令即可续跑。每次只启动一个写入进程。每批的 manifest.json 固定配置，execution.json 记录执行，rows.jsonl 保存逐题分数，summary.json 和 report.md 提供汇总。预测和评分用逐题记录中的 prediction、grade 字段定位到 `runs/predictions/前两位/摘要.json` 和 `runs/scores/前两位/摘要.json`。日志 repro.log 每份上限 10 MB，保留三份轮转备份。
- **验收**　12 项测试通过，含 v0.1 的 5 项。三个试点重复运行时均为 0 次新建预测、0 次新评分。更改 evaluator 版本会重新评分，中断恢复复用已完成单元。历史模式没有独立原始测试执行能力，变更评分标记只能重新解释原始判定。

## 如何接入下一篇论文

1. 按 [论文登记样例](papers/dycoder.json) 填写 papers/编号.json，文件名与 id 一致。未查证的 DOI 用 null。无 GitHub 仓库保留排除原因，未锁定提交的论文显示 pending。
2. 填写 experiments/实验编号.json。记录原文依据、方法对照、具体基准、模型与角色、重复数、重试数、评分版本及旧模型校准的分母和两项参照值。固定同一协议下两个兼容模型。当前工厂只允许本机两款 Qwen，未接入通用 API 端点。
3. 在 [接口](repro/contracts.py) 下实现或复用方法、模型、基准三类适配器。工厂返回 [Plan](repro/registry.py)，标明证据类型和参与指纹计算的实现文件。模型连接需提供 close()，允许失败后重连。预测返回可序列化字典，评分返回 score 和 status，score 在 0 至 1 之间，缺失用 null。修改评分逻辑应同步更新 evaluator。仅把不能影响预测的字段留在评分侧。
4. 在 [plugins.py](repro/plugins.py) 显式加入“论文、方法、基准”对应的工厂，先验小样本，确认校准和失败路径后再跑全量。未来 Agent 仅提供 AdapterDraft，由人工审核后再登记。当前没有任何自动生成、下载或执行外部项目的入口。

---

## 历史文档 · AI 编程方法的跨模型复现协议 v0.1

**目标是把每篇论文的人工工作压缩到首次接入和一次验收。** 接入后加模型、加重复次数、中断恢复、重算指标，都应当由配置驱动。先用接入工时和结果可信度检验这个设想。

以下保留 v0.1 的离线回放说明和初始设计，当前实现范围以上方 v0.2 为准。

## 1. 最小单位是一条可检验的论文主张

一篇论文可能同时声称检索更准、代码生成更好、成本更低。先选定原文一行主结果和最接近的对照行。每个主张绑定一个任务集、一个主要指标和一个明确的干预。多行结果共用论文 ID，最后统计论文比例时每篇只按预注册主结果计一次。

| 首次接入需要填写 | 验收问题 |
|---|---|
| 原文页码、表格、行列、实现提交、原始数值 | 能否从原文定位到两组数字及其分母？ |
| 基线与方法入口、共同配置、允许改动的字段 | 关闭该方法后，是作者的基线吗？如果改动整套系统，结论只能到系统层面。 |
| 数据版本、题目 ID 清单、仓库提交、环境摘要、评价器版本 | 两组是否面对同一道题、相同初始状态和相同评分规则？ |
| 调用模型的角色、原始型号、可替换角色、固定角色 | 生成器、检索器、规划器、评委是否被意外一起换掉？ |
| 采样、预算、停止规则、解析规则、重试、重复数 | 能否看出收益来自方法还是额外计算？ |
| 原始输出、期望评分、偏差清单、证据等级 | 哪条证据表明该实现真正执行了论文方法？ |

没有作者基线、缺原模型、只有汇总分时，仍保留论文和原因。记录未接入的分母，避免只研究易复现的方法。

## 2. 首次接入只写差异

| 层 | 复用单位 | 工作 |
|---|---|---|
| 任务与评分 | 每个 benchmark 一次 | 准备题目、恢复初始环境、隔离测试、接收预测并评分 |
| 模型 | 每种调用协议一次 | 处理鉴权、消息、工具、上下文、推理选项、实际模型版本和用量 |
| 论文 | 每个实现一次 | 优先封装作者命令，映射基线、方法、模型角色与输出。仅在必要时写薄适配器 |
| 调度与分析 | 所有实验共用 | 生成运行清单、缓存、恢复、重试、配对、成本和统计 |

首选路径依次为作者已有参数、兼容 API 的端点和路由、最小调用封装。每次改动保留补丁。若方法必须依赖某种模型的内部状态、专用微调权重或特定工具协议，先声明兼容范围。重写核心算法另列为独立实现。

可以让编码助手读取论文和仓库，生成带出处的配置草稿、适配补丁和最小测试。人工重点检查对照是否成立、模型实际走到了哪里、评分口径是否一致。批量执行由固定程序驱动，见到分数后不让助手自动反复调提示直到接近论文数字。

## 3. 用三个命令边界隔开差异

下列是拟定接口，尚未实现为命令。

- `prepare(task_id) → workspace, public_input` 由基准提供，每次尝试使用干净的初始状态。
- `predict(arm, roles, public_input, budget) → artifact, trace, usage` 由论文适配器提供。可批量调用作者脚本，但必须逐题输出。该阶段看不到隐藏标签。
- `score(task_id, artifact, evaluator_version) → status, metrics` 由基准提供。预测产物可以是补丁、函数、候选列表。保留原格式，评分后再对齐字段。

每次尝试记录 claim_id、task_id、arm、角色与模型版本、repeat、attempt、预测指纹、输出路径、评价器版本、状态、分数、耗时和用量。未知成本留空。模型服务密钥不写入记录。

**预测缓存**取决于初始输入、代码与环境、方法配置、实际模型及角色、推理选项、预算和重复编号。**评分缓存**取决于预测产物摘要、任务和评分环境。改评分器仅重评，换生成器只重跑受影响的生成步骤。上游产物只有在输入完全相同、且不依赖被替换角色时才可共享。新增模型不会改变旧模型的缓存键。

## 4. 首次验收与批量换模

1. **只验评分。** 用已有参考答案和已知失败样本校验评分器。拿不到逐题产物时记录缺口。
2. **只验调用。** 用固定响应检查输入格式、工具循环、方法开关和输出解析。确认每个角色都经过指定路由，禁用静默降级和备用模型。
3. **小样本跑通。** 预选 3–5 题覆盖关键路径。逐步核对模型请求、方法中间产物和最终评分。少量题只验证接线。
4. **校准原模型。** 依据原协议在足量样本上复跑基线与方法。预先约定可接受偏差，结合随机性同时检查两个绝对成绩和组间差值。无法复现时保留差异，不能靠新模型实验反推旧收益。
5. **锁定后换模。** 对旧基线、旧方法、新基线、新方法做配置差异检查。跨模型只允许预声明角色和必要的协议映射变化。超出能力范围记为不兼容。若需调参，单列等调参预算实验。
6. **按题调度。** 在同一批任务上执行各条件，交错顺序，按运行指纹续跑。基线只有在输入、模型和预算等完全一致时才跨论文复用。先估费用再发起批次。
7. **独立汇总。** 基础设施故障按预定次数重试并保留历史，未恢复则列缺失。按协议耗尽预算、模型没有生成有效解，应依基准规则判分。指标本身不适用单列。公布总题数、完整配对数、每种缺失原因与成本。

跨代主指标为同题上「新方法分 − 新基线分」减去「旧方法分 − 旧基线分」。先在同题内汇总重复，再按题配对并考虑仓库聚类。原增益接近零时不做比值。先验证原增益存在，再依据事先约定的实用阈值和不确定区间区分收益消失、衰减和证据不足。论文原预算与统一预算分开报告。

## 5. 两个真实例子

**DyCoder 的模型角色。** [本地实现](../DyCoder复现/retrieve.py)把同一个 ask 传给图检索和最终生成。若研究“生成器增强后是否还需要图检索”，可以先固定检索模型，缓存每题两种检索上下文，再将相同上下文分别发给新旧生成器。若研究“整个系统升级”，需要连检索模型一起替换并重算上下文。两种实验回答不同问题。当前[局部复现](../DyCoder复现/复现报告.md)仅一题有生成结果，检索召回无法替代代码通过率。

**Doc2Feat 的对照选择。** 同一任务和模型可以比较 Agentless 与 OpenHands 的历史表现，但两套系统差异很多。若要声称某个规划步骤的收益衰减，需要固定其余环节并提供开关。既有[补丁选择研究](../补丁选择研究/复核指南.md)提供了数据和摘要。另一个可复用的实践是 [FeatureBench 的逐题配对和独立评分](../../featureBench/dsh-repro/compare.py)。

## 6. 已运行的离线样例

在本目录通过 Python 3.12 标准库运行。依赖现有相邻目录中的原始文件，不下载数据，不执行候选补丁，不调用模型。

~~~powershell
python -B -X utf8 replay.py
python -B -X utf8 -m unittest -v
~~~

[清单](replay.json)描述比较组与数据摘要。[两个适配器](adapters.py)读取格式不同的结果。[通用回放](replay.py)检查题集、分母和配对，按题计算差值。日志单文件上限 10 MB，保留三份轮转备份。可复制清单并选取其他已存在的完整配对，运行时传入清单路径。

| 数据及模型 | 有效题 | A | B | B − A，百分点 | B 胜 / 负 / 平 |
|---|---:|---:|---:|---:|---:|
| Doc2Feat · DeepSeek V3 0324 | 114 | 21.05% | 11.40% | −9.65 | 5 / 16 / 93 |
| Doc2Feat · GPT-4o 2024-11-20 | 114 | 13.16% | 5.26% | −7.89 | 3 / 12 / 99 |
| Doc2Feat · Qwen3 235B A22B | 114 | 13.16% | 7.89% | −5.26 | 3 / 9 / 102 |
| DyCoder 局部检索 · Qwen2.5-Coder 1.5B | 8 | 56.25% | 75.00% | +18.75 | 3 / 0 / 5 |

前三行 A 为 Agentless，B 为 OpenHands，读取作者的 resolved 标签。末行 A 为 BM25，B 为图检索优先再由 BM25 补齐十个函数，使用事后对照的逐题平均召回。15 题中 7 题无可评函数依赖。两项都只验证历史数据的读取与配对，不能用于估计跨代失效率。

## 7. 第一轮试点的停止条件

选同一基准、同一输出格式、使用可替换推理模型的三篇论文，优先有作者实现与明确消融的工作。第一篇打通评分与调用，第二篇测复用率，第三篇由另一人或独立会话仅凭清单复跑。记录首次接入人工分钟数、人工干预次数、专用代码量、每次增添模型的人工分钟数、失败原因和单题费用。若第三篇仍需修改公共调度器，检查哪条论文特例泄漏进了公共接口。若新增兼容模型仍要逐篇改代码，优先修正角色绑定。

设计参考采用 [Inspect 的任务、求解器与评分器分离](https://inspect.aisi.org.uk/tasks.html)和 [SWE-bench 独立接收预测文件的评分方式](https://www.swebench.com/SWE-bench/guides/evaluation/)。试点阶段沿用基准官方评分器，避免并行维护两套判题逻辑。
