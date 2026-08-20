# VLMForge 领域上下文

## 统一术语

- **Dataset（数据集）**：冻结的 Manifest、Cases、图片、Prompt、Schema 和业务规则集合。
- **Dataset Snapshot（数据集快照）**：一次运行引用的不可变数据集版本及内容哈希。
- **Candidate（候选）**：完整部署配置，而不只是模型名；包含 Adapter、Provider 路由、参数、结构化输出策略和价格来源。
- **Experiment（实验）**：候选、协议、决策门槛与数据集快照的可复用定义。
- **Run（运行）**：Experiment 的一次不可变执行。
- **Attempt（尝试）**：一个 Case、一个 Candidate、一个重复序号对应的一次模型调用。
- **Evaluator（评测器）**：把 Attempt 输出转成可审计指标的确定性或补充评测组件。
- **Gate（硬约束）**：候选必须满足的 Schema、规则、覆盖率、延迟或成本门槛。
- **Pareto Front（Pareto 前沿）**：在质量、成本、延迟上不存在全面更优替代者的合格候选集合。
- **Uncertain（状态不确定）**：请求可能已到达付费 Provider，但客户端没有获得可确认结果；系统不得自动重试。
- **Replay Adapter**：从受版本控制的夹具返回确定性模型响应，用于无密钥演示和测试。
- **Blind Review（匿名盲评）**：隐藏 Candidate 身份的人类 A/B 评审，通过 LangGraph Interrupt 暂停与恢复。

## 核心不变量

1. PostgreSQL 是运行状态和事件的唯一业务真相；Redis 不能替代持久化状态。
2. Candidate 身份由完整配置哈希确定；不同 Provider 路由或结构化策略是不同 Candidate。
3. Schema 与 Critical Rule 失败不能被 Judge 或人工分数覆盖。
4. 成本缺失是 `unknown`，不是零成本。
5. 图片、密钥、完整 Prompt 与原始输出不得进入日志或 LangGraph State。
6. 已完成 Attempt 恢复时复用；状态不确定 Attempt 不自动重试。
