# 跨模型 API 试验

按论文使用过的模型家族筛选，优先 2026 年公开的软件工程方法。Qwen2.5 系列的部分检查点早于 2025 年，本清单包含用户点名的这些模型。登记、复用作者代码、重算作者结果、完整复现是四种不同的状态。

| 论文与原始证据 | 关联模型与角色 | 当前可运行范围 |
|---|---|---|
| [Think Less, Code Better](https://aclanthology.org/2026.acl-srw.13/) | Qwen2.5-Coder-1.5B-Instruct 生成代码 | think_api 用相同作者提示、提取器及每次 512 token 上限，对比 Qwen3.6-35B-A3B |
| [How Many Tries](https://github.com/Johin2/iterative-code-repair) | Qwen3-32B 参与迭代修复 | howmany_api 从 Qwen3-1.7B 换至 Qwen3.6，限公开示例，重算作者全部七模型判定另见 study.repair_archive |
| [RoutingGen](https://arxiv.org/abs/2512.14048) | Qwen3-8B 路由，Qwen2.5-Coder-3B-Instruct 生成 | routinggen_live 复用作者函数，替代模型 |
| [PairCoder++](https://arxiv.org/html/2607.01883v1#S4.T1) | DeepSeek V3.2 与 V4 Flash，单次生成与双角色审阅 | study.cross_year 对比发表表格，尚未验证历史服务版本 |
| [IF-MAP](https://arxiv.org/abs/2610.24383) | Qwen3-8B 执行，DeepSeek V3.2 参与提示操作和升级试验 | [已锁定仓库](https://github.com/s1412/IF-MAS/tree/50bfd3e6f9db27f814b90c14d678231b37ecea35)，待接入多角色工作流 |

[What Survives the Next Model?](https://arxiv.org/abs/2609.00468) 已对 35 篇 ICSE 2026 工作做单次提示替代研究。[材料](https://github.com/less-lab-uva/What-Survives-the-Next-Model) 作为相关工作单列，不进入方法分母。这里对同一方法在两代模型上的增益分别估计。若旧方法原本无正收益，即使新基线超过旧方法，也不能据此声称一个曾经有效的方法失效。

## 判读约定

- 换模收益为新基线减旧基线。覆盖差值为新基线减旧方法组，正数表示换模收益大于原方法收益。
- 增益变化为新方法收益减旧方法收益。负数表示样本内衰减，不能单凭单次差值宣布失效。
- 只接收完整且题号、版本一致的结果。空响应、模型错配或请求错误中断批次，已经成功的条目可复用。输出达到长度限制时单独计数。
- 原始题面、作者模板与生成历史传给指定服务。参考解与评分测试在本地执行，API 不接收这些字段。用户应单独确认所用服务的计费和数据条款。
- 运行后在本地 runs/实验名/批次摘要 下查看 report.md、summary.json 和 rows.jsonl。
