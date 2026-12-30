# MavenCoder 本地新生成规划的局部实验

[实验 maven_live](../experiments/maven_live.json) 与[适配器](../repro/maven_prompt.py)共同定义这项探索性对照。目标是检查新生成的单次简短规划如何改变代码生成，未进行论文原配置校准。

| 条件 | 规划 | 实现 |
|---|---|---|
| direct | 跳过 | 题面直接送入作者实现提示，256 Token |
| easy_plan | 当前生成器按作者 easy 路径生成，160 Token | 在相同实现提示中加上本次规划，256 Token |

两组的代码输出上限相同，方法组多一次生成机会，不能将分数变化完全归因于规划本身。使用统一的本地贪心解码。作者在[规划和实现入口](https://github.com/XZC888/MavenCoder/blob/8ed65e03614fbb87192602cb16aab48e9fd8a821/src/generators/py_generate.py#L82-L119)中将规划设为温度 0.8、top-p 0.95，代码实现默认温度 0。原文完整方法还包含难度评估、部分难度分支的反思或规划树、规划验证、公开测试和调试循环。本次固定 easy，不调用上述阶段。

适配器只从固定提交读取三份经 SHA-256 校验的源码，加载作者[规划与实现提示函数](https://github.com/XZC888/MavenCoder/blob/8ed65e03614fbb87192602cb16aab48e9fd8a821/src/generators/prompt.py#L62-L126)、[代码提取与清理函数](https://github.com/XZC888/MavenCoder/blob/8ed65e03614fbb87192602cb16aab48e9fd8a821/src/utils.py#L65-L82)及所需常量。不读作者答案、历史规划或测试内容。若模型输出空规划则停止，避免错误地重复对照组。作者清理函数会截断部分顶格注释、if 和 assert 后的内容，可能影响得分，两个条件使用同一规则。

采用当前 HumanEval 题面与隔离评分器，在题面之后追加带作者通用导入的完整实现。该设置不同于作者使用的 EvalPlus 协议。旧实验 `mavencoder` 使用冻结规划，不与 `maven_live` 合并统计。纯文本接口验收可运行 `python -B -X utf8 -m unittest test_maven_prompt`。
