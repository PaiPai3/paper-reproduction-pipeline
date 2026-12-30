# 从一篇论文到批量适配，RoutingGen 接入实证

**结论**　现有框架已经能直接执行一篇论文的核心函数，在同一分类结果下换两款生成器，隔离评分并报告。对同一仓库，可自动扫描和配对入口、生成待审核配置、用模拟模型验收一部分接口。真实执行覆盖 1 篇论文、1 种生成接口、1 个基准、2 个实验配置。跨论文自动接入率和每篇平均工时仍未知。

## 先约定什么算成功

[论文表 1 与实验设置](https://arxiv.org/pdf/2512.14048#page=5)在 HumanEval 上给出 Qwen2.5-Coder-3B-Instruct 的 Fewshot 72.80% 和 RoutingGen 76.65%。本试点沿用此前选定的 Fewshot 对照，两者相差 **3.85 个百分点**。表中的 +1.54% 使用 zero-shot 作分母，不能拿它来校准这组差值。

| 项目 | 论文及固定仓库设置 | 本次真实执行 |
|---|---|---|
| 方法 | 先分类，Easy 直接生成，其他标签先生成意图再生成代码 | 固定提交的三个作者函数入口 |
| 路由器 | Qwen3-8B | 本地 Qwen3-1.7B，分类一次，两个生成器共用 |
| 生成器 | Qwen2.5-Coder-3B-Instruct | Qwen2.5-Coder-1.5B-Instruct 和 Qwen3-1.7B，BF16，关闭思考 |
| 样本 | HumanEval 全部 164 题，每组每题 20 个样本 | 之前所选 16 题的前四题 26、30、57、61，每组每题 2 个样本 |
| 解码 | 温度 0.8、top-p 0.95，意图后贪心生成，各阶段最多 300 Token | 保留作者生成参数，分类上限 100 Token。为支持按题续跑，两组都以 24 加题号设种子，改变了作者的随机数序列 |
| 指标 | 每题通过样本数除以样本数，再对题取平均 | 同一 pass@1 口径，不挑选最佳候选 |
| 证据 | 完整原配置、原模型对照和方法 | **探索性缩小复现**，未做原分校准，不计入方法失效率 |

本机 RTX 4060 Laptop 有 8 GiB 显存，已登记的两款本地权重不含原 8B 和 3B。仅 8B 的 BF16 权重粗估就需要约 15 GiB，不适合当前整模上卡方式。本次没有下载额外权重、购买推理服务或使用量化替代原权重。也没有验证 CPU 卸载或其他硬件上的原配置可行性。

## 从空结果启动的证据

新增的 [routinggen_live](experiments/routinggen_live.json) 读取固定提交、公开题面、权重和配置，不读取上一轮 `runs/human_study` 的生成及评分文件。[旧 routinggen](experiments/routinggen.json) 仍用于历史回放。两者使用不同的方法注册项。

第一次普通运行在 WSL 容器调用时因沙箱限制中止，未进入推理。授权后按同一配置运行，正负对照全部通过。下表取[首个成功执行](runs/routinggen_live/026b16376d3ca46f/history)的阶段记录。每次模型调用按一次 `model.generate` 计算，一次可返回多个样本。

| 阶段 | 新任务单元 | 调用次数 | 含加载的阶段耗时 |
|---|---:|---:|---:|
| Qwen3-1.7B 分类 | 4 | 4 | 121.8 秒 |
| Qwen2.5-Coder 两组生成 | 8 | 16 | 213.1 秒 |
| Qwen3 两组生成 | 8 | 16 | 672.9 秒 |

第一次成功运行约 **17 分 42 秒**，包括基准对照、加载、推理和评分，不含另做的作者版评分复查。共 32 份候选，按测试程序内容去重执行 26 份。独立复查对 32 份全部重测。耗时是本机观察值，包含其他进程占用、权重检查和设备开销，不据此线性估计全量成本。

| 真实路由结果 | Fewshot | RoutingGen | 逐题观察 |
|---|---:|---:|---|
| Qwen2.5-Coder | 5/8 | 6/8 | 仅 57 号从 1/2 变为 2/2 |
| Qwen3 | 5/8 | 5/8 | 按题平均均持平，30 号两个样本的通过顺序交换 |

[主实验报告](runs/routinggen_live/026b16376d3ca46f/report.md) · [逐条记录](runs/routinggen_live/026b16376d3ca46f/rows.jsonl) · [作者评分复查](runs/routinggen_live/026b16376d3ca46f/author_check.json)

4 题都被归为 Medium，全部进入 ICoT。该结果只能说明长路径在这些任务上的行为。它不支持估计动态分流效果、短路径比例或成本节省。固定了路由器，生成器仍负责意图与最终代码两个阶段，不能把差值单独归于最后一步。两款模型也不构成严格的同系列代际对照。

### 单独验证两个分支和重复运行

[分支对照配置](experiments/routinggen_branches.json) 复用主实验的题面，主动指定标签，不调用分类器。26 号强制 Easy 后，两个模型共 4 份候选都与同种子下的 Fewshot 逐字一致。30 号强制 Hard 后，4 份候选都与主实验中的 Medium 一致。两个标签在作者代码中都进入同一条长路径。该对照只检验接线和随机种子，不并入主结果。

第二项共 16 行，沿用 8 份基线，另生成 8 份候选，耗时约 5 分 13 秒。生成的测试程序都已有评分，因此新增评分为 0。两个配置去掉复用后，共执行 24 个不同推理单元、44 次模型调用，留下 40 份生成候选，其中允许文本重复。**原版评分器单独核对两个配置的 48 条候选记录和 12 项正负对照，全部相符**。48 条包含重复使用的基线，不能当作 48 个独立样本。

再次批量执行，两项新增候选与评分均为 0。逐行比较历次成功执行的记录，内容一致。另用故障注入模拟第一个分类单元落盘后进程中断，续跑只提交剩下三个单元。冷启动耗时和热缓存命中是实际观察，进程中断是模拟实验。

[分支对照报告](runs/routinggen_branches/b950a4d08a009bab/report.md) · [分支独立复核](runs/routinggen_branches/b950a4d08a009bab/author_check.json) · [机器可读汇总](runs/human_study/routing_summary.json) · [验收测试](test_live.py)

## 实际接入中最容易出错的位置

| 位置 | 实际发现 | 本次处理及复用边界 |
|---|---|---|
| 启动脚本 | 分类脚本清空可见设备，生成脚本分别写死 0 和 2。YAML 分片数为空，直接比较大小有风险。加载器不识别当前单文件权重 | 用公共加载器按角色串行上卡，从固定源码中只加载已审阅函数。未调用仓库顶层 main 或安装脚本 |
| 作者文件输出 | `process_tasks` 会先清空目标，部分文件写入异常只记日志 | 每个任务创建独立目录，核对行数、题号、分支和意图数量后才接受。归档原始输出和实际模型调用 |
| 基准适配 | 作者评测注释掉了完整性断言。只统计出现过的题会漏掉整题失败 | 配对前校验模型、题号、条件和重复编号的完整集合。保留所有失败样本 |
| 评分语义 | 作者将题面、completion、测试和 check 拼接后放在新命名空间执行 | [公共评分器](repro/live_human.py)采用相同拼接与 3 秒外层进程限制。[作者复查](study/check_routing.py)在断网容器中运行原始 check_correctness，内部 3 秒，外层 9 秒。两种超时边界不同 |
| 断点恢复 | 分类、生成、评分的依赖不同 | 按阶段、提交、代码版本、模型清单、题面、分题种子和采样数缓存。生成阶段只依赖实际传入的路由标签，评分缓存按程序和执行环境区分。与源文件摘要一同保存每次执行历史 |
| 批处理容错 | 原命令预建所有计划，一个坏配置会阻止后续计划 | 新增 `--keep-going`，失败批次保留阶段与错误，后续实验可继续，末尾返回非零退出码 |

[作者函数白名单](repro/rg_source.py) · [论文适配](repro/rg_live.py) · [作者调用](repro/rg_worker.py) · [阶段缓存](repro/stages.py) · [推理进程](repro/gpu_stage.py) · [批执行器](repro/batch_run.py)

**边界与风险**　模型推理在本机离线 Python 子进程中运行，使用固定 Git 提交和 SHA-256 确认的函数。AST 筛选本身不提供安全隔离。只有候选测试与原评分器运行在无宿主挂载、断网、只读的非特权容器中。不得把未审核的适配草稿直接加入执行白名单。GPU 库版本记录在推理结果中，缓存不会自动感知所有运行环境变更。更换运行时需要独立缓存。当前按单写者串行执行，未验证多个进程并发写入。

## 批量编写适配器有多可行

在固定 [RoutingGen 仓库](https://github.com/Guai001/RoutingGen/tree/ca8c622f26f0f6359257b9bfc014b2a2555ef5fc) 内实际做了三层测试。分母都是同一仓库的脚本或配置，不能解释成独立论文数。

1. [静态盘点](study/adapter_inventory.py) 读取 12 个 RoutingGen、12 个 Fewshot、6 个路由脚本及对应 YAML。主方法共 210 次顶层函数定义，按 AST 去重得到 38 种。直接扫描字典访问有 10 个脚本看似缺键，跟踪入口引用后只剩 McEval 的 DeepSeekCoder Fewshot 缺少 `generation.final_code_output_file`。静态可达性仍需实际运行确认。
2. [草稿编写器](study/draft_routing.py) 实现预留的 AdapterAuthor 接口，按基准和模型目录配成 12 组，提取入口、参数、待绑定值和审查提示。它使用确定性规则，未接入大模型 Agent，不会注册或运行生成的代码。
3. [接口验证](study/probe_drafts.py) 对可复用组逐行检查必需的任务字段。用每份配置的首题、真实 YAML、审核过的参考函数和模拟模型测试 Fewshot、Easy、Hard，检查采样顺序、意图传递、代码提取与输出数量。四组通过，每组共三条路径。未验证其他权重、分词器、评分器或仓库启动命令。

| 与本次 Qwen HumanEval 接口比较 | 组数 | 处理 |
|---|---:|---|
| 两个生成入口和静态引用的函数树相同 | 4 | HumanEval 与 OpenEval 各两款本地生成模型。包括参考组本身，另有 3 组通过模拟接口测试 |
| 签名一致，任务字段发生变化 | 2 | MBPP 需要 test_list。先审查可公开的样例，避免泄露隐藏测试 |
| 签名与任务字段一致，函数体变化 | 2 | McEval 需要复核输出逻辑与路由数据来源 |
| 缺少同名本地入口 | 4 | DeepSeek-V3 需要单独处理服务接口、重试和计费 |

[30 个脚本的静态记录](runs/human_study/adapter_inventory.json) · [12 份配对草稿](runs/human_study/routing_drafts.json) · [模拟验收](runs/human_study/routing_draft_probes.json)

按当前文件物理行统计，论文专用部分共 185 行，含审核清单、适配和调用。批调度、缓存与 GPU 进程共 210 行，基准适配 69 行。统计包含空行和注释，未计测试、已有框架改动和分析脚本。这个规模说明首次接入仍需实质工程投入。代码重复率不能当作节省工时的比例。

### 跨论文能共享什么

[SolidCoder 的入口](https://github.com/10kH/SolidCoder/blob/aa1e9898017a44aaef5b45b0b2937d404d6f19ae/src/main.py#L150-L196)有五个默认关闭的功能开关。只指定策略名也能产生结果，却可能跑成消融实验。[MavenCoder 的模型工厂](https://github.com/XZC888/MavenCoder/blob/8ed65e03614fbb87192602cb16aab48e9fd8a821/src/generators/factory.py)只接受固定的五个模型名。模型替换还涉及置信度、嵌入和调试反馈。这两个仓库只作静态对照，未计入实跑成功数。

建议让 Agent 提交**配置、证据和验收测试**，先检索已审查的入口模板。能复用的只生成声明式映射，遇到新执行模式再起草 Python 桥接。公共层统一资源、缓存、隔离评分和故障记录。论文层保留对照组含义、功能开关、角色职责、测试可见范围和判分协议的人工复核。

下一轮建议在事前选定的独立仓库中各取命令行、函数式、多阶段 Agent 三类案例。按论文分别记录首次可运行、模拟通过、原配置校准、换模完成四个数量，以及人工审查分钟数、需要修改的草稿数、失败原因和实际推理开销。把首次人工适配与模板生成后的修订成本分开。只有出现跨仓库复用，才能估算批量写适配器是否减少了总工作量。

## 本次复查命令

在项目目录用 Python 3.12 执行。新配置依赖 PyYAML 和固定 Git 仓库，首次运行还需要本地模型、离线 CUDA 环境和 WSL Docker。批执行按摘要复用已有结果。若需从空缓存独立验证，使用项目副本的空 runs 目录，保留仓库、权重、配置和相邻 DyCoder复现 目录的相对路径。下列目录对应本次记录，版本改变后以 run 打印的目录为准。

~~~powershell
python -B -X utf8 -m repro plan routinggen_live routinggen_branches
python -B -X utf8 -m repro run --keep-going routinggen_live routinggen_branches
$live = 'runs/routinggen_live/026b16376d3ca46f'
$branches = 'runs/routinggen_branches/b950a4d08a009bab'
python -B -X utf8 -m study.check_routing $live $branches
python -B -X utf8 -m study.routing_summary $live $branches
python -B -X utf8 -m study.adapter_inventory
python -B -X utf8 -m study.draft_routing
python -B -X utf8 -m study.probe_drafts
python -B -X utf8 -m unittest -q
~~~
