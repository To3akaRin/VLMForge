# 术语表

| 术语 | 定义 |
| --- | --- |
| Dataset | 版本化的图片、Case、Prompt、JSON Schema 与业务规则集合。 |
| Case | 一次业务输入，包含 `case_id`、一至多张图片、变量、期望 JSON 和标签。 |
| Candidate | 完整模型调用配置，不等于模型名；包含 Adapter、路由、参数、Structured Output、价格和隐私策略，并在运行时绑定同一份冻结的数据集任务契约。 |
| Experiment | Dataset、候选集合、运行协议、硬门禁和决策目标的可复用配置。 |
| Run | Experiment 的不可变快照及一次执行。 |
| Attempt | `Case × Candidate × Repeat` 的一次调用；warm-up 也是 Attempt，但不进入质量分。 |
| Evaluation | 针对一个 Attempt 的 Schema、规则、字段或 Judge 结果。 |
| Critical Rule | 必须通过的业务规则；失败后不能被 Judge 或人工分覆盖。 |
| Warning Rule | 提供质量信号但不直接覆盖 Schema/Critical 结论的规则。 |
| Coverage | 正式样本中获得可评分成功输出的比例。 |
| Cost source | 费用来源：Provider 实际费用、按冻结价格估算、或 unknown。 |
| Uncertain | 付费请求可能已发出但无法确认 Provider 是否完成；系统禁止自动重试。 |
| Hard gate | 进入 Pareto 前必须满足的 Schema、规则、覆盖率、P95 或预算条件。 |
| Pareto frontier | 在质量更高、成本更低、P95 更低三个目标上不被其他候选全面支配的集合。 |
| Blind review | 隐藏模型身份并稳定随机输出顺序的人工比较。 |
| Replay | 从提交的确定性夹具返回响应，不访问模型 Provider，也不需要 Key。 |
